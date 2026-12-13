"""Creator search, audience verification and metric refresh against a synthetic vendor."""

import json
import uuid
from collections.abc import Callable, Sequence
from copy import deepcopy
from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import Client, TestCase, TransactionTestCase
from django.utils import timezone
from pydantic import JsonValue

from backend.core.briefs.models import BriefRevision
from backend.core.campaigns.context import retrieve_context
from backend.core.common.concurrency import ThreadedRunner
from backend.core.common.models import OperationLock
from backend.core.common.types import JsonObject
from backend.core.creators.directions import Directions
from backend.core.creators.discovery import CreatorDiscovery
from backend.core.creators.matches import MatchAssembler
from backend.core.creators.models import Creator, DataSnapshot, SearchRun, ShortlistItem
from backend.core.creators.progress import search_progress
from backend.core.creators.runs import SearchRunRecorder
from backend.core.creators.scoring import (
    WARNING_AUDIENCE_UNVERIFIED,
    ContentScorer,
)
from backend.core.creators.selection import SearchFilters
from backend.core.creators.serialization import search_payload
from backend.core.errors import DomainError
from backend.core.integrations.models import ApiCall
from backend.core.integrations.ollama import GenerationResult
from backend.core.projects.models import Project
from backend.core.tests.test_campaign import BRIEF
from backend.core.tests.test_provider_gateway import (
    AUDIENCE,
    BALANCE,
    KEY_A,
    KEYWORDS,
    PROFILE,
    Provider,
    Vendor,
)
from backend.core.tests.test_scrapecreators import FakeResponse, fixture, reply

HANDLES = ("indie.one", "indie.two", "indie.three", "indie.four", "indie.five", "indie.six")
VIDEOS = "/v3/tiktok/profile/videos"
ENVELOPE: JsonObject = {"success": True, "credits_charged": 1, "credits_remaining": 900}


def provider_id(handle: str) -> str:
    """Return the synthetic provider ID of a handle."""
    return str(7_100_000_000_000_000_000 + HANDLES.index(handle))


def video(handle: str, number: int, days_ago: int) -> JsonObject:
    """Return one vendor video row of ``handle`` published ``days_ago`` days ago."""
    published = timezone.now() - timedelta(days=days_ago)
    return {
        "aweme_id": str(7_450_000_000_000_000_000 + HANDLES.index(handle) * 10 + number),
        "desc": f"Indie music session {number} #indie",
        "create_time": int(published.timestamp()),
        "author": {"uid": provider_id(handle), "unique_id": handle},
        "video": {"cover": {"url_list": ["https://cdn.invalid/post.jpg"]}},
        "statistics": {"play_count": 1000, "digg_count": 80, "comment_count": 10, "share_count": 5},
    }


class SyntheticVendor(Vendor):
    """Consistent creators, profiles and videos for every handle; failures on demand."""

    def __init__(self, failures: dict[tuple[str, str], int] | None = None) -> None:
        """Bind ``failures[(path, handle or query)] -> HTTP status``."""
        super().__init__({})
        self.failures = failures or {}
        self.creators = HANDLES
        self.private: set[str] = set()
        self.stale: set[str] = set()
        self.small: set[str] = set()
        self.queries: list[tuple[str, str]] = []
        self.week: tuple[str, ...] | None = None
        self.first_age = 1

    def answer(self, key: str, path: str, params: dict[str, str]) -> FakeResponse:
        """Return a synthetic response, or the configured failure."""
        subject = params.get("handle", params.get("query", ""))
        if (path, subject) in self.failures:
            return reply(self.failures[(path, subject)], {})
        bodies: dict[str, JsonValue] = {
            BALANCE: {"success": True, "creditCount": 1000},
            AUDIENCE: fixture("audience"),
        }
        if path == PROFILE:
            handle = params["handle"]
            bodies[PROFILE] = {
                **ENVELOPE,
                "user": {
                    "id": provider_id(handle),
                    "uniqueId": handle,
                    "nickname": handle.title(),
                    "signature": "Indie covers and live sessions",
                    "verified": True,
                },
                "stats": {
                    "followerCount": 10 if handle in self.small else 5000,
                    "followingCount": 42,
                    "heartCount": 8100,
                },
            }
        if path == VIDEOS and params["handle"] in self.private:
            return reply(200, fixture("profile_videos_private"))
        if path == VIDEOS:
            handle = params["handle"]
            ages = (40, 55, 70) if handle in self.stale else (2, 5, 9, 40)
            rows = [video(handle, n, days) for n, days in enumerate(ages)]
            bodies[VIDEOS] = {**ENVELOPE, "aweme_list": rows}
        if path == KEYWORDS:
            self.queries.append((subject, params["date_posted"]))
            handles = self.creators
            if params["date_posted"] == "this-week" and self.week is not None:
                handles = self.week
            rows = [
                {"aweme_info": video(handle, 9, n + self.first_age)}
                for n, handle in enumerate(handles)
            ]
            bodies[KEYWORDS] = {**ENVELOPE, "search_item_list": rows}
        return reply(200, bodies[path])


