"""Idea research runs, regrouping and pinned ideas against a synthetic vendor."""

import json
import uuid
from copy import deepcopy
from typing import cast
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import Client, TestCase, TransactionTestCase
from pydantic import BaseModel

from backend.core.briefs.models import BriefRevision
from backend.core.common.concurrency import ThreadedRunner
from backend.core.common.models import OperationLock
from backend.core.common.types import JsonObject
from backend.core.errors import DomainError
from backend.core.integrations.models import ApiCall
from backend.core.integrations.ollama import GenerationResult
from backend.core.projects.models import Project
from backend.core.research.contracts import ResearchIdeaCopy
from backend.core.research.ideas import IDEA_TIMEOUT_SECONDS, IdeaWriter
from backend.core.research.inspiration import pinned_inspiration
from backend.core.research.models import IdeaResearchRun
from backend.core.research.runs import ResearchRunRecorder
from backend.core.research.sampling import ResearchSample
from backend.core.research.services import IdeaResearch
from backend.core.tests.test_campaign import BRIEF
from backend.core.tests.test_discovery import HANDLES, InlineRunner, SyntheticVendor, Timer, video
from backend.core.tests.test_provider_gateway import BALANCE, KEY_A, KEYWORDS, Provider
from backend.core.tests.test_scrapecreators import FakeResponse, reply

ENVELOPE: JsonObject = {"success": True, "credits_charged": 1, "credits_remaining": 900}
PAGES: dict[str, list[tuple[int, int]]] = {
    "indie pop": [(0, 1), (1, 2), (2, 3)],
    "bedroom pop": [(2, 1), (3, 4), (4, 5)],
}


def ideas(*aliases: str) -> ResearchIdeaCopy:
    """Return one valid idea citing ``aliases``; each model call writes one idea."""
    return ResearchIdeaCopy(
        title="Quiet studio morning",
        proposal="Film a calm studio routine that slowly builds to the chorus.",
        hook="Wait for the chorus",
        video_ids=list(aliases or ("V01", "V02")),
    )


class ResearchVendor(SyntheticVendor):
    """Keyword pages per query and a configurable credit balance."""

    def __init__(self, failures: dict[tuple[str, str], int] | None = None) -> None:
        """Serve ``PAGES`` with a funded balance."""
        super().__init__(failures)
        self.pages = deepcopy(PAGES)
        self.credits = 1000

    def answer(self, key: str, path: str, params: dict[str, str]) -> FakeResponse:
        """Return keyword pages of ``self.pages`` and the configured balance."""
        query = params.get("query", "")
        if path == BALANCE:
            return reply(200, {"success": True, "creditCount": self.credits})
        if path == KEYWORDS and (path, query) not in self.failures:
            rows = [
                {"aweme_info": video(HANDLES[handle], 1, days)}
                for handle, days in self.pages.get(query, [])
            ]
            return reply(200, {**ENVELOPE, "search_item_list": rows})
        return super().answer(key, path, params)


class ScriptedGenerator:
    """Return a fixed model output or raise a fixed error, recording every call."""

    def __init__(self, outcome: ResearchIdeaCopy | DomainError) -> None:
        """Bind the outcome of every call."""
        self.outcome = outcome
        self.calls: list[tuple[JsonObject, str, float]] = []

    def generate[T: BaseModel](
        self, context: JsonObject, output_model: type[T], *, task: str, timeout_seconds: float
    ) -> GenerationResult[T]:
        """Record the call; return the scripted output or raise the scripted error."""
        self.calls.append((context, task, timeout_seconds))
        if isinstance(self.outcome, DomainError):
            raise self.outcome
        return GenerationResult(cast(T, self.outcome), "fixture-model", 5)


