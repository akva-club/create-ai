import copy
import json
import os
import subprocess
import uuid
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from pathlib import Path
from threading import Barrier
from unittest.mock import patch
from urllib.parse import urlsplit, urlunsplit

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import DataError, IntegrityError, close_old_connections, connection, transaction
from django.test import Client, TestCase, TransactionTestCase
from django.utils import timezone

from backend.core.briefs import services as briefs
from backend.core.briefs.contracts import BriefData
from backend.core.briefs.models import BriefRevision
from backend.core.campaigns.models import CampaignRun
from backend.core.common import operations
from backend.core.common.models import OperationLock
from backend.core.common.types import Actor, JsonObject
from backend.core.creators import services as creators
from backend.core.creators.models import Creator, DataSnapshot, SearchRun, ShortlistItem
from backend.core.errors import DomainError
from backend.core.integrations.models import ApiCall
from backend.core.outreach import services as outreach
from backend.core.outreach.models import DraftRevision
from backend.core.projects import services as projects
from backend.core.projects.models import Project
from backend.core.projects.serialization import export_payload, read_history, read_project
from backend.core.research.models import IdeaResearchRun
from backend.core.uploads.models import Upload
from backend.core.videos.models import VideoRender, VideoTemplate


def brief_data(**changes: object) -> BriefData:
    """Brief data."""
    return {
        "freeText": "My release",
        "genre": "indie",
        "keywords": ["music"],
        "languages": ["uk"],
        "targetCountries": ["UA"],
        "targetRegion": "Kyiv",
        "budgetMinor": 1001,
        "reserveBps": 1000,
        "startDate": "2026-12-12",
        **changes,
    }


def project_for(user: Actor) -> Project:
    """Project for."""
    return projects.create_project(
        user,
        {
            "title": "Track",
            "artist": "Artist",
            "tags": [],
            "sourceUrl": "https://example.com/song",
        },
    )


def provenance(snapshot_id: object = None) -> JsonObject:
    """Provenance."""
    return {
        "provider": "ScrapeCreators",
        "endpoint": "/profile",
        "sourceUrl": "https://www.tiktok.com/@first",
        "retrievedAt": (timezone.now() - timedelta(hours=1)).isoformat(),
        "providerObservedAt": None,
        "snapshotId": str(snapshot_id or uuid.uuid4()),
        "isCached": False,
        "isStale": False,
        "missingFields": [],
    }


def match_for(creator: Creator) -> JsonObject:
    """Build normalized creator evidence for isolated history and ownership tests."""
    return {
        "creatorId": str(creator.id),
        "profile": {
            "providerId": creator.provider_id,
            "handle": creator.handle,
            "displayName": creator.handle,
            "bio": "music",
            "profileUrl": creator.profile_url,
            "followerCount": None,
            "provenance": provenance(),
        },
        "videos": [],
        "videoProvenance": None,
        "contentFitScore": 10.0,
        "scoreVersion": "v1",
        "scoreBreakdown": {
            "keywordCoverage": 1,
            "matchedKeywords": ["music"],
            "keywords": ["music"],
            "erComponent": 0,
            "formula": "test",
        },
        "medianEr": None,
        "medianViews": "9007199254740993",
        "sampleSize": 0,
        "sampleFrom": None,
        "sampleTo": None,
        "warnings": [],
        "audienceVerification": "UNKNOWN",
        "evidenceIds": [],
    }


def saved_search(project: Project, brief: BriefRevision, creators: list[Creator]) -> SearchRun:
    """Saved search."""
    return SearchRun.objects.create(
        project=project,
        brief=brief,
        query="music",
        status="LIVE",
        result={
            "matches": [match_for(c) for c in creators],
            "references": [],
            "partialErrors": [],
            "provenance": provenance(),
        },
    )