class InlineRunner:
    """Run tasks one after another on the calling thread, inside the test transaction."""

    def map[T, R](self, function: Callable[[T], R], items: Sequence[T]) -> list[R]:
        """Return ``function(item)`` for every item, in order."""
        return [function(item) for item in items]


class Timer:
    """Monotonic timer advancing a fixed step per reading."""

    def __init__(self, step: float) -> None:
        """Start at zero."""
        self.now = 0.0
        self.step = step

    def __call__(self) -> float:
        """Return the time, then advance it."""
        current = self.now
        self.now += self.step
        return current


class DiscoverySetup:
    """Project, brief and funded provider shared by discovery tests."""

    def prepare(self) -> None:
        """Create a project with a confirmed brief and a funded provider key."""
        self.user = get_user_model().objects.create_user(username=f"discovery-{uuid.uuid4()}")
        self.project = Project.objects.create(
            owner=self.user, title="Moment", artist="Artist", source_url="https://example.org/t"
        )
        self.brief = BriefRevision.objects.create(
            project=self.project, version=1, data=deepcopy(BRIEF)
        )
        self.vendor = SyntheticVendor()
        self.provider = Provider.build(self.vendor, (KEY_A,))
        self.provider.account.refresh()
        self.discovery = self.build_discovery()

    def build_discovery(
        self, timer: Timer | None = None, runner: InlineRunner | ThreadedRunner | None = None
    ) -> CreatorDiscovery:
        """Compose discovery over the stubbed provider as the application does."""
        return CreatorDiscovery(
            self.provider.gateway,
            self.provider.ledger,
            SearchRunRecorder(self.provider.ledger),
            MatchAssembler(ContentScorer()),
            runner or InlineRunner(),
            timer=timer or Timer(0.1),
        )

    def search(self, query: str = "indie pop") -> SearchRun:
        """Run a creator search as the project owner."""
        return self.discovery.search(self.user, self.project.pk, query)

    def paid(self) -> list[str]:
        """Return the paths of paid vendor requests in order."""
        return [path for _, path in self.vendor.log if path != BALANCE]


class DiscoveryTestCase(DiscoverySetup, TestCase):
    def setUp(self) -> None:
        """Prepare the shared fixtures inside the test transaction."""
        self.prepare()