class ResearchSetup:
    """Project, brief, funded provider and scripted generator shared by the tests."""

    def prepare(self) -> None:
        """Create a project with a confirmed brief and a funded provider key."""
        self.user = get_user_model().objects.create_user(username=f"research-{uuid.uuid4()}")
        self.project = Project.objects.create(
            owner=self.user, title="Moment", artist="Artist", source_url="https://example.org/t"
        )
        self.brief = BriefRevision.objects.create(
            project=self.project, version=1, data=deepcopy(BRIEF)
        )
        self.vendor = ResearchVendor()
        self.provider = Provider.build(self.vendor, (KEY_A,))
        self.provider.account.refresh()
        self.generator = ScriptedGenerator(ideas())
        self.research = self.build()

    def build(
        self, timer: Timer | None = None, runner: InlineRunner | ThreadedRunner | None = None
    ) -> IdeaResearch:
        """Compose research over the stubbed provider as the application does."""
        return IdeaResearch(
            self.provider.gateway,
            self.provider.ledger,
            ResearchRunRecorder(self.provider.ledger),
            IdeaWriter(self.generator),
            runner or InlineRunner(),
            timer=timer or Timer(0.1),
        )

    def start_research(self, queries: list[str] | None = None, days: int = 7) -> IdeaResearchRun:
        """Run research as the project owner."""
        return self.research.run(
            self.user, self.project.pk, queries or ["indie pop", "bedroom pop"], days
        )

    def paid(self) -> list[str]:
        """Return the paths of paid vendor requests in order."""
        return [path for _, path in self.vendor.log if path != BALANCE]


class ResearchTestCase(ResearchSetup, TestCase):
    def setUp(self) -> None:
        """Prepare the shared fixtures inside the test transaction."""
        self.prepare()