class DomainFixture:
    def setUp(self) -> None:
        """Create isolated fixtures for this test case."""
        super().setUp()
        self.user = get_user_model().objects.create_user(username="owner")
        self.other = get_user_model().objects.create_user(username="other")
        self.project = project_for(self.user)
        self.brief = briefs.save_brief(self.user, self.project.id, brief_data())
        self.creators = [
            Creator.objects.create(
                provider_id=str(i),
                handle=f"creator{i}",
                profile_url=f"https://www.tiktok.com/@creator{i}",
            )
            for i in range(5)
        ]
        self.search = saved_search(self.project, self.brief, self.creators[:4])

    def shortlist(self, count: int = 2) -> Project:
        """Shortlist."""
        return creators.set_shortlist(
            self.user, self.project.id, [c.id for c in self.creators[:count]]
        )

    def assert_domain(
        self, function: Callable[..., object], code: str = "VALIDATION_ERROR"
    ) -> None:
        """Assert domain."""
        with self.assertRaises(DomainError) as caught:
            function()
        self.assertEqual(caught.exception.code, code)


class ShortlistBudgetTests(DomainFixture, TestCase):
    def test_limit_duplicates_foreign_and_unknown_creators_are_atomic(self) -> None:
        """Verify limit duplicates foreign and unknown creators are atomic."""
        self.shortlist(1)
        original = list(self.project.shortlist.values_list("id", flat=True))
        for ids in (
            [c.id for c in self.creators[:4]],
            [self.creators[0].id] * 2,
            [str(self.creators[0].id).upper(), str(self.creators[0].id)],
            [self.creators[4].id],
            [uuid.uuid4()],
            ["bad"],
        ):
            self.assert_domain(
                lambda ids=ids: creators.set_shortlist(self.user, self.project.id, ids)
            )
            self.assertEqual(list(self.project.shortlist.values_list("id", flat=True)), original)
        foreign = project_for(self.other)
        briefs.save_brief(self.other, foreign.id, brief_data())
        saved_search(foreign, foreign.briefs.first(), [self.creators[4]])
        self.assert_domain(
            lambda: creators.set_shortlist(self.user, self.project.id, [self.creators[4].id])
        )
        self.assert_domain(lambda: creators.set_shortlist(self.other, self.project.id, []))

    def test_keep_rates_and_order_remove_readd_resets_and_empty_clears(self) -> None:
        """Verify keep rates and order remove readd resets and empty clears."""
        self.shortlist()
        creators.set_creator_rate(self.user, self.project.id, self.creators[0].id, 300)
        before = list(self.project.shortlist.values_list("id", "creator_id", "rate_minor"))
        creators.set_shortlist(self.user, self.project.id, [c.id for c in self.creators[1::-1]])
        self.assertEqual(
            list(self.project.shortlist.values_list("id", "creator_id", "rate_minor")), before
        )
        creators.set_shortlist(self.user, self.project.id, [self.creators[1].id])
        self.shortlist()
        self.assertIsNone(self.project.shortlist.get(creator=self.creators[0]).rate_minor)
        creators.set_shortlist(self.user, self.project.id, [])
        self.assertFalse(self.project.shortlist.exists())

    def test_ceil_reserve_unknown_and_zero_are_distinct(self) -> None:
        """Verify ceil reserve unknown and zero are distinct."""
        self.shortlist()
        creators.set_creator_rate(self.user, self.project.id, self.creators[0].id, 0)
        budget = read_project(self.user, self.project.id)["budget"]
        self.assertRegex(budget.pop("version"), r"^[0-9a-f]{64}$")
        self.assertIsNone(budget.pop("plan"))
        self.assertEqual(
            budget,
            {
                "currency": "EUR",
                "budgetMinor": 1001,
                "reserveMinor": 101,
                "knownCostsMinor": 0,
                "remainingMinor": 900,
                "unknownRates": 1,
                "withinKnownBudget": True,
            },
        )
        creators.set_creator_rate(self.user, self.project.id, self.creators[0].id, None)
        self.assertEqual(read_project(self.user, self.project.id)["budget"]["unknownRates"], 2)

    def test_boundary_rate_and_failed_rate_are_atomic(self) -> None:
        """Verify boundary rate and failed rate are atomic."""
        self.shortlist()
        creators.set_creator_rate(self.user, self.project.id, self.creators[0].id, 900)
        for rate in (901, -1, 100_000_001, True, 1.5, "5"):
            self.assert_domain(
                lambda rate=rate: creators.set_creator_rate(
                    self.user, self.project.id, self.creators[1].id, rate
                )
            )
            self.assertIsNone(self.project.shortlist.get(creator=self.creators[1]).rate_minor)
        self.assert_domain(
            lambda: creators.set_creator_rate(self.user, self.project.id, self.creators[3].id, 1)
        )

    def test_brief_budget_and_reserve_changes_cannot_overrun_existing_costs(self) -> None:
        """Verify brief budget and reserve changes cannot overrun existing costs."""
        self.shortlist(1)
        creators.set_creator_rate(self.user, self.project.id, self.creators[0].id, 900)
        for data in (brief_data(budgetMinor=999), brief_data(reserveBps=1010)):
            self.assert_domain(
                lambda data=data: briefs.save_brief(self.user, self.project.id, data)
            )
            self.assertEqual(self.project.briefs.count(), 1)
        second = briefs.save_brief(self.user, self.project.id, brief_data(budgetMinor=2000))
        self.assertEqual(second.version, 2)
        self.assertEqual(BriefRevision.objects.get(pk=self.brief.id).data, brief_data())

    def test_shortlist_revalidates_current_budget_before_mutation(self) -> None:
        """Verify shortlist revalidates current budget before mutation."""
        self.shortlist(1)
        # Simulate an inconsistent stored row: the shortlist operation must reject it.
        self.project.shortlist.update(rate_minor=901)
        self.assert_domain(
            lambda: creators.set_shortlist(
                self.user, self.project.id, [self.creators[0].id, self.creators[1].id]
            )
        )
        self.assertEqual(self.project.shortlist.count(), 1)
        creators.set_shortlist(self.user, self.project.id, [])
        self.assertFalse(self.project.shortlist.exists())

    def test_zero_and_max_budget_and_integer_validation(self) -> None:
        """Verify zero and max budget and integer validation."""
        for value in (0, 100_000_000):
            revision = briefs.save_brief(self.user, self.project.id, brief_data(budgetMinor=value))
            self.assertEqual(revision.data["budgetMinor"], value)
        for data in (
            brief_data(budgetMinor=True),
            brief_data(reserveBps=10001),
            brief_data(budgetMinor=-1),
            brief_data(targetCountries=["ZZ"]),
            brief_data(startDate="20261212"),
            brief_data(genre=" "),
        ):
            self.assert_domain(
                lambda data=data: briefs.save_brief(self.user, self.project.id, data)
            )

    def test_no_brief_budget_is_null_and_clear_is_possible(self) -> None:
        """Verify no brief budget is null and clear is possible."""
        project = project_for(self.user)
        self.assertIsNone(read_project(self.user, project.id)["budget"])
        creators.set_shortlist(self.user, project.id, [])