class SearchTests(DiscoveryTestCase):
    def test_live_search_scores_five_candidates_and_references(self) -> None:
        """Enrich the first five creators, add references and charge every call."""
        run = self.search()
        self.assertEqual((run.status, run.credits, run.query), ("LIVE", 11, "indie pop"))
        self.assertEqual(run.brief, self.brief)
        matches = run.result["matches"]
        self.assertEqual([m["profile"]["handle"] for m in matches], list(HANDLES[:5]))
        first = matches[0]
        self.assertEqual(first["creatorId"], str(Creator.objects.get(handle="indie.one").pk))
        self.assertEqual(len(first["videos"]), 3)
        self.assertEqual(first["sampleSize"], 3)
        self.assertEqual(first["scoreBreakdown"]["matchedKeywords"], ["music"])
        self.assertEqual(first["audienceVerification"], "UNKNOWN")
        self.assertEqual(first["warnings"], [WARNING_AUDIENCE_UNVERIFIED])
        self.assertEqual(len(first["evidenceIds"]), 3)
        self.assertEqual(len(run.result["references"]), 6)
        self.assertEqual(run.result["partialErrors"], [])
        self.assertEqual(
            set(ApiCall.objects.exclude(endpoint=BALANCE).values_list("operation_id", flat=True)),
            {run.pk},
        )
        self.assertFalse(OperationLock.objects.exists())

    def test_result_feeds_campaign_context(self) -> None:
        """Produce evidence that campaign generation accepts as saved sources."""
        run = self.search()
        creator = Creator.objects.get(handle="indie.two")
        ShortlistItem.objects.create(project=self.project, creator=creator)
        context = retrieve_context(self.project, run.pk)
        self.assertEqual([c.handle for c in context.creators], ["indie.two"])
        self.assertEqual(len(context.references), 6)

    def test_repeat_search_is_cached_and_free(self) -> None:
        """Serve an identical search from project snapshots without new calls."""
        self.search()
        calls = len(self.paid())
        run = self.search()
        self.assertEqual((run.status, run.credits), ("CACHED", 0))
        self.assertEqual(len(self.paid()), calls)

    def test_partly_cached_search_is_mixed(self) -> None:
        """Report MIXED when some sources were cached and others fetched."""
        self.provider.gateway.profile(
            self.project, "indie.one", refresh=False, operation_id=uuid.uuid4()
        )
        run = self.search()
        self.assertEqual((run.status, run.credits), ("MIXED", 10))

    def test_failed_profile_and_videos_are_partial(self) -> None:
        """Keep failed checks out of the shortlist and use spare budget on the next author."""
        self.vendor.failures = {(PROFILE, "indie.two"): 500, (VIDEOS, "indie.three"): 500}
        run = self.search()
        self.assertEqual(run.status, "PARTIAL")
        handles = [m["profile"]["handle"] for m in run.result["matches"]]
        self.assertEqual(handles, ["indie.one", "indie.four", "indie.five", "indie.six"])
        self.assertEqual(len(run.result["excluded"]), 2)
        self.assertLessEqual(len(self.paid()), 12)
        self.assertEqual(
            [(e["code"], e["handle"]) for e in run.result["partialErrors"]],
            [("UPSTREAM_UNAVAILABLE", "indie.two"), ("UPSTREAM_UNAVAILABLE", "indie.three")],
        )

    def test_private_account_is_excluded(self) -> None:
        """Report ACCOUNT_PRIVATE separately from inactivity."""
        self.vendor.private = {"indie.four"}
        run = self.search()
        self.assertEqual(run.status, "PARTIAL")
        self.assertEqual(
            [(e["code"], e["handle"]) for e in run.result["partialErrors"]],
            [("ACCOUNT_PRIVATE", "indie.four")],
        )
        self.assertEqual(run.result["excluded"][0]["handle"], "indie.four")
        self.assertEqual(len(run.result["matches"]), 4)
        self.assertEqual(run.credits, 11)

    def test_deadline_stops_enrichment(self) -> None:
        """Skip enrichment and references after the time budget, without spending."""
        self.discovery = self.build_discovery(Timer(40.0))
        run = self.search()
        self.assertEqual((run.status, run.credits, run.result["matches"]), ("PARTIAL", 1, []))
        codes = {e["code"] for e in run.result["partialErrors"]}
        self.assertEqual(codes, {"DEADLINE_EXCEEDED"})
        self.assertEqual(len(run.result["partialErrors"]), 1)

    def test_empty_search(self) -> None:
        """Save EMPTY when the provider finds no creators."""
        self.vendor.creators = ()
        run = self.search()
        self.assertEqual((run.status, run.result["matches"]), ("EMPTY", []))

    def test_failed_search_is_saved_and_raised(self) -> None:
        """Save FAILED with the error and re-raise it when the creator search fails."""
        self.vendor.failures = {(KEYWORDS, "indie pop"): 503}
        with self.assertRaises(DomainError) as raised:
            self.search()
        self.assertEqual(raised.exception.code, "UPSTREAM_UNAVAILABLE")
        run = SearchRun.objects.get()
        self.assertEqual(run.status, "FAILED")
        self.assertEqual(run.result["partialErrors"][0]["code"], "UPSTREAM_UNAVAILABLE")
        self.assertIsNotNone(run.finished_at)

    def test_preconditions(self) -> None:
        """Validate the query and brief, require credits and respect the operation lock."""
        with self.assertRaises(DomainError) as raised:
            self.search("   ")
        self.assertEqual(raised.exception.code, "VALIDATION_ERROR")
        OperationLock.objects.create(key=f"project:{self.project.pk}")
        with self.assertRaises(DomainError) as raised:
            self.search()
        self.assertEqual(raised.exception.code, "OPERATION_IN_PROGRESS")
        OperationLock.objects.all().delete()
        self.brief.delete()
        with self.assertRaises(DomainError) as raised:
            self.search()
        self.assertEqual(raised.exception.code, "VALIDATION_ERROR")
        self.assertFalse(SearchRun.objects.exists())

    def test_insufficient_credits_block_before_any_call(self) -> None:
        """Refuse a search whose upper bound exceeds the spendable credits."""
        ApiCall.objects.all().delete()
        with self.assertRaises(DomainError) as raised:
            self.search()
        self.assertEqual(raised.exception.code, "QUOTA_EXCEEDED")
        self.assertEqual((self.paid(), SearchRun.objects.count()), ([], 0))

    def test_foreign_project_is_unavailable(self) -> None:
        """Hide other users' projects behind the same validation error."""
        stranger = get_user_model().objects.create_user(username=f"stranger-{uuid.uuid4()}")
        with self.assertRaises(DomainError) as raised:
            self.discovery.search(stranger, self.project.pk, "indie pop")
        self.assertEqual(raised.exception.code, "VALIDATION_ERROR")