class RunTests(ResearchTestCase):
    def test_live_run_merges_pages_and_saves_validated_ideas(self) -> None:
        """Fetch each query once, dedupe videos and keep the model's valid ideas."""
        run = self.start_research()
        self.assertEqual((run.status, run.credits, run.language), ("LIVE", 2, "en"))
        self.assertEqual(
            (run.generation_mode, run.model, run.error), ("OLLAMA", "fixture-model", "")
        )
        data = run.result
        self.assertEqual(data["stats"]["returnedRecords"], 6)
        self.assertEqual(data["stats"]["duplicateRecords"], 1)
        self.assertEqual(data["stats"]["sampleSize"], 5)
        self.assertEqual([q["status"] for q in data["queryResults"]], ["API", "API"])
        self.assertTrue(data["llmOutputValidated"])
        self.assertEqual(data["scope"], "QUERY_SAMPLE")
        idea = data["ideas"][0]
        self.assertEqual((idea["id"], idea["hook"]), ("I1", "Wait for the chorus"))
        self.assertEqual([v["evidenceAlias"] for v in idea["referenceVideos"]], ["V01", "V02"])
        snapshots = {str(q["provenance"]["snapshotId"]) for q in data["queryResults"]}
        self.assertTrue(set(idea["evidenceIds"]) <= snapshots)
        context, task, timeout = self.generator.calls[0]
        self.assertEqual((task, timeout), ("research", IDEA_TIMEOUT_SECONDS))
        self.assertEqual(len(context["descriptions"]), 5)
        self.assertEqual(
            set(ApiCall.objects.exclude(endpoint=BALANCE).values_list("operation_id", flat=True)),
            {run.pk},
        )
        self.assertFalse(OperationLock.objects.exists())

    def test_repeat_run_is_cached_and_free(self) -> None:
        """Serve identical queries from project snapshots without new calls."""
        self.start_research()
        calls = len(self.paid())
        run = self.start_research()
        self.assertEqual((run.status, run.credits), ("CACHED", 0))
        self.assertEqual(len(self.paid()), calls)

    def test_failed_query_is_partial(self) -> None:
        """Keep the pages that arrived and report the failed query."""
        self.vendor.failures[(KEYWORDS, "bedroom pop")] = 500
        run = self.start_research()
        self.assertEqual((run.status, run.generation_mode), ("PARTIAL", "OLLAMA"))
        errors = run.result["partialErrors"]
        self.assertEqual([e["query"] for e in errors], ["bedroom pop"])
        self.assertEqual(run.result["stats"]["sampleSize"], 3)

    def test_every_query_failing_saves_failed_and_raises(self) -> None:
        """Raise the first page error after saving the run as FAILED."""
        self.vendor.failures[(KEYWORDS, "indie pop")] = 500
        self.vendor.failures[(KEYWORDS, "bedroom pop")] = 500
        with self.assertRaises(DomainError) as raised:
            self.start_research()
        run = IdeaResearchRun.objects.get()
        self.assertEqual(run.status, "FAILED")
        self.assertTrue(run.error.startswith(raised.exception.code))
        self.assertEqual(self.generator.calls, [])
        self.assertFalse(OperationLock.objects.exists())

    def test_empty_window_skips_the_model(self) -> None:
        """Save EMPTY with INSUFFICIENT_DATA when no video is inside the window."""
        self.vendor.pages = {"indie pop": [(0, 20), (1, 25)]}
        run = self.start_research(["indie pop"])
        self.assertEqual((run.status, run.generation_mode), ("EMPTY", "NOT_RUN"))
        self.assertTrue(run.error.startswith("INSUFFICIENT_DATA"))
        self.assertEqual(run.result["stats"]["excludedOutsideWindow"], 2)
        self.assertEqual(self.generator.calls, [])

    def test_model_failure_keeps_the_paid_sample(self) -> None:
        """Return the run with generation FAILED and its videos for regrouping."""
        self.generator.outcome = DomainError("LLM_UNAVAILABLE", "The generation service is down.")
        run = self.start_research()
        self.assertEqual((run.status, run.generation_mode), ("LIVE", "FAILED"))
        self.assertEqual(run.error, "LLM_UNAVAILABLE: The generation service is down.")
        self.assertEqual((run.result["ideas"], len(run.result["videos"])), ([], 5))
        self.assertFalse(run.result["llmOutputValidated"])

    def test_only_valid_distinct_ideas_survive_successive_calls(self) -> None:
        """Reject unknown citations and repeated titles without losing a valid idea."""
        with patch.object(
            self.generator,
            "generate",
            side_effect=[
                GenerationResult(ideas(alias), "fixture-model", 5)
                for alias in ("V09", "V01", "V02")
            ],
        ) as generate:
            run = self.start_research()
        self.assertEqual(generate.call_count, 3)
        for call in generate.call_args_list:
            self.assertIs(call.args[1], ResearchIdeaCopy)
        self.assertEqual(len(run.result["ideas"]), 1)
        self.assertEqual(run.result["ideas"][0]["referenceVideos"][0]["evidenceAlias"], "V01")

    def test_invalid_ideas_fail_generation(self) -> None:
        """Treat output with no valid idea as a failed generation."""
        self.generator.outcome = ideas("V09")
        run = self.start_research()
        self.assertEqual(run.generation_mode, "FAILED")
        self.assertIn("No generated research idea passed validation", run.error)

    def test_fetch_cutoff_skips_late_pages(self) -> None:
        """Skip pages after 55 seconds and still write ideas from the pages already read."""
        self.research = self.build(timer=Timer(30))
        run = self.start_research()
        self.assertEqual(run.status, "PARTIAL")
        self.assertEqual(run.result["partialErrors"][0]["code"], "DEADLINE_EXCEEDED")
        self.assertEqual(run.generation_mode, "OLLAMA")
        self.assertEqual(self.paid(), [KEYWORDS])

    def test_each_idea_is_one_bounded_call_within_the_budget(self) -> None:
        """Write one idea per call of at most a minute and stop once the budget is spent."""
        run = self.start_research()
        sample = ResearchSample(list(run.result["videos"]))
        self.generator.calls.clear()
        writer = IdeaWriter(self.generator, Timer(0))
        generation = writer.write(self.project, self.brief, ["indie pop"], sample, 180)
        self.assertEqual(len(self.generator.calls), 3)
        self.assertEqual(len(generation.ideas), 1)
        self.assertTrue(
            all(timeout == IDEA_TIMEOUT_SECONDS for _, _, timeout in self.generator.calls)
        )
        written = [context["written"] for context, _, _ in self.generator.calls]
        self.assertEqual(written[0], [])
        self.assertEqual(written[1][0]["title"], ideas().title)
        self.generator.calls.clear()
        late = IdeaWriter(self.generator, Timer(170)).write(
            self.project, self.brief, ["indie pop"], sample, 180
        )
        self.assertEqual((len(self.generator.calls), late.mode), (1, "OLLAMA"))
        spent = writer.write(self.project, self.brief, ["indie pop"], sample, 0)
        self.assertTrue(spent.error.startswith("DEADLINE_EXCEEDED"))

    def test_quota_is_checked_before_any_run(self) -> None:
        """Refuse when the queries' upper credit bound is not spendable."""
        self.vendor.credits = 21
        self.provider.account.refresh()
        with self.assertRaises(DomainError) as raised:
            self.start_research()
        self.assertEqual(raised.exception.code, "QUOTA_EXCEEDED")
        self.assertFalse(IdeaResearchRun.objects.exists())

    def test_requires_a_brief_and_valid_input(self) -> None:
        """Reject missing briefs, bad windows and repeated queries without runs."""
        for queries, days in [(["indie pop"], 14), (["a", "A "], 7), ([], 7)]:
            with self.subTest(queries=queries, days=days), self.assertRaises(DomainError) as raised:
                self.research.run(self.user, self.project.pk, queries, days)
            self.assertEqual(raised.exception.code, "VALIDATION_ERROR")
        self.brief.delete()
        with self.assertRaises(DomainError):
            self.start_research()
        self.assertFalse(IdeaResearchRun.objects.exists())