class DraftTests(DomainFixture, TestCase):
    def test_revisions_are_bound_to_project_and_recipient_and_preserve_edits(self) -> None:
        """Verify revisions are bound to project and recipient and preserve edits."""
        body = "  Hello!\nMy text  "
        first = outreach.save_outreach_draft(self.user, self.project.id, self.creators[0].id, body)
        second = outreach.save_outreach_draft(
            self.user, self.project.id, self.creators[0].id, "Updated"
        )
        third = outreach.save_outreach_draft(
            self.user, self.project.id, self.creators[1].id, "Other"
        )
        self.assertNotEqual(first.id, second.id)
        self.assertEqual(DraftRevision.objects.get(pk=first.id).body, body)
        self.assertEqual(third.project_id, self.project.id)
        self.assertEqual(third.creator_id, self.creators[1].id)
        self.assertEqual(
            [d["id"] for d in read_history(self.user, self.project.id)["drafts"]],
            [str(third.id), str(second.id), str(first.id)],
        )

    def test_length_nonblank_membership_and_ownership(self) -> None:
        """Verify length nonblank membership and ownership."""
        outreach.save_outreach_draft(self.user, self.project.id, self.creators[0].id, "x" * 4000)
        for body in ("", " \n ", "x" * 4001):
            self.assert_domain(
                lambda body=body: outreach.save_outreach_draft(
                    self.user, self.project.id, self.creators[0].id, body
                )
            )
        self.assert_domain(
            lambda: outreach.save_outreach_draft(
                self.user, self.project.id, self.creators[4].id, "hello"
            )
        )
        self.assert_domain(
            lambda: outreach.save_outreach_draft(
                self.other, self.project.id, self.creators[0].id, "hello"
            )
        )
        self.assertEqual(self.project.drafts.count(), 1)

    def test_invitation_history_is_scoped_to_the_current_project(self) -> None:
        """A recipient shared by two projects cannot carry an invitation between them."""
        recipient = self.creators[0]
        CampaignRun.objects.create(
            project=self.project,
            brief=self.brief,
            search=self.search,
            result={"invitationCreatorId": str(recipient.id), "invitationBody": "You are invited."},
        )
        outreach.save_outreach_draft(self.user, self.project.id, recipient.id, "Personal edit")
        other_project = project_for(self.user)
        other_brief = briefs.save_brief(self.user, other_project.id, brief_data())
        saved_search(other_project, other_brief, [recipient])
        other = read_project(self.user, other_project.id)
        self.assertEqual(other["drafts"], [])
        self.assertEqual(other["campaigns"], [])
        current = read_project(self.user, self.project.id)
        self.assertEqual(current["drafts"][0]["body"], "Personal edit")
        self.assertEqual(
            current["campaigns"][0]["result"]["invitationCreatorId"], str(recipient.id)
        )

    def test_database_enforces_body_length_and_rate_constraints(self) -> None:
        """Verify database enforces body length and rate constraints."""
        for body in ("", "a" * 4001):
            with self.assertRaises((IntegrityError, DataError)), transaction.atomic():
                DraftRevision.objects.create(
                    project=self.project, creator=self.creators[0], body=body
                )
        with self.assertRaises(IntegrityError), transaction.atomic():
            ShortlistItem.objects.create(
                project=self.project, creator=self.creators[0], rate_minor=-1
            )