class QualificationTests(DiscoveryTestCase):
    def test_no_inactive_profile_is_reported_as_a_match(self) -> None:
        """All five profiles from the old failure case belong in the exclusion list."""
        self.vendor.stale = set(HANDLES)
        run = self.search("dark trip hip hop trip hop mix gorillaz inspired music")
        result = search_payload(run)
        self.assertEqual((run.status, result["matches"]), ("EMPTY", []))
        self.assertEqual(len(result["excluded"]), 5)
        self.assertIn("No dated posts", result["excluded"][0]["reasons"][0])
        self.assertNotIn("providerId", result["excluded"][0])
        self.assertEqual(self.paid()[0], KEYWORDS)
        self.assertFalse(DataSnapshot.objects.filter(kind="SEARCH").exists())

    def test_deduplicates_directions_and_caps_four_topics(self) -> None:
        """Every page returns the same authors and duplicate videos count once."""
        run = self.search("night drive pov, dark edits, city lights, songs for night drives")
        self.assertEqual((run.credits, len(run.result["matches"])), (12, 4))
        self.assertEqual(run.result["discovery"]["videoCount"], 6)
        self.assertEqual(self.paid().count(PROFILE), 4)
        self.assertEqual(len(run.result["matches"][0]["matchedDirections"]), 4)
        self.assertEqual(self.paid()[:4], [KEYWORDS] * 4)

    def test_sparse_results_widen_then_respect_activity(self) -> None:
        """A narrow weekly page triggers one bounded monthly query."""
        self.vendor.week = HANDLES[:1]
        run = self.search()
        self.assertEqual(
            self.vendor.queries, [("indie pop", "this-week"), ("indie pop", "this-month")]
        )
        self.assertEqual((run.credits, len(run.result["matches"])), (12, 5))
        creator = Creator.objects.get(handle="indie.two")
        ShortlistItem.objects.create(project=self.project, creator=creator)
        self.assertEqual(len(retrieve_context(self.project, run.pk).creators), 1)
        self.assertNotEqual(
            run.result["matches"][1]["evidenceIds"][0], run.result["provenance"]["snapshotId"]
        )

    def test_follower_screen_funds_replacement(self) -> None:
        """A clearly undersized profile costs no video call and frees a slot."""
        self.vendor.small = {"indie.one"}
        run = self.search()
        self.assertEqual(self.paid().count(VIDEOS), 5)
        self.assertEqual(self.paid().count(PROFILE), 6)
        self.assertEqual(run.credits, 12)
        self.assertEqual(run.result["excluded"][0]["handle"], "indie.one")
        self.assertEqual(run.result["matches"][-1]["profile"]["handle"], "indie.six")

    def test_project_history_exclusion(self) -> None:
        """Find more authors without rechecking those already examined."""
        self.search()
        run = self.discovery.search(
            self.user, self.project.pk, "indie pop", SearchFilters(exclude_seen=True)
        )
        self.assertEqual(run.result["discovery"]["skippedCount"], 5)
        self.assertEqual([m["profile"]["handle"] for m in run.result["matches"]], ["indie.six"])

    def test_expanded_search_stays_within_24_credits(self) -> None:
        """Use the larger verification budget only after explicit selection."""
        extra = (*HANDLES, *(f"indie.extra{i}" for i in range(10)))
        with patch(f"{__name__}.HANDLES", extra):
            self.vendor.creators = extra
            run = self.discovery.search(
                self.user, self.project.pk, "indie pop, indie live", SearchFilters(expanded=True)
            )
        self.assertEqual(len(run.result["matches"]), 10)
        self.assertEqual((len(self.paid()), run.credits), (24, 24))

    def test_activity_window_excludes_old_source_videos(self) -> None:
        """Discard stale video search hits before paying for profiles."""
        self.vendor.first_age = 3
        run = self.discovery.search(
            self.user, self.project.pk, "indie pop", SearchFilters(active_days=1)
        )
        self.assertEqual((run.status, run.credits), ("EMPTY", 1))
        self.assertEqual(run.result["discovery"]["videoCount"], 0)

    def test_rejects_foreign_source_video(self) -> None:
        """A match cannot cite another author's video in campaign generation."""
        run = self.search()
        first, second = run.result["matches"][:2]
        first["sourceVideoId"] = second["sourceVideoId"]
        run.save()
        ShortlistItem.objects.create(project=self.project, creator_id=first["creatorId"])
        with self.assertRaisesMessage(DomainError, "does not own"):
            retrieve_context(self.project, run.pk)

    def test_unrelated_single_topic_is_excluded(self) -> None:
        """One keyword hit alone cannot qualify an unrelated profile."""
        run = self.search("pottery tutorial")
        self.assertEqual(run.result["matches"], [])
        self.assertIn("No matching topic", run.result["excluded"][0]["reasons"][0])

    def test_quality_thresholds(self) -> None:
        """Enforce activity, frequency, views and engagement simultaneously."""
        filters = SearchFilters(min_posts=4, min_views=2000, min_er_percent=10)
        run = self.discovery.search(self.user, self.project.pk, "indie pop", filters)
        self.assertEqual(run.status, "EMPTY")
        self.assertEqual(len(run.result["excluded"][0]["reasons"]), 3)

    def test_one_failed_direction_retains_the_others(self) -> None:
        """A failed topic remains visible and is never silently retried."""
        self.vendor.failures = {(KEYWORDS, "night drive"): 503}
        run = self.search("night drive, indie pop")
        self.assertEqual((run.status, len(run.result["matches"])), ("PARTIAL", 5))
        self.assertEqual(run.result["partialErrors"][0]["query"], "night drive")
        self.assertEqual(len(self.paid()), 12)

    def test_directions_validated_before_spending(self) -> None:
        """Reject blank, repeated or excessive topics before opening a run."""
        for query in ("drive, Drive", "one,,two", "a,b,c,d,e"):
            with self.assertRaises(DomainError):
                self.search(query)
        self.assertEqual(self.paid(), [])