class PlanTests(ResearchTestCase):
    def test_plan_estimates_without_provider_calls(self) -> None:
        """Return a cost estimate independent of the configured provider and balance."""
        calls = len(self.vendor.log)
        plan = IdeaResearch.plan(self.user, self.project.pk, ["indie pop", "lofi"], 30)
        self.assertEqual(plan.queries, ["indie pop", "lofi"])
        self.assertEqual(plan.credit_bound, 2)
        self.assertEqual(len(self.vendor.log), calls)

    def test_empty_queries_are_suggested_from_the_brief(self) -> None:
        """Suggest keyword, keyword + genre and POV queries."""
        plan = IdeaResearch.plan(self.user, self.project.pk, [], 7)
        self.assertEqual(plan.queries, ["music", "music indie", "music POV"])
        self.assertEqual(plan.credit_bound, 3)


class RegroupTests(ResearchTestCase):
    def test_regroup_reuses_the_saved_sample_without_calls(self) -> None:
        """Save a SAVED_DATA child with new ideas, no credits and no vendor calls."""
        self.generator.outcome = DomainError("LLM_UNAVAILABLE", "The generation service is down.")
        parent = self.start_research()
        calls = len(self.vendor.log)
        self.generator.outcome = ideas("V03")
        child = self.research.regroup(self.user, self.project.pk, parent.pk)
        self.assertEqual(len(self.vendor.log), calls)
        self.assertEqual(
            (child.status, child.credits, child.generation_mode), ("SAVED_DATA", 0, "OLLAMA")
        )
        self.assertEqual((child.parent_run, child.brief, child.days), (parent, parent.brief, 7))
        self.assertEqual(child.queries, parent.queries)
        data = child.result
        self.assertEqual(
            (data["scope"], data["parentResearchRunId"]), ("SAVED_DATA", str(parent.pk))
        )
        self.assertEqual(data["videos"], parent.result["videos"])
        self.assertEqual(data["stats"], parent.result["stats"])
        self.assertEqual(data["ideas"][0]["referenceVideos"][0]["evidenceAlias"], "V03")

    def test_regroup_requires_a_saved_sample(self) -> None:
        """Reject unknown, failed, empty and foreign runs."""
        self.vendor.pages = {"indie pop": [(0, 20)]}
        empty = self.start_research(["indie pop"])
        other = Project.objects.create(
            owner=self.user, title="Other", artist="Artist", source_url="https://example.org/o"
        )
        for project, run_id in [
            (self.project, uuid.uuid4()),
            (self.project, empty.pk),
            (other, empty.pk),
        ]:
            with self.subTest(run=run_id), self.assertRaises(DomainError) as raised:
                self.research.regroup(self.user, project.pk, run_id)
            self.assertEqual(raised.exception.code, "VALIDATION_ERROR")


