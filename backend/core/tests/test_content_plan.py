"""Campaign capacity, saved evidence, partial generation and post-level workflows."""

from copy import deepcopy
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import Mock, patch

from django.test import TestCase
from django.utils import timezone
from pydantic import ValidationError

from backend.core.campaigns.context import retrieve_context
from backend.core.campaigns.contracts import CampaignResult, ContextBundle, PostBatch
from backend.core.campaigns.editing import PostEdit
from backend.core.campaigns.models import CampaignRun
from backend.core.campaigns.performance import compare, project_learning
from backend.core.campaigns.planning import PlanOptions, schedule
from backend.core.campaigns.services import CampaignService, PlanVersion, refresh_post, save_post
from backend.core.common.types import JsonObject
from backend.core.errors import DomainError
from backend.core.integrations.ollama import GenerationResult
from backend.core.marketing.contracts import TopicSearch
from backend.core.marketing.models import MarketingPlan
from backend.core.marketing.trends import find_trends
from backend.core.tests.test_campaign import seed, valid_copy
from backend.core.tests.test_marketing import strategy
from backend.core.tests.test_research_service import ResearchTestCase


def next_posts(*names: str) -> GenerationResult[PostBatch]:
    """Return unique model copy for a subsequent batch, with no external model calls."""
    posts = [
        valid_copy()
        .posts[0]
        .model_copy(
            update={
                "hook": f"Why do we sing about {name}?",
                "alternateHook": f"Come listen to the {name}.",
                "task": f"Play a song about {name}.",
            }
        )
        for name in names
    ]
    return GenerationResult(PostBatch(posts=posts), "fixture-model", 5)


def version(run: CampaignRun) -> PlanVersion:
    """Address exactly the saved revision under test."""
    return PlanVersion(run.project_id, run.pk, run.result["revision"])


def edited(run: CampaignRun, script_id: str, **fields: object) -> PostEdit:
    """Construct an edit from stored public fields only."""
    script = next(s for s in run.result["videoScripts"] if s["id"] == script_id)
    item = next(p for p in run.result["planItems"] if p["scriptId"] == script_id)
    data = {**script, **item, **fields}
    return PostEdit.model_validate({key: data[key] for key in PostEdit.model_fields})