class ProgressTests(DiscoveryTestCase):
    def progress(self) -> JsonObject | None:
        """Return the project's search progress as the owner sees it."""
        return search_progress(self.user, self.project.pk, self.provider.ledger)

    def test_progress_follows_each_stage_while_running(self) -> None:
        """Report stage counters and live charges mid-run, then nothing once finished."""
        seen: list[JsonObject | None] = []
        gateway = self.provider.gateway
        profile, references = gateway.profile, gateway.references

        def recording_profile(*args: object, **kwargs: object) -> object:
            """Record progress before the first profile read."""
            if len(seen) == 1:
                seen.append(self.progress())
            return profile(*args, **kwargs)

        def recording_references(*args: object, **kwargs: object) -> object:
            """Record progress before the reference read."""
            seen.append(self.progress())
            return references(*args, **kwargs)

        with (
            patch.object(gateway, "profile", side_effect=recording_profile),
            patch.object(gateway, "references", side_effect=recording_references),
        ):
            run = self.search()
        counters = [
            (p["stage"], p["candidates"], p["profiles"], p["enriched"], p["creditsCharged"])
            for p in seen
            if p is not None
        ]
        self.assertEqual(counters, [("SEARCH", 0, 0, 0, 0), ("ENRICH", 5, 0, 0, 1)])
        self.assertEqual((seen[0] or {})["searchRunId"], str(run.pk))
        self.assertEqual((seen[0] or {})["query"], "indie pop")
        self.assertNotIn("progress", run.result)
        self.assertIsNone(self.progress())

    def test_no_progress_without_a_locked_running_search(self) -> None:
        """Ignore a RUNNING run left behind without its operation lock."""
        SearchRun.objects.create(
            project=self.project,
            brief=self.brief,
            query="stale",
            result={"progress": {"stage": "ENRICH", "candidates": 5, "profiles": 1, "enriched": 0}},
        )
        self.assertIsNone(self.progress())
        with self.assertRaises(DomainError):
            search_progress(
                get_user_model().objects.create_user(username="other"),
                self.project.pk,
                self.provider.ledger,
            )