class InspirationTests(ResearchTestCase):
    def test_pinned_idea_payload(self) -> None:
        """Return the template inspiration of a generated idea."""
        run = self.start_research()
        inspiration = pinned_inspiration(self.project, run.pk, "I1")
        payload = inspiration.payload()
        self.assertEqual(
            {key: payload[key] for key in ("researchRunId", "ideaId", "days", "generationMode")},
            {"researchRunId": str(run.pk), "ideaId": "I1", "days": 7, "generationMode": "OLLAMA"},
        )
        self.assertEqual(payload["evidenceIds"], run.result["ideas"][0]["evidenceIds"])

    def test_unknown_or_ungenerated_ideas_are_rejected(self) -> None:
        """Reject missing ideas, failed generations and other projects' runs."""
        run = self.start_research()
        self.generator.outcome = DomainError("LLM_UNAVAILABLE", "The generation service is down.")
        failed = self.start_research(["lofi"])
        other = Project.objects.create(
            owner=self.user, title="Other", artist="Artist", source_url="https://example.org/o"
        )
        for project, run_id, idea_id in [
            (self.project, run.pk, "I9"),
            (self.project, failed.pk, "I1"),
            (other, run.pk, "I1"),
        ]:
            with self.subTest(idea=idea_id), self.assertRaises(DomainError) as raised:
                pinned_inspiration(project, run_id, idea_id)
            self.assertEqual(raised.exception.code, "VALIDATION_ERROR")


