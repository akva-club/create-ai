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
from backend.core.creators.discovery import CreatorDiscovery
from backend.core.creators.matches import MatchAssembler
from backend.core.creators.models import Creator, DataSnapshot, SearchRun, ShortlistItem
from backend.core.creators.progress import search_progress
from backend.core.creators.runs import SearchRunRecorder
from backend.core.creators.scoring import (
    WARNING_AUDIENCE_UNVERIFIED,
    WARNING_VIDEO_PAGE_INCOMPLETE,
    ContentScorer,
)
from backend.core.creators.serialization import search_payload
from backend.core.errors import DomainError
from backend.core.integrations.models import ApiCall
from backend.core.projects.models import Project
from backend.core.tests.test_campaign import BRIEF
from backend.core.tests.test_provider_gateway import (
    AUDIENCE,
    BALANCE,
    KEY_A,
    KEYWORDS,
    PROFILE,
    SEARCH,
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

    def answer(self, key: str, path: str, params: dict[str, str]) -> FakeResponse:
        """Return a synthetic response, or the configured failure."""
        subject = params.get("handle", params.get("query", ""))
        if (path, subject) in self.failures:
            return reply(self.failures[(path, subject)], {})
        bodies: dict[str, JsonValue] = {
            BALANCE: {"success": True, "creditCount": 1000},
            SEARCH: {
                **ENVELOPE,
                "users": [
                    {"user_info": {"uid": provider_id(h), "unique_id": h, "nickname": h}}
                    for h in self.creators
                ],
            },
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
                "stats": {"followerCount": 5000, "followingCount": 42, "heartCount": 8100},
            }
        if path == VIDEOS and params["handle"] in self.private:
            return reply(200, fixture("profile_videos_private"))
        if path == VIDEOS:
            handle = params["handle"]
            ages = (40, 55, 70) if handle in self.stale else (2, 5, 9, 40)
            rows = [video(handle, n, days) for n, days in enumerate(ages)]
            bodies[VIDEOS] = {**ENVELOPE, "aweme_list": rows}
        if path == KEYWORDS:
            rows = [{"aweme_info": video(HANDLES[0], 9, 1)}]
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
        self.assertEqual((run.status, run.credits, run.query), ("LIVE", 12, "indie pop"))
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
        self.assertEqual(len(run.result["references"]), 1)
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
        self.assertEqual(len(context.references), 1)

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
        self.assertEqual((run.status, run.credits), ("MIXED", 11))

    def test_failed_profile_and_videos_are_partial(self) -> None:
        """Skip a creator without a profile and keep one without videos, marked incomplete."""
        self.vendor.failures = {(PROFILE, "indie.two"): 500, (VIDEOS, "indie.three"): 500}
        run = self.search()
        self.assertEqual(run.status, "PARTIAL")
        handles = [m["profile"]["handle"] for m in run.result["matches"]]
        self.assertEqual(handles, ["indie.one", "indie.three", "indie.four", "indie.five"])
        without_videos = run.result["matches"][1]
        self.assertIsNone(without_videos["videoProvenance"])
        self.assertIn(WARNING_VIDEO_PAGE_INCOMPLETE, without_videos["warnings"])
        self.assertEqual(
            [(e["code"], e["handle"]) for e in run.result["partialErrors"]],
            [("UPSTREAM_UNAVAILABLE", "indie.two"), ("UPSTREAM_UNAVAILABLE", "indie.three")],
        )

    def test_private_account_keeps_the_creator_without_videos(self) -> None:
        """Report ACCOUNT_PRIVATE for a private video page and keep the profile match."""
        self.vendor.private = {"indie.four"}
        run = self.search()
        self.assertEqual(run.status, "PARTIAL")
        self.assertEqual(
            [(e["code"], e["handle"]) for e in run.result["partialErrors"]],
            [("ACCOUNT_PRIVATE", "indie.four")],
        )
        private = run.result["matches"][3]
        self.assertEqual(private["profile"]["handle"], "indie.four")
        self.assertIn(WARNING_VIDEO_PAGE_INCOMPLETE, private["warnings"])
        self.assertEqual(run.credits, 12)

    def test_deadline_stops_enrichment(self) -> None:
        """Skip enrichment and references after the time budget, without spending."""
        self.discovery = self.build_discovery(Timer(80.0))
        run = self.search()
        self.assertEqual((run.status, run.credits, run.result["matches"]), ("PARTIAL", 1, []))
        codes = {e["code"] for e in run.result["partialErrors"]}
        self.assertEqual(codes, {"DEADLINE_EXCEEDED"})
        self.assertEqual(len(run.result["partialErrors"]), 6)

    def test_empty_search(self) -> None:
        """Save EMPTY when the provider finds no creators."""
        self.vendor.creators = ()
        run = self.search()
        self.assertEqual((run.status, run.result["matches"]), ("EMPTY", []))

    def test_failed_search_is_saved_and_raised(self) -> None:
        """Save FAILED with the error and re-raise it when the creator search fails."""
        self.vendor.failures = {(SEARCH, "indie pop"): 503}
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


class InactiveTests(DiscoveryTestCase):
    def test_inactive_creators_are_marked_and_listed_last(self) -> None:
        """Put a creator without videos in the last 30 days last even with the best score."""
        self.vendor.stale = {"indie.one"}
        self.vendor.private = {"indie.two"}
        run = self.search()
        for match in run.result["matches"]:
            if match["profile"]["handle"] == "indie.one":
                match["contentFitScore"] = 100.0
        run.save(update_fields=["result"])
        matches = search_payload(run)["matches"]
        order = [(m["profile"]["handle"], m["inactive"]) for m in matches]
        self.assertEqual(order[-1], ("indie.one", True))
        self.assertEqual([inactive for _, inactive in order[:-1]], [False] * 4)
        self.assertIn(("indie.two", False), order)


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
            if not seen:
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
        self.assertEqual(counters, [("ENRICH", 5, 0, 0, 1), ("REFERENCES", 5, 5, 5, 11)])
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
        self.assertEqual((run["status"], run["creditsCharged"]), ("LIVE", 12))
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
        self.assertEqual((run.status, run.credits), ("LIVE", 12))
        handles = [m["profile"]["handle"] for m in run.result["matches"]]
        self.assertEqual(handles, list(HANDLES[:5]))
        self.assertEqual(ApiCall.objects.filter(operation_id=run.pk).count(), 12)
        self.assertFalse(OperationLock.objects.exists())