class AudienceTests(DiscoveryTestCase):
    def test_buys_once_then_reuses_and_refreshes(self) -> None:
        """Buy an estimate on first request, reuse it, and buy again only on refresh."""
        self.search()
        creator = Creator.objects.get(handle="indie.one")
        first = self.discovery.verify_audience(self.user, self.project.pk, creator.pk, False)
        again = self.discovery.verify_audience(self.user, self.project.pk, creator.pk, False)
        self.assertEqual((first.pk, first.creator, again.pk), (again.pk, creator, first.pk))
        self.assertEqual(self.paid().count(AUDIENCE), 1)
        newer = self.discovery.verify_audience(self.user, self.project.pk, creator.pk, True)
        self.assertNotEqual(newer.pk, first.pk)
        self.assertEqual(self.paid().count(AUDIENCE), 2)
        charges = ApiCall.objects.filter(endpoint=AUDIENCE).values_list("charged", flat=True)
        self.assertEqual(list(charges), [26, 26])

    def test_verified_audience_is_reflected_in_later_searches(self) -> None:
        """Mark a creator with a saved estimate as PROVIDER_ESTIMATE in new runs."""
        self.search()
        creator = Creator.objects.get(handle="indie.one")
        self.discovery.verify_audience(self.user, self.project.pk, creator.pk, False)
        run = self.search()
        verified = run.result["matches"][0]
        self.assertEqual(verified["audienceVerification"], "PROVIDER_ESTIMATE")
        self.assertNotIn(WARNING_AUDIENCE_UNVERIFIED, verified["warnings"])

    def test_requires_a_result_creator(self) -> None:
        """Refuse creators outside the project's saved results without calling the vendor."""
        outsider = Creator.objects.create(
            provider_id="1", handle="outsider", profile_url="https://www.tiktok.com/@outsider"
        )
        with self.assertRaises(DomainError) as raised:
            self.discovery.verify_audience(self.user, self.project.pk, outsider.pk, True)
        self.assertEqual(raised.exception.code, "VALIDATION_ERROR")
        self.assertEqual(self.paid(), [])


class RefreshTests(DiscoveryTestCase):
    def test_refreshes_one_creator_and_reuses_the_rest(self) -> None:
        """Refetch one profile and video page; copy every other source unchanged."""
        source = self.search()
        creator = Creator.objects.get(handle="indie.two")
        run = self.discovery.refresh_metrics(self.user, self.project.pk, source.pk, creator.pk)
        self.assertEqual((run.status, run.credits, run.brief), ("MIXED", 2, source.brief))
        before, after = source.result["matches"], run.result["matches"]
        self.assertEqual([m["creatorId"] for m in after], [m["creatorId"] for m in before])
        self.assertEqual(after[0], before[0])
        self.assertNotEqual(
            after[1]["profile"]["provenance"]["snapshotId"],
            before[1]["profile"]["provenance"]["snapshotId"],
        )
        self.assertEqual(run.result["references"], source.result["references"])
        source.refresh_from_db()
        self.assertEqual(source.status, "LIVE")
        ShortlistItem.objects.create(project=self.project, creator=creator)
        self.assertEqual(len(retrieve_context(self.project, run.pk).creators), 1)

    def test_refresh_rechecks_the_original_thresholds(self) -> None:
        """A refreshed author can drop out without rewriting the previous evidence."""
        self.vendor.small = {"indie.one"}
        source = self.discovery.search(
            self.user, self.project.pk, "indie pop", SearchFilters(min_followers=5)
        )
        creator = Creator.objects.get(handle="indie.one")
        run = self.discovery.refresh_metrics(self.user, self.project.pk, source.pk, creator.pk)
        self.assertEqual(len(run.result["matches"]), 5)
        self.vendor.stale.add("indie.one")
        new_run = self.discovery.refresh_metrics(self.user, self.project.pk, run.pk, creator.pk)
        self.assertEqual(len(new_run.result["matches"]), 4)
        self.assertEqual(new_run.result["excluded"][0]["handle"], "indie.one")
        self.assertEqual(new_run.result["references"], source.result["references"])

    def test_requires_a_completed_search_and_its_creator(self) -> None:
        """Refuse unknown runs, failed runs and creators outside the run."""
        source = self.search()
        outsider = Creator.objects.create(
            provider_id="2", handle="outsider", profile_url="https://www.tiktok.com/@outsider"
        )
        failed = SearchRun.objects.create(
            project=self.project, brief=self.brief, query="x", status="FAILED"
        )
        cases = [(source.pk, outsider.pk), (failed.pk, outsider.pk), (uuid.uuid4(), outsider.pk)]
        for run_id, creator_id in cases:
            with self.subTest(run_id=run_id):
                with self.assertRaises(DomainError) as raised:
                    self.discovery.refresh_metrics(self.user, self.project.pk, run_id, creator_id)
                self.assertEqual(raised.exception.code, "VALIDATION_ERROR")

    def test_failed_refresh_is_saved_and_raised(self) -> None:
        """Save FAILED and keep the source run when the provider fails."""
        source = self.search()
        creator = Creator.objects.get(handle="indie.two")
        self.vendor.failures = {(PROFILE, "indie.two"): 503}
        with self.assertRaises(DomainError):
            self.discovery.refresh_metrics(self.user, self.project.pk, source.pk, creator.pk)
        self.assertEqual(
            sorted(SearchRun.objects.values_list("status", flat=True)), ["FAILED", "LIVE"]
        )