class GraphQLTests(ResearchTestCase):
    def execute(self, query: str, variables: JsonObject, *, login: bool = True) -> JsonObject:
        """Run a GraphQL operation, as the project owner by default, with research stubbed."""
        client = Client(HTTP_HOST="127.0.0.1")
        if login:
            client.force_login(self.user)
        with patch("backend.core.research.schema.idea_research", return_value=self.research):
            response = client.post(
                "/api/graphql/",
                data=json.dumps({"query": query, "variables": variables}),
                content_type="application/json",
            )
        return response.json()

    PLAN = (
        "query($p: ID!, $q: [String!]!, $d: Int!) { ideaResearchPlan(projectId: $p,"
        " queries: $q, days: $d) { queries maxQueries maxVideos"
        " estimatedCredits availableToSpend } }"
    )
    RUN = (
        "mutation($p: ID!, $q: [String!]!, $d: Int!) { runIdeaResearch(projectId: $p,"
        " queries: $q, days: $d) { id status creditsCharged generationMode language"
        " data } }"
    )
    REGROUP = (
        "mutation($p: ID!, $r: ID!) { regroupIdeaResearch(projectId: $p, researchRunId: $r)"
        " { status creditsCharged data } }"
    )

    def test_video_suggestions_do_not_require_provider_or_model_configuration(self) -> None:
        """An authorized brief can suggest searches without constructing paid services."""
        client = Client(HTTP_HOST="127.0.0.1")
        client.force_login(self.user)
        query = self.PLAN.replace(" availableToSpend", "")
        variables = {"p": str(self.project.pk), "q": [], "d": 7}
        with (
            patch("backend.core.research.schema.idea_research") as research,
            patch("backend.core.research.types.credit_ledger") as ledger,
        ):
            response = client.post(
                "/api/graphql/",
                data={"query": query, "variables": variables},
                content_type="application/json",
            ).json()
        research.assert_not_called()
        ledger.assert_not_called()
        self.assertNotIn("errors", response)
        self.assertEqual(
            response["data"]["ideaResearchPlan"]["queries"], ["music", "music indie", "music POV"]
        )
        self.assertFalse(IdeaResearchRun.objects.exists())

    def test_operations_return_public_records(self) -> None:
        """Expose plan, run and regroup through the published contract."""
        project = str(self.project.pk)
        with patch("backend.core.research.types.credit_ledger", return_value=self.provider.ledger):
            plan = self.execute(self.PLAN, {"p": project, "q": [], "d": 7})
        self.assertEqual(
            plan["data"]["ideaResearchPlan"],
            {
                "queries": ["music", "music indie", "music POV"],
                "maxQueries": 3,
                "maxVideos": 30,
                "estimatedCredits": 3,
                "availableToSpend": 80,
            },
        )
        run = self.execute(self.RUN, {"p": project, "q": ["indie pop"], "d": 7})
        self.assertNotIn("errors", run)
        saved = run["data"]["runIdeaResearch"]
        self.assertEqual(
            {key: saved[key] for key in ("status", "creditsCharged", "generationMode", "language")},
            {"status": "LIVE", "creditsCharged": 1, "generationMode": "OLLAMA", "language": "en"},
        )
        self.assertEqual(
            (saved["data"]["ideas"][0]["id"], saved["data"]["scope"]), ("I1", "QUERY_SAMPLE")
        )
        regroup = self.execute(self.REGROUP, {"p": project, "r": saved["id"]})
        child = regroup["data"]["regroupIdeaResearch"]
        self.assertEqual((child["status"], child["creditsCharged"]), ("SAVED_DATA", 0))
        self.assertEqual(
            (child["data"]["scope"], child["data"]["parentResearchRunId"]),
            ("SAVED_DATA", saved["id"]),
        )

    def test_runs_without_a_sample_expose_null_data(self) -> None:
        """A FAILED or RUNNING run reads back with null data; a finished one keeps its data."""
        project = str(self.project.pk)
        self.vendor.failures[(KEYWORDS, "indie pop")] = 500
        failed = self.execute(self.RUN, {"p": project, "q": ["indie pop"], "d": 7})
        self.assertIn("errors", failed)
        self.vendor.failures.clear()
        self.execute(self.RUN, {"p": project, "q": ["bedroom pop"], "d": 7})
        running = IdeaResearchRun.objects.create(
            project=self.project, brief=self.brief, queries=["dream pop"], days=7
        )
        runs = self.execute(
            "query($id: ID!) { project(id: $id) { ideaResearchRuns { id status data } } }",
            {"id": project},
        )["data"]["project"]["ideaResearchRuns"]
        by_status = {run["status"]: run for run in runs}
        self.assertIsNone(by_status["FAILED"]["data"])
        self.assertIsNone(by_status["RUNNING"]["data"])
        self.assertEqual(by_status["RUNNING"]["id"], str(running.pk))
        self.assertEqual(by_status["LIVE"]["data"]["scope"], "QUERY_SAMPLE")

    def test_anonymous_operations_require_authentication(self) -> None:
        """Refuse every research operation without a session."""
        project = str(self.project.pk)
        for query, variables in [
            (self.PLAN, {"p": project, "q": ["indie pop"], "d": 7}),
            (self.RUN, {"p": project, "q": ["indie pop"], "d": 7}),
            (self.REGROUP, {"p": project, "r": str(uuid.uuid4())}),
        ]:
            with self.subTest(query=query[:30]):
                result = self.execute(query, variables, login=False)
                self.assertEqual(result["errors"][0]["extensions"]["code"], "AUTH_REQUIRED")
        self.assertEqual(self.paid(), [])


class ThreadedResearchTests(ResearchSetup, TransactionTestCase):
    def test_parallel_pages_match_sequential_results(self) -> None:
        """Fetch pages on worker threads with their own connections and keep query order."""
        self.prepare()
        run = self.build(runner=ThreadedRunner(3)).run(
            self.user, self.project.pk, ["indie pop", "bedroom pop"], 7
        )
        self.assertEqual((run.status, run.credits), ("LIVE", 2))
        self.assertEqual(
            [q["query"] for q in run.result["queryResults"]], ["indie pop", "bedroom pop"]
        )
        self.assertFalse(OperationLock.objects.exists())