class ContentPlanTests(TestCase):
    def setUp(self) -> None:
        """Create an isolated release with three solo scripts."""
        self.saved = seed()
        self.owner = self.saved.user
        self.generator = Mock()
        self.generator.generate.return_value = GenerationResult(
            valid_copy().model_copy(update={"invitation": None}), "fixture-model", 5
        )
        self.service = CampaignService(self.generator)

    def test_capacity_goal_dates_and_no_creator_assignment(self) -> None:
        """Every supported cadence stays in range and contains one unique slot per post."""
        for period in (7, 14, 30):
            for weekly in range(1, 8):
                options = PlanOptions(days=period, postsPerWeek=weekly, goal="Followers")
                slots = schedule(options, [], 0)
                self.assertEqual(len(slots), (period * weekly + 6) // 7)
                self.assertEqual(slots[0].direction, "Series")
                self.assertFalse(any(slot.creator for slot in slots))
                self.assertEqual(len({s.offset for s in slots}), len(slots))
                self.assertLess(slots[-1].offset, period)
        for kwargs in (
            {"days": 28},
            {"postsPerWeek": 0},
            {"minutesPerPost": 241},
            {"goal": "Other"},
        ):
            with self.assertRaises(ValidationError):
                PlanOptions.model_validate(kwargs)
        with self.assertRaises(DomainError):
            self.service.generate(
                self.owner,
                self.saved.project.pk,
                options=PlanOptions(days=30, startDate="9999-12-10"),
            )
        self.generator.generate.assert_not_called()

    def test_search_is_not_a_collaboration_requirement(self) -> None:
        """Selecting creator research still allows a solo plan with no invitation."""
        run = self.service.generate(
            self.owner,
            self.saved.project.pk,
            self.saved.search.pk,
            PlanOptions(
                collaborations=False, format="Faceless", resources="Phone only", goal="Community"
            ),
        )
        self.assertIsNone(run.result["invitationBody"])
        self.assertTrue(all(not p["creatorId"] for p in run.result["planItems"]))
        prompt = self.generator.generate.call_args.args[0]
        self.assertEqual(prompt["preferences"]["format"], "Faceless")
        self.assertEqual(prompt["requested_posts"][0]["format"], "Community")
        self.assertEqual(prompt["creator_count"], 0)
        self.assertNotIn("PB-COLLAB", prompt["allowed_evidence_ids"])
        self.assertIn("Original source caption", str(prompt["sources"]))
        self.saved.project.shortlist.update(included=False)
        self.assertFalse(retrieve_context(self.saved.project, self.saved.search.pk).creators)

    def test_resume_after_rejected_batch_keeps_only_saved_posts(self) -> None:
        """A duplicate batch, stale revision, or extra continuation cannot corrupt the plan."""
        run = self.service.generate(
            self.owner,
            self.saved.project.pk,
            options=PlanOptions(days=14, postsPerWeek=2, startDate="2028-02-27"),
        )
        self.assertEqual(run.status, "DRAFT")
        self.assertEqual(run.result["targetPosts"], 4)
        initial = version(run)
        self.generator.generate.return_value = GenerationResult(
            PostBatch(posts=valid_copy().posts[:1]), "fixture-model", 1
        )
        with self.assertRaises(DomainError):
            self.service.extend(self.owner, initial)
        run.refresh_from_db()
        self.assertEqual(len(run.result["planItems"]), 3)
        self.generator.generate.return_value = next_posts("river")
        complete = self.service.extend(self.owner, initial)
        self.assertEqual(complete.status, "OLLAMA")
        self.assertEqual(complete.result["planItems"][-1]["date"], "2028-03-08")
        self.assertEqual(complete.result["videoScripts"][:3], run.result["videoScripts"])
        for request in (initial, version(complete)):
            with self.assertRaises(DomainError):
                self.service.extend(self.owner, request)
        self.assertEqual(self.generator.generate.call_count, 3)

    def test_monthly_plan_has_thirty_stable_scripts(self) -> None:
        """A daily month spans ten batches and preserves the opening strategy and all IDs."""
        run = self.service.generate(
            self.owner, self.saved.project.pk, options=PlanOptions(days=30, postsPerWeek=7)
        )
        for letter in "abcdefghi":
            self.generator.generate.return_value = next_posts(
                f"lake {letter}", f"bridge {letter}", f"beach {letter}"
            )
            run = self.service.extend(self.owner, version(run))
        self.assertEqual(self.generator.generate.call_count, 10)
        self.assertEqual(run.result["revision"], 10)
        self.assertEqual(run.result["strategy"], valid_copy().strategy)
        self.assertEqual(run.status, "OLLAMA")
        self.assertEqual([p["dayOffset"] for p in run.result["planItems"]], list(range(30)))
        self.assertEqual(
            [s["id"] for s in run.result["videoScripts"]], [f"S{i + 1}" for i in range(30)]
        )

    def test_manual_edit_swap_lock_and_regeneration(self) -> None:
        """Swaps preserve post identities and rewriting one unlocked post leaves others intact."""
        run = self.service.generate(self.owner, self.saved.project.pk)
        other = seed()
        edit = edited(
            run, "S1", date="2026-12-31", status="Recorded", locked=True, caption="My cut"
        )
        for user, request in (
            (other.user, version(run)),
            (self.owner, PlanVersion(other.project.pk, run.pk, 1)),
        ):
            with self.assertRaises(DomainError):
                save_post(user, request, "S1", edit)
        changed = save_post(self.owner, version(run), "S1", edit)
        self.assertEqual([p["scriptId"] for p in changed.result["planItems"]], ["S2", "S1", "S3"])
        self.assertEqual(changed.result["videoScripts"][0]["caption"], "My cut")
        with self.assertRaises(DomainError):
            save_post(self.owner, version(changed), "S2", edited(changed, "S2", date=edit.date))
        with self.assertRaises(DomainError):
            self.service.regenerate(self.owner, version(changed), "S1")
        with self.assertRaises(DomainError):
            self.service.regenerate(self.owner, version(run), "S3")
        self.generator.generate.assert_called_once()
        self.generator.generate.return_value = next_posts("sunrise")
        rewritten = self.service.regenerate(self.owner, version(changed), "S2")
        self.assertEqual(rewritten.result["planItems"][1:], changed.result["planItems"][1:])
        self.assertEqual(rewritten.result["planItems"][0]["date"], "2026-12-29")
        self.assertIn("sunrise", rewritten.result["videoScripts"][1]["hook"])

    def test_only_explicit_published_video_lookups_inform_a_later_rewrite(self) -> None:
        """Compare measurements at the same age on the same account, preserving exact counters."""
        run = self.service.generate(self.owner, self.saved.project.pk)
        caller = Mock()
        with self.assertRaises(DomainError):
            refresh_post(self.owner, version(run), "S1", caller)
        caller.assert_not_called()
        for index, count in enumerate([150, 9007199254740993], 1):
            script_id = f"S{index}"
            video_id = f"725678900000{index}"
            url = f"https://www.tiktok.com/@artist/video/{video_id}"
            run = save_post(
                self.owner,
                version(run),
                script_id,
                edited(run, script_id, status="Published", videoUrl=url + "?tracking=test"),
            )
            self.assertEqual(run.result["planItems"][index - 1]["videoUrl"], url)
            caller.return_value.call.return_value = SimpleNamespace(
                payload={
                    "aweme_detail": {
                        "aweme_id": video_id,
                        "author": {"unique_id": "artist"},
                        "create_time": int(
                            (timezone.now() - timedelta(hours=24, minutes=5)).timestamp()
                        ),
                        "statistics": {"play_count": count, "comment_count": 2},
                    }
                }
            )
            run = refresh_post(self.owner, version(run), script_id, caller)
            self.assertEqual(run.result["planItems"][index - 1]["observation"]["views"], str(count))
        self.assertEqual(caller.call_count, 2)
        self.assertEqual(run.result["learning"]["ageHours"], 24)
        with self.assertRaises(DomainError):
            self.service.regenerate(self.owner, version(run), "S1")
        with self.assertRaises(DomainError):
            save_post(
                self.owner, version(run), "S1", edited(run, "S1", status="Idea", videoUrl=None)
            )
        winner = project_learning(self.saved.project, "Discovery")
        self.assertEqual(winner.hook, valid_copy().posts[1].hook)
        self.assertEqual(
            project_learning(self.saved.project, "Community").hook, valid_copy().posts[0].hook
        )
        different = deepcopy(run.result)
        different["planItems"][0]["videoUrl"] = "https://www.tiktok.com/@else/video/7256789000001"
        self.assertIsNone(compare([CampaignResult.model_validate(different)], "Discovery"))
        self.generator.generate.return_value = next_posts("rain")
        self.service.regenerate(self.owner, version(run), "S3")
        prompt = self.generator.generate.call_args.args[0]
        self.assertEqual(prompt["observed_example"]["task"], winner.task)
        self.assertNotIn("9007199254740993", str(prompt))

    def test_solo_plan_rejects_partner_dependent_strategy(self) -> None:
        """Reject a disguised collaboration even without recipient or invitation fields."""
        self.generator.generate.return_value = GenerationResult(
            valid_copy().model_copy(
                update={
                    "invitation": None,
                    "strategy": "Agree on a collaboration for the next clip.",
                }
            ),
            "fixture",
            5,
        )
        with self.assertRaises(DomainError):
            self.service.generate(self.owner, self.saved.project.pk)
        self.assertEqual(CampaignRun.objects.get().status, "FAILED")

    def test_older_calendar_is_readable_without_manufacturing_editable_copy(self) -> None:
        """The nullable contract preserves archived scripts and prevents accidental writes."""
        self.client.force_login(self.owner)
        run = self.service.generate(self.owner, self.saved.project.pk)
        archived = run.result
        for key in ("options", "revision", "targetPosts", "learning", "marketingUsed"):
            del archived[key]
        for item in archived["planItems"]:
            for key in (
                "metric",
                "direction",
                "researchIdeaId",
                "status",
                "locked",
                "videoUrl",
                "observation",
            ):
                del item[key]
        for script in archived["videoScripts"]:
            for key in ("hypothesis", "alternateHook", "cta"):
                del script[key]
        run.save(update_fields=["result"])
        query = """query($p: ID!){project(id:$p){campaigns{result{
                    options{goal} revision planItems{task status} videoScripts{hook cta}}}}}"""
        response = self.graphql(query, {"p": str(self.saved.project.pk)})
        result = response["project"]["campaigns"][0]["result"]
        self.assertIsNone(result["options"])
        self.assertIsNone(result["videoScripts"][0]["cta"])
        self.assertEqual(result["videoScripts"][0]["hook"], valid_copy().posts[0].hook)
        with self.assertRaises(DomainError):
            self.service.regenerate(self.owner, PlanVersion(run.project_id, run.pk, 1), "S1")
        run.refresh_from_db()
        self.assertEqual(run.result, archived)

    def test_no_lookups_for_bad_links_or_wrong_provider_identity(self) -> None:
        """A paid lookup has to match both the handle and the exact linked video ID."""
        run = self.service.generate(self.owner, self.saved.project.pk)
        with self.assertRaises(DomainError):
            save_post(
                self.owner,
                version(run),
                "S1",
                edited(
                    run,
                    "S1",
                    status="Published",
                    videoUrl="https://example.com/@someone/video/78567890123",
                ),
            )
        run = save_post(
            self.owner,
            version(run),
            "S1",
            edited(
                run,
                "S1",
                status="Published",
                videoUrl="https://www.tiktok.com/@artist/video/78567890123",
            ),
        )
        caller = Mock()
        caller.return_value.call.return_value = SimpleNamespace(
            payload={
                "aweme_detail": {
                    "aweme_id": "78567890123",
                    "author": {"unique_id": "wrong"},
                    "create_time": int(timezone.now().timestamp()),
                    "statistics": {"play_count": 500},
                }
            }
        )
        with self.assertRaises(DomainError):
            refresh_post(self.owner, version(run), "S1", caller)
        run.refresh_from_db()
        self.assertIsNone(run.result["planItems"][0]["observation"])

    def test_graphql_preferences_and_edits(self) -> None:
        """Send public input objects through both the generator and edit contracts."""
        self.client.force_login(self.owner)
        query = """mutation($p: ID!, $o: PlanOptionsInput!){
          generateCampaign(projectId:$p,options:$o){id result{
          options{stage days} revision planItems{direction metric status locked}
          videoScripts{alternateHook hypothesis cta}}}}"""
        with patch("backend.core.campaigns.schema.campaign_service", return_value=self.service):
            data = self.graphql(
                query, {"p": str(self.saved.project.pk), "o": PlanOptions().model_dump()}
            )
        self.assertEqual(data["generateCampaign"]["result"]["revision"], 1)
        run = CampaignRun.objects.get()
        query = """mutation($p: ID!, $r: ID!, $e: PostEditInput!){
           saveCampaignPost(projectId:$p,runId:$r,revision:1,scriptId:"S1",edit:$e){
           result{revision planItems{status}}}}"""
        response = self.graphql(
            query,
            {
                "p": str(run.project_id),
                "r": str(run.pk),
                "e": edited(run, "S1", status="Planned").model_dump(),
            },
        )
        self.assertEqual(
            response["saveCampaignPost"]["result"]["planItems"][0]["status"], "Planned"
        )

    def graphql(self, query: str, variables: JsonObject) -> JsonObject:
        """Check the authenticated HTTP boundary against the test database."""
        response = self.client.post(
            "/api/graphql/",
            data={"query": query, "variables": variables},
            content_type="application/json",
            HTTP_HOST="127.0.0.1",
        ).json()
        self.assertNotIn("errors", response)
        return response["data"]


class CampaignResearchTests(ResearchTestCase):
    def test_trends_inform_video_ideas_and_scripts_without_becoming_citations(self) -> None:
        """Freeze examples for new plans and read new ones on explicit rewrites."""
        generator = Mock()
        generator.generate.return_value = GenerationResult(
            valid_copy().model_copy(update={"invitation": None}), "fixture-model", 5
        )
        service = CampaignService(generator)
        earlier = service.generate(self.user, self.project.pk)
        self.assertNotIn("tiktok_examples", generator.generate.call_args.args[0])
        find_trends(
            self.user,
            self.project,
            self.brief.pk,
            TopicSearch(source="topic", topic="indie pop", days=7),
            lambda: self.provider.gateway,
        )
        self.start_research(["indie pop"])
        examples = self.generator.calls[0][0]["tiktok_examples"]
        self.assertEqual(examples["captions"], ["Indie music session 1 #indie"])
        self.assertEqual(len(self.paid()), 1)
        plan = service.generate(self.user, self.project.pk)
        prompt = generator.generate.call_args.args[0]
        self.assertEqual(prompt["tiktok_examples"], examples)
        self.assertEqual(prompt["sources"], [])
        self.assertEqual(plan.context["trend_examples"], examples["captions"])
        generator.generate.return_value = next_posts("sunrise")
        service.regenerate(self.user, version(earlier), "S1")
        self.assertEqual(generator.generate.call_args.args[0]["tiktok_examples"], examples)
        self.assertEqual(len(self.paid()), 1)
        self.assertNotIn("tiktok_examples", retrieve_context(seed().project).copy_context())
        self.project.briefs.create(version=2, data=self.brief.data)
        self.assertNotIn("tiktok_examples", retrieve_context(self.project).copy_context())

    def test_saved_ideas_and_marketing_are_scoped_to_the_current_brief(self) -> None:
        """Use actual saved research structures, including regrouped evidence and budget rules."""
        research = self.start_research()
        MarketingPlan.objects.create(
            brief=self.brief, content=strategy().model_dump(), model="fixture"
        )
        options = PlanOptions(researchRunId=str(research.pk))
        calls = list(self.paid())
        context = retrieve_context(self.project, options=options)
        self.assertEqual(self.paid(), calls)
        self.assertEqual(context.marketing["positioning"], strategy().positioning)
        self.assertNotIn("paid", context.marketing)
        self.assertEqual(context.ideas[0].title, research.result["ideas"][0]["title"])
        self.assertEqual(context.slots[1].direction, "Reference remix")
        self.assertEqual(ContextBundle.model_validate_json(context.model_dump_json()), context)
        with self.assertRaises(DomainError):
            retrieve_context(seed().project, options=options)
        research.result["ideas"][0]["evidenceIds"] = []
        research.save(update_fields=["result"])
        with self.assertRaises(DomainError):
            retrieve_context(self.project, options=options)