class GraphQLTests(DiscoveryTestCase):
    def execute(self, query: str, variables: JsonObject) -> JsonObject:
        """Run a GraphQL operation as the project owner with discovery stubbed."""
        client = Client(HTTP_HOST="127.0.0.1")
        client.force_login(self.user)
        with patch("backend.core.creators.schema.creator_discovery", return_value=self.discovery):
            response = client.post(
                "/api/graphql/",
                data=json.dumps({"query": query, "variables": variables}),
                content_type="application/json",
            )
        return response.json()

    def test_suggest_directions_uses_creator_action_without_paid_search(self) -> None:
        """A separate explicit model request returns reviewable topics."""
        self.brief.data["actions"] = {"creators": "Find night drive creators."}
        self.brief.save()
        queries = ["city at night", "night drive pov"]
        with patch("backend.core.creators.schema.copy_generator") as generator:
            generate = generator.return_value.generate
            generate.return_value = GenerationResult(Directions(queries=queries), "test", 0)
            response = self.execute(
                'mutation($p: ID!) { suggestCreatorDirections(projectId: $p, seed: "") }',
                {"p": str(self.project.pk)},
            )
        self.assertEqual(response["data"]["suggestCreatorDirections"], queries)
        self.assertEqual(generate.call_args.args[0]["creatorBrief"], "Find night drive creators.")
        self.assertEqual(self.paid(), [])
        self.assertFalse(SearchRun.objects.exists())

    def test_invalid_filters_do_not_trigger_spending(self) -> None:
        """Prevent out-of-range activity and costs before any provider work."""
        response = self.execute(
            "mutation($p: ID!, $f: CreatorFiltersInput!) { searchCreators("
            'projectId: $p, query: "night drive", filters: $f) { id } }',
            {
                "p": str(self.project.pk),
                "f": {**SearchFilters().model_dump(by_alias=True), "activeDays": 31},
            },
        )
        self.assertEqual(response["errors"][0]["extensions"]["code"], "VALIDATION_ERROR")
        self.assertEqual(self.paid(), [])

    def test_mutations_return_public_records(self) -> None:
        """Expose search, audience and refresh through the published contract."""
        search = self.execute(
            "mutation($p: ID!, $q: String!) { searchCreators(projectId: $p, query: $q) {"
            " id status creditsCharged matches { creatorId videos { coverUrl }"
            " profile { handle followingCount likeCount verified } } } }",
            {"p": str(self.project.pk), "q": "indie pop"},
        )
        self.assertNotIn("errors", search)
        run = search["data"]["searchCreators"]
        self.assertEqual((run["status"], run["creditsCharged"]), ("LIVE", 11))
        first = run["matches"][0]
        self.assertEqual(first["profile"]["followingCount"], "42")
        self.assertEqual(first["profile"]["likeCount"], "8100")
        self.assertIs(first["profile"]["verified"], True)
        self.assertEqual(first["videos"][0]["coverUrl"], "https://cdn.invalid/post.jpg")
        creator_id = run["matches"][0]["creatorId"]
        audience = self.execute(
            "mutation($p: ID!, $c: ID!) { verifyAudience(projectId: $p, creatorId: $c,"
            " refresh: false) { creatorId verification countries { countryCode share } } }",
            {"p": str(self.project.pk), "c": creator_id},
        )
        self.assertNotIn("errors", audience)
        self.assertEqual(audience["data"]["verifyAudience"]["creatorId"], creator_id)
        refreshed = self.execute(
            "mutation($p: ID!, $s: ID!, $c: ID!) { refreshCreatorMetrics(projectId: $p,"
            " searchRunId: $s, creatorId: $c) { status creditsCharged } }",
            {"p": str(self.project.pk), "s": run["id"], "c": creator_id},
        )
        self.assertEqual(
            refreshed["data"]["refreshCreatorMetrics"], {"status": "MIXED", "creditsCharged": 2}
        )

    def test_history_without_profile_media_does_not_refetch(self) -> None:
        """Older search results expose nullable profile fields and keep their original data."""
        run = self.search()
        for match in run.result["matches"]:
            for key in ("followingCount", "likeCount", "verified", "avatarUrl"):
                del match["profile"][key]
            for post in match["videos"]:
                del post["coverUrl"]
        for post in run.result["references"]:
            del post["coverUrl"]
        run.save(update_fields=["result"])
        calls = len(self.vendor.log)
        response = self.execute(
            "query($p: ID!) { project(id: $p) { searches { references { coverUrl }"
            " matches { profile { followingCount likeCount verified avatarUrl }"
            " videos { coverUrl } } } } }",
            {"p": str(self.project.pk)},
        )
        self.assertNotIn("errors", response)
        stored = response["data"]["project"]["searches"][0]
        match = stored["matches"][0]
        self.assertTrue(all(value is None for value in match["profile"].values()))
        self.assertIsNone(match["videos"][0]["coverUrl"])
        self.assertIsNone(stored["references"][0]["coverUrl"])
        self.assertEqual(len(self.vendor.log), calls)
        run.refresh_from_db()
        self.assertNotIn("likeCount", run.result["matches"][0]["profile"])

    def test_progress_and_quota_queries(self) -> None:
        """Expose idle search progress as null and the ledger quota without provider calls."""
        calls = len(self.vendor.log)
        ledger = self.provider.ledger
        with (
            patch("backend.core.integrations.schema.credit_ledger", return_value=ledger),
            patch("backend.core.creators.schema.credit_ledger", return_value=ledger),
        ):
            result = self.execute(
                "query($p: ID!) { creatorSearchProgress(projectId: $p) { stage }"
                " providerQuota { creditsRemaining availableToSpend } }",
                {"p": str(self.project.pk)},
            )
        self.assertNotIn("errors", result)
        self.assertIsNone(result["data"]["creatorSearchProgress"])
        quota = result["data"]["providerQuota"]
        self.assertEqual(quota["creditsRemaining"], 1000)
        self.assertGreater(quota["availableToSpend"], 0)
        self.assertEqual(len(self.vendor.log), calls)

    def test_errors_carry_domain_codes(self) -> None:
        """Map domain failures to GraphQL error codes."""
        result = self.execute(
            "mutation($p: ID!, $q: String!) { searchCreators(projectId: $p, query: $q) { id } }",
            {"p": str(self.project.pk), "q": ""},
        )
        self.assertEqual(result["errors"][0]["extensions"]["code"], "VALIDATION_ERROR")
        self.assertFalse(DataSnapshot.objects.exists())


class ThreadedSearchTests(DiscoverySetup, TransactionTestCase):
    def test_parallel_enrichment_matches_sequential_order(self) -> None:
        """Enrich on worker threads with their own connections and keep candidate order."""
        self.prepare()
        discovery = self.build_discovery(runner=ThreadedRunner(5))
        run = discovery.search(self.user, self.project.pk, "indie pop")
        self.assertEqual((run.status, run.credits), ("LIVE", 11))
        handles = [m["profile"]["handle"] for m in run.result["matches"]]
        self.assertEqual(handles, list(HANDLES[:5]))
        self.assertEqual(ApiCall.objects.filter(operation_id=run.pk).count(), 11)
        self.assertFalse(OperationLock.objects.exists())