class HistoryExportTests(DomainFixture, TestCase):
    def setUp(self) -> None:
        """Create isolated fixtures for this test case."""
        super().setUp()
        self.client = Client(HTTP_HOST="127.0.0.1")
        self.client.force_login(self.user)

    def audience(self, creator: Creator, share: float) -> DataSnapshot:
        """Persist a fixture audience snapshot with an explicit share and provenance."""
        return DataSnapshot.objects.create(
            project=self.project,
            creator=creator,
            kind="AUDIENCE",
            endpoint="/audience",
            cache_key="key",
            data={
                "countries": [{"countryCode": "UA", "share": share}],
                "measurementWindow": None,
                "coverage": "UNKNOWN",
                "completeness": "PARTIAL",
                "verification": "PROVIDER_ESTIMATE",
            },
            provenance=provenance(),
        )

    def test_latest_audiences_without_deleting_snapshots_or_changing_search(self) -> None:
        """Verify latest audiences without deleting snapshots or changing search."""
        old = copy.deepcopy(self.search.result)
        earlier = self.audience(self.creators[0], 0.2)
        self.audience(self.creators[1], 0.1)
        latest = self.audience(self.creators[0], 0.3)
        project = read_project(self.user, self.project.id)
        history = read_history(self.user, self.project.id)
        self.assertEqual(project["audiences"], history["audiences"])
        self.assertEqual(len(history["audiences"]), 2)
        self.assertEqual(history["audiences"][0]["provenance"]["snapshotId"], str(latest.id))
        self.assertTrue(DataSnapshot.objects.filter(pk=earlier.id).exists())
        self.search.refresh_from_db()
        self.assertEqual(self.search.result, old)
        self.assertEqual(len(export_payload(self.user, self.project.id)["sources"]), 3)

    def test_old_brief_and_provenance_preserved_staleness_only_in_presentation(self) -> None:
        """Verify old brief and provenance preserved staleness only in presentation."""
        original = copy.deepcopy(self.search.result)
        second = briefs.save_brief(self.user, self.project.id, brief_data(genre="pop"))
        project = read_project(self.user, self.project.id)
        self.assertEqual(project["brief"]["id"], str(second.id))
        self.assertEqual([b["version"] for b in project["briefs"]], [2, 1])
        search = project["searches"][0]
        self.assertEqual(search["briefRevisionId"], str(self.brief.id))
        self.assertEqual(search["briefVersion"], 1)
        self.assertTrue(search["matches"][0]["profile"]["provenance"]["isStale"])
        self.assertEqual(search["matches"][0]["medianViews"], "9007199254740993")
        self.search.refresh_from_db()
        self.assertEqual(self.search.result, original)

    def test_research_templates_renders_and_failed_runs_are_in_history_and_export(self) -> None:
        """Verify research templates renders and failed runs are in history and export."""
        research = IdeaResearchRun.objects.create(
            project=self.project,
            brief=self.brief,
            result={"videos": [], "ideas": [], "scope": "QUERY_SAMPLE"},
        )
        template = VideoTemplate.objects.create(
            project=self.project,
            brief=self.brief,
            research=research,
            data={"scenes": [], "caption": "Text"},
        )
        upload = Upload.objects.create(
            owner=self.user, filename="original.mp3", file_path="/private/audio", duration=30
        )
        render = VideoRender.objects.create(
            project=self.project,
            template=template,
            upload=upload,
            status="FAILED",
            error="encoder failed",
            config={"texts": ["a"]},
        )
        failed = CampaignRun.objects.create(
            project=self.project,
            brief=self.brief,
            search=self.search,
            status="FAILED",
            result=None,
            error="failed",
        )
        history = read_history(self.user, self.project.id)
        self.assertEqual(history["campaigns"][0]["id"], str(failed.id))
        self.assertIsNone(history["campaigns"][0]["result"])
        self.assertEqual(history["ideaResearchRuns"][0]["id"], str(research.id))
        self.assertEqual(history["videoTemplates"][0]["id"], str(template.id))
        self.assertEqual(history["videoRenders"][0]["id"], str(render.id))
        self.assertEqual(history["videoRenders"][0]["filename"], "original.mp3")
        self.assertIsNone(history["videoRenders"][0]["fileUrl"])
        self.assertNotIn("/private/audio", json.dumps(history))
        payload = self.client.get(f"/api/projects/{self.project.id}/export").json()
        self.assertEqual(payload["history"], history)
        for key in history:
            self.assertEqual(payload["project"][key], history[key])
        markdown = self.client.get(f"/api/projects/{self.project.id}/export?format=md")
        self.assertIn(str(render.id), markdown.content.decode())
        self.assertIn(str(research.id), markdown.content.decode())
        self.assertIn(str(template.id), markdown.content.decode())

    def test_all_run_lists_have_deterministic_newest_first_uuid_ties(self) -> None:
        """Verify all run lists have deterministic newest first uuid ties."""
        first = self.search
        second = saved_search(self.project, self.brief, self.creators[:1])
        timestamp = timezone.now()
        SearchRun.objects.filter(pk__in=[first.id, second.id]).update(created_at=timestamp)
        self.assertEqual(
            [s["id"] for s in read_history(self.user, self.project.id)["searches"]],
            sorted([str(first.id), str(second.id)], reverse=True),
        )

    def test_export_allowlists_normalized_fields_even_for_nested_json(self) -> None:
        """Verify export allowlists normalized fields even for nested json."""
        secret = "VENDOR_PAYLOAD_MUST_NOT_LEAK"
        self.search.result["rawVendor"] = secret
        self.search.result["matches"][0]["rawVendor"] = secret
        self.search.result["matches"][0]["profile"]["provenance"]["rawVendor"] = secret
        self.search.result["matches"][0]["scoreBreakdown"]["rawVendor"] = {"secret": secret}
        self.search.result["partialErrors"] = [
            {"code": "ERROR", "message": "failed", "rawVendor": secret}
        ]
        self.search.save()
        IdeaResearchRun.objects.create(
            project=self.project,
            brief=self.brief,
            result={
                "rawVendor": secret,
                "stats": {"sampleSize": 0, "rawVendor": secret},
                "videos": [],
                "queryResults": [
                    {
                        "query": "music",
                        "status": "EMPTY",
                        "returnedCount": 0,
                        "provenance": {**provenance(), "rawVendor": secret},
                    }
                ],
            },
        )
        self.audience(self.creators[0], 0.2)
        for format_ in ("json", "md"):
            snapshot = self.project.snapshots.first()
            snapshot.data["rawVendor"] = {"secret": secret}
            snapshot.provenance["rawVendor"] = secret
            snapshot.save(update_fields=["data", "provenance"])
            with patch(
                "socket.create_connection", side_effect=AssertionError("No HTTP during export")
            ):
                response = self.client.get(
                    f"/api/projects/{self.project.id}/export?format={format_}"
                )
            self.assertEqual(response.status_code, 200)
            self.assertNotIn(secret, response.content.decode())
            self.assertNotIn("rawVendor", response.content.decode())
            self.assertIn("charset=utf-8", response["Content-Type"])
            self.assertEqual(
                response["Content-Disposition"],
                f'attachment; filename="akva-{self.project.id}.{format_}"',
            )
            self.assertEqual(response["Cache-Control"], "private,no-store")

    def test_export_auth_methods_format_and_non_disclosing_ids(self) -> None:
        """Verify export auth methods format and non disclosing ids."""
        url = f"/api/projects/{self.project.id}/export"
        self.assertEqual(self.client.get(url + "?format=csv").status_code, 400)
        self.assertEqual(self.client.get("/api/projects/bad/export").status_code, 400)
        self.assertEqual(self.client.post(url).status_code, 405)
        foreign = project_for(self.other)
        missing = self.client.get(f"/api/projects/{uuid.uuid4()}/export")
        denied = self.client.get(f"/api/projects/{foreign.id}/export")
        self.assertEqual(missing.status_code, 404)
        self.assertEqual(denied.status_code, 404)
        self.assertEqual(missing.json()["code"], "NOT_FOUND")
        self.assertEqual(denied.json(), missing.json())
        self.client.logout()
        self.assertEqual(self.client.get(url).status_code, 401)

    def test_export_reports_corrupt_history_without_exposing_stored_data(self) -> None:
        """Distinguish unreadable evidence from a missing project for the owner."""
        self.search.result["matches"][0]["profile"]["provenance"]["retrievedAt"] = "invalid"
        self.search.save(update_fields=["result"])
        self.client.raise_request_exception = False
        response = self.client.get(f"/api/projects/{self.project.id}/export")
        self.assertEqual(response.status_code, 500)
        self.assertEqual(
            response.json(), {"code": "INTERNAL_ERROR", "message": "Internal server error."}
        )
        self.assertEqual(response["Cache-Control"], "private,no-store")

    def test_graphql_full_project_history_and_domain_errors(self) -> None:
        """Verify graphql full project history and domain errors."""
        self.audience(self.creators[0], 0.2)
        query = """query($id:ID!){project(id:$id){id brief{id version} briefs{id}
          searches{id briefRevisionId matches{creatorId profile{handle provenance{isStale}}}}
          audiences{creatorId countries{countryCode share} measurementWindow coverage completeness
          verification provenance{provider endpoint sourceUrl retrievedAt providerObservedAt
          snapshotId isCached isStale missingFields}}
          budget{reserveMinor unknownRates} drafts{id body} videoTemplates{id} videoRenders{id}
          ideaResearchRuns{id} campaigns{id result{invitationBody}} shortlist{creatorId rateMinor}}
          projectHistory(projectId:$id)}"""
        result = self.client.post(
            "/api/graphql/",
            data=json.dumps(
                {
                    "query": query,
                    "variables": {"id": str(self.project.id)},
                }
            ),
            content_type="application/json",
        ).json()
        self.assertNotIn("errors", result)
        self.assertEqual(
            result["data"]["project"]["audiences"], result["data"]["projectHistory"]["audiences"]
        )
        self.client.logout()
        result = self.client.post(
            "/api/graphql/",
            data=json.dumps(
                {
                    "query": "query{projects{id}}",
                }
            ),
            content_type="application/json",
        ).json()
        self.assertEqual(result["errors"][0]["extensions"]["code"], "AUTH_REQUIRED")

    def test_graphql_mutations_use_nullable_rates_and_project_revisions(self) -> None:
        """Verify graphql mutations use nullable rates and project revisions."""

        def execute(query: str, variables: JsonObject) -> JsonObject:
            """Execute."""
            result = self.client.post(
                "/api/graphql/",
                data=json.dumps(
                    {
                        "query": query,
                        "variables": variables,
                    }
                ),
                content_type="application/json",
            ).json()
            self.assertNotIn("errors", result)
            return result["data"]

        execute(
            "mutation($p:ID!,$c:[ID!]!){setShortlist(projectId:$p,creatorIds:$c){id}}",
            {"p": str(self.project.id), "c": [str(self.creators[0].id)]},
        )
        for rate in (0, None):
            result = execute(
                """mutation($p:ID!,$c:ID!,$r:Int){
              setCreatorRate(projectId:$p,creatorId:$c,rateMinor:$r){
              shortlist{rateMinor} budget{unknownRates}}}""",
                {"p": str(self.project.id), "c": str(self.creators[0].id), "r": rate},
            )
            self.assertEqual(result["setCreatorRate"]["shortlist"][0]["rateMinor"], rate)

    def test_graphql_mutation_csrf_and_ownership_do_not_create_drafts(self) -> None:
        """Verify graphql mutation csrf and ownership do not create drafts."""
        client = Client(enforce_csrf_checks=True, HTTP_HOST="127.0.0.1")
        client.force_login(self.user)
        query = {
            "query": (
                "mutation($p:ID!,$c:ID!){"
                'saveOutreachDraft(projectId:$p,creatorId:$c,body:"Hello"){id}}'
            ),
            "variables": {"p": str(self.project.id), "c": str(self.creators[0].id)},
        }
        response = client.post(
            "/api/graphql/", data=json.dumps(query), content_type="application/json"
        )
        self.assertEqual(response.status_code, 403)
        self.assertFalse(self.project.drafts.exists())
        client.force_login(self.other)
        client.get("/api/health/")
        response = client.post(
            "/api/graphql/",
            data=json.dumps(query),
            content_type="application/json",
            HTTP_X_CSRFTOKEN=client.cookies["csrftoken"].value,
        )
        self.assertEqual(response.json()["errors"][0]["extensions"]["code"], "VALIDATION_ERROR")
        self.assertFalse(self.project.drafts.exists())


class ConcurrentEditsTests(DomainFixture, TransactionTestCase):
    def parallel(self, functions: list[Callable[[], object]]) -> list[str]:
        """Parallel."""
        barrier = Barrier(len(functions))

        def worker(function: Callable[..., object]) -> str:
            """Worker."""
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                function()
                return "OK"
            except DomainError as error:
                return error.code
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=len(functions)) as pool:
            return list(pool.map(worker, functions))

    def test_concurrent_budget_edits_cannot_replace_each_other(self) -> None:
        """A second writer must start from the newly applied allocation."""
        from backend.core.creators.planning import apply_budget
        from backend.core.tests.helpers import budget_proposal

        edit = budget_proposal(read_project(self.user, self.project.id)["budget"]["version"])
        outcomes = self.parallel([lambda: apply_budget(self.user, self.project.id, edit)] * 2)
        self.assertCountEqual(outcomes, ["OK", "STALE_BUDGET"])

    def test_concurrent_rates_cannot_overrun_budget(self) -> None:
        """Verify concurrent rates cannot overrun budget."""
        self.shortlist()
        outcomes = self.parallel(
            [
                lambda: creators.set_creator_rate(
                    self.user, self.project.id, self.creators[0].id, 600
                ),
                lambda: creators.set_creator_rate(
                    self.user, self.project.id, self.creators[1].id, 600
                ),
            ]
        )
        self.assertCountEqual(outcomes, ["OK", "VALIDATION_ERROR"])
        self.assertEqual(read_project(self.user, self.project.id)["budget"]["knownCostsMinor"], 600)

    def test_concurrent_brief_versions_are_sequential(self) -> None:
        """Verify concurrent brief versions are sequential."""
        outcomes = self.parallel(
            [
                lambda: briefs.save_brief(self.user, self.project.id, brief_data(genre="pop")),
                lambda: briefs.save_brief(self.user, self.project.id, brief_data(genre="rock")),
            ]
        )
        self.assertEqual(outcomes, ["OK", "OK"])
        self.assertEqual(list(self.project.briefs.values_list("version", flat=True)), [3, 2, 1])

    def test_budget_change_racing_rate_preserves_invariant(self) -> None:
        """Verify budget change racing rate preserves invariant."""
        self.shortlist(1)
        outcomes = self.parallel(
            [
                lambda: briefs.save_brief(self.user, self.project.id, brief_data(budgetMinor=500)),
                lambda: creators.set_creator_rate(
                    self.user, self.project.id, self.creators[0].id, 600
                ),
            ]
        )
        self.assertCountEqual(outcomes, ["OK", "VALIDATION_ERROR"])
        self.assertTrue(read_project(self.user, self.project.id)["budget"]["withinKnownBudget"])

    def test_lock_token_duplicate_exception_cleanup_and_no_long_transaction(self) -> None:
        """Verify lock token duplicate exception cleanup and no long transaction."""
        with operations.operation(self.project) as operation_id:
            self.assertFalse(connection.in_atomic_block)
            self.assertIsInstance(operation_id, uuid.UUID)
            lock = OperationLock.objects.get(key=f"project:{self.project.id}")
            self.assertEqual(lock.operation_id, operation_id)
            self.assert_domain(lambda: self.enter_lock(), code="OPERATION_IN_PROGRESS")
            ApiCall.objects.create(
                project=self.project, endpoint="/profile", operation_id=operation_id, estimated=1
            )
        self.assertFalse(OperationLock.objects.exists())
        self.assertEqual(ApiCall.objects.get().operation_id, operation_id)
        with self.assertRaises(ValueError), operations.operation(self.project):
            raise ValueError("failure")
        self.assertFalse(OperationLock.objects.exists())

    def enter_lock(self) -> None:
        """Enter lock."""
        with operations.operation(self.project):
            pass

    def test_history_survives_fresh_process_and_new_db_connection(self) -> None:
        """Verify history survives fresh process and new db connection."""
        self.shortlist(1)
        creators.set_creator_rate(self.user, self.project.id, self.creators[0].id, 0)
        outreach.save_outreach_draft(self.user, self.project.id, self.creators[0].id, "Saved")
        expected = read_project(self.user, self.project.id)
        parsed = urlsplit(os.environ["DATABASE_URL"])
        test_url = urlunsplit(parsed._replace(path="/" + connection.settings_dict["NAME"]))
        code = """import os,json,django; django.setup()
from django.contrib.auth import get_user_model
from backend.core.projects.serialization import read_project
u=get_user_model().objects.get(pk=os.environ['TEST_USER'])
print(json.dumps(read_project(u,os.environ['TEST_PROJECT'])))"""
        result = subprocess.run(
            [str(Path(settings.BASE_DIR) / ".venv/bin/python"), "-c", code],
            env={
                **os.environ,
                "DATABASE_URL": test_url,
                "DJANGO_SETTINGS_MODULE": "backend.settings",
                "TEST_USER": str(self.user.id),
                "TEST_PROJECT": str(self.project.id),
            },
            cwd=settings.BASE_DIR,
            capture_output=True,
            text=True,
            timeout=20,
            check=True,
        )
        self.assertEqual(json.loads(result.stdout), expected)
