"""Track draft grounding, metadata receipts, paid consent, and identity boundaries."""

import io
import json
from collections.abc import Callable
from datetime import UTC, date, datetime
from unittest.mock import Mock, patch
from uuid import UUID

from django.contrib.auth.models import AnonymousUser, User
from django.test import SimpleTestCase, TestCase
from pydantic import ValidationError

from backend.core.briefs.proposals import BriefChanges, ReleaseBrief
from backend.core.creators.budget import allocation, latest_budget
from backend.core.creators.models import BudgetRevision
from backend.core.errors import DomainError
from backend.core.intake.contracts import (
    BriefDiscussion,
    ConversationHistory,
    IntakeRequest,
    IntakeResponse,
    SourceObservation,
    TurnRequest,
)
from backend.core.intake.conversations import ConversationService
from backend.core.intake.drafts import (
    STEP_TIMEOUT_SECONDS,
    STEPS,
    ContentPart,
    DraftPart,
    DraftRequest,
    IdeaPart,
    LaunchPart,
    MarketPart,
)
from backend.core.intake.models import ConversationMessage
from backend.core.intake.receipts import observed_release
from backend.core.intake.serialization import conversation_payload
from backend.core.intake.services import IntakeService
from backend.core.intake.sources import source_target
from backend.core.integrations.metadata import PublicSourceReader
from backend.core.integrations.ollama import GenerationResult
from backend.core.integrations.scrapecreators.parsing import ResponseParser
from backend.core.integrations.scrapecreators.requests import Endpoints, ProviderRequest
from backend.core.projects.models import Project
from backend.core.tests.helpers import csrf_client, csrf_headers


def track() -> SourceObservation:
    """Return isolated public metadata with a known genre and no audience claims."""
    return SourceObservation(
        kind="track",
        provider="Apple Music",
        url="https://music.apple.com/us/song/123",
        retrieved_at=datetime.now(UTC).isoformat(),
        title="Evening Light",
        artist="Test Artist",
        genre="Indie pop",
        artist_role="performer",
    )


TODAY = date(2026, 12, 12)


def proposal() -> ReleaseBrief:
    """Supply a structured model proposal with a distinct direction for each card."""
    return ReleaseBrief.model_validate(
        {
            "freeText": "Build an evening city series around the title.",
            "genre": "Pop",
            "keywords": ["city walks", "indie"],
            "languages": ["en"],
            "targetCountries": ["GB"],
            "budgetMinor": 43000,
            "reserveBps": 1000,
            "startDate": "2027-01-15",
            "actions": {
                "creators": "Find night street photographers.",
                "plan": "Post a sunset teaser before the night version.",
                "video": "Match a street light turning on to a cut.",
                "budget": "Split the pilot between two short clips.",
                "marketing": "Test local city guides.",
            },
        }
    )


def parts() -> dict[type[DraftPart], DraftPart]:
    """Split the fixture proposal into the parts each model step returns."""
    data = proposal().model_dump(mode="json", by_alias=True)
    actions = data.pop("actions")
    data.pop("startDate")
    return {
        MarketPart: MarketPart.model_validate(
            {
                key: data[key]
                for key in ("genre", "keywords", "languages", "targetCountries", "targetRegion")
            }
        ),
        IdeaPart: IdeaPart(
            freeText=data["freeText"],
            postsPerMarket=2,
            postCapEur=150,
            productionEur=57,
            promotionEur=30,
            reservePercent=10,
            rationale="Compare two indie formats before expanding beyond one market.",
        ),
        LaunchPart: LaunchPart.model_validate(
            {key: actions[key] for key in ("creators", "plan", "budget")}
        ),
        ContentPart: ContentPart.model_validate(
            {key: actions[key] for key in ("video", "marketing")}
        ),
    }


def scripted_parts(
    free_text: str | None = None, model: str = "isolated-model"
) -> Callable[..., GenerationResult]:
    """Return a fake generation answering each step with its fixture part."""

    def generate(context: object, output: type[DraftPart], **options: object) -> GenerationResult:
        """Return the part for ``output``, with the idea text replaced when given."""
        part = parts()[output]
        if free_text is not None and output is IdeaPart:
            part = part.model_copy(update={"free_text": free_text})
        return GenerationResult(part, model, 1)

    return generate


scripted = scripted_parts()


def drafted(service: IntakeService, link: IntakeRequest, actor: object = None) -> IntakeResponse:
    """Run every draft step for a link, as the page does, and return the finished answer."""
    step = service.draft(DraftRequest(messages=link.messages), actor, today=TODAY)
    while step.draft is not None:
        step = service.draft(
            DraftRequest(
                draftToken=step.draft.token, researchAction="skip" if step.draft.research else None
            ),
            actor,
            today=TODAY,
        )
    return step.result


class ProposalSchemaTests(SimpleTestCase):
    def test_total_edit_preserves_reserve_and_replaces_outdated_total(self) -> None:
        """A budget-only message cannot change the reserve or leave an old quote in the card."""
        brief = proposal()
        brief.actions.budget = "Allocate 43000 cents for two clips."
        updated = BriefChanges(budgetEur=600, reservePercent=1).apply(
            brief, "Set the budget to 600 EUR, leave everything else unchanged."
        )
        self.assertEqual(updated.reserve_bps, 1000)
        self.assertEqual(updated.budget_minor, 60000)
        self.assertEqual(updated.actions.budget, "Allocate 60000 cents for two clips.")
        self.assertEqual(brief.actions.budget, "Allocate 43000 cents for two clips.")
        changed = BriefChanges(reservePercent=25).apply(updated, "Set the reserve to 25.")
        self.assertEqual(changed.reserve_bps, 2500)

    def test_list_edits_change_items_and_keep_the_rest(self) -> None:
        """Adding or removing one item keeps the other keywords, languages and markets."""
        brief = proposal()
        updated = BriefChanges(
            addKeywords=["retro", "Indie"],
            removeKeywords=["CITY WALKS"],
            addCountries=["UK", "DE"],
            addLanguages=["German"],
        ).apply(brief, "Add retro and Germany, drop city walks.")
        self.assertEqual(updated.keywords, ["indie", "retro"])
        self.assertEqual(updated.target_countries, ["GB", "DE"])
        self.assertEqual(updated.languages, ["en", "German"])
        self.assertEqual(brief.keywords, ["city walks", "indie"])
        with self.assertRaises(ValueError):
            BriefChanges(removeCountries=["GB"]).apply(brief, "Remove the UK.")
        with self.assertRaises(ValueError):
            BriefChanges(addCountries=["XX"]).apply(brief, "Add XX.")

    def test_cards_change_by_name_and_chat_units_are_euros_and_percent(self) -> None:
        """Change only the named card and show the brief in the units the edits use."""
        brief = proposal()
        updated = BriefChanges(
            cards=[{"card": "video", "text": "Open on a neon sign flickering at dusk."}]
        ).apply(brief, "Make the video idea about neon signs.")
        self.assertEqual(updated.actions.video, "Open on a neon sign flickering at dusk.")
        self.assertEqual(updated.actions.plan, brief.actions.plan)
        with self.assertRaises(ValidationError):
            BriefChanges(cards=[{"card": "video", "text": "2"}])
        view = brief.in_chat_units()
        self.assertEqual((view["budgetEur"], view["reservePercent"]), (430, 10))
        self.assertNotIn("budgetMinor", view)

    def test_country_generation_uses_bounded_syntax_and_validates_actual_markets(self) -> None:
        """Keep constrained decoding small and normalize the common UK label to ISO GB."""
        items = ReleaseBrief.model_json_schema()["$defs"]["Country"]
        self.assertNotIn("enum", items)
        self.assertEqual(items["pattern"], "^[A-Z]{2}$")
        data = proposal().model_dump(mode="json", by_alias=True)
        data["targetCountries"] = ["UK", "US"]
        self.assertEqual(ReleaseBrief.model_validate(data).target_countries, ["GB", "US"])

    def test_draft_parts_and_chat_edits_enforce_the_same_card_and_market_rules(self) -> None:
        """Reject numeric card labels and unknown markets before publishing a proposal."""
        draft = parts()
        for part, key in ((LaunchPart, "budget"), (ContentPart, "video")):
            with self.subTest(step=part), self.assertRaises(ValidationError):
                part.model_validate({**draft[part].model_dump(), key: "1200000000000"})
        with self.assertRaises(ValidationError):
            BriefChanges(cards=[{"card": "video", "text": "1200000000000"}])
        market = draft[MarketPart].model_dump()
        market["target_countries"] = ["UK"]
        self.assertEqual(MarketPart.model_validate(market).target_countries, ["GB"])
        with self.assertRaises(ValidationError):
            MarketPart.model_validate({**market, "target_countries": ["XX"]})

    def test_model_schema_requires_a_complete_bounded_proposal(self) -> None:
        """Reject missing actions, invalid dates, fabricated codes, and noninteger money."""
        for values in (
            {"actions": {}},
            {"actions": {**proposal().actions.model_dump(), "creators": "2"}},
            {"actions": {**proposal().actions.model_dump(), "budget": "1200000000000"}},
            {"budgetMinor": True},
            {"budgetMinor": None},
            {"budgetMinor": 1.5},
            {"budgetMinor": -1},
            {"reserveBps": 10001},
            {"targetCountries": ["EU"]},
            {"targetCountries": ["XX"]},
            {"targetCountries": ["us", "uk"]},
            {"startDate": "2027-02-30"},
        ):
            with self.subTest(values=values), self.assertRaises(ValidationError):
                ReleaseBrief.model_validate(
                    {**proposal().model_dump(mode="json", by_alias=True), **values}
                )


class TrackBriefTests(TestCase):
    def setUp(self) -> None:
        """Bind isolated generation and source collaborators without network access."""
        self.reader, self.generator = Mock(), Mock()
        self.reader.inspect.return_value = track()
        self.generator.generate.side_effect = scripted
        self.service = IntakeService(self.generator, self.reader)
        self.chats = ConversationService(self.service)
        self.link = IntakeRequest(messages=[{"role": "user", "content": track().url}])

    def test_guest_gets_a_complete_proposal_without_working_through_a_form(self) -> None:
        """Return a budget and all card actions from one link while preserving source facts."""
        answer = drafted(self.service, self.link)
        self.assertEqual(answer.brief.genre, "Indie pop")
        self.assertEqual(answer.brief.budget_minor, 43000)
        self.assertEqual(answer.brief.start_date, TODAY)
        self.assertEqual(answer.brief.actions.video, proposal().actions.video)
        self.assertIsNone(answer.project_id)
        self.assertFalse(Project.objects.exists())
        self.assertEqual(observed_release(answer.source_token).brief, answer.brief)
        calls = self.generator.generate.call_args_list
        self.assertEqual([call.args[1] for call in calls], [step.output for step in STEPS])
        self.assertTrue(
            all(call.kwargs["timeout_seconds"] == STEP_TIMEOUT_SECONDS for call in calls)
        )
        self.assertEqual(len({call.kwargs["task"] for call in calls}), 1)
        self.reader.inspect.assert_called_once()

    def test_draft_shows_the_track_first_and_retries_one_failed_step(self) -> None:
        """Start without a model call, keep finished parts and never inspect the link again."""
        start = self.service.draft(DraftRequest(messages=self.link.messages), today=TODAY)
        self.assertEqual((start.draft.next, start.draft.parts), ("market", {}))
        self.assertEqual(start.draft.source.title, "Evening Light")
        self.generator.generate.assert_not_called()
        market = self.service.draft(DraftRequest(draftToken=start.draft.token), today=TODAY)
        self.assertEqual(market.draft.next, "idea")
        self.assertEqual(market.draft.parts["market"]["keywords"], proposal().keywords)
        self.generator.generate.side_effect = DomainError("LLM_UNAVAILABLE", "Timed out.")
        with self.assertRaises(DomainError):
            self.service.draft(DraftRequest(draftToken=market.draft.token), today=TODAY)
        self.generator.generate.side_effect = scripted
        retried = self.service.draft(DraftRequest(draftToken=market.draft.token), today=TODAY)
        self.assertEqual(retried.draft.next, "launch")
        context = self.generator.generate.call_args.args[0]
        self.assertEqual(list(context)[-2:], ["draft", "instructions"])
        self.assertIn("market", context["draft"])
        self.reader.inspect.assert_called_once()
        for token in (market.draft.token + "x", "forged"):
            with self.assertRaises(DomainError) as forged:
                self.service.draft(DraftRequest(draftToken=token), today=TODAY)
            self.assertEqual(forged.exception.code, "VALIDATION_ERROR")
        with self.assertRaises(DomainError) as direct:
            self.service.analyze(self.link, today=TODAY)
        self.assertEqual(direct.exception.code, "VALIDATION_ERROR")
        with self.assertRaises(ValidationError):
            DraftRequest(messages=self.link.messages, draftToken=market.draft.token)

    def test_link_saves_real_owned_project_and_brief_before_returning_cards(self) -> None:
        """The HTTP response and the saved GraphQL project share the same initial revision."""
        owner = User.objects.create_user(username="owner")
        client = csrf_client(owner)
        self.reader.inspect.return_value = track().model_copy(
            update={"artist_role": "uploader", "artist": "Fan channel"}
        )
        with (
            patch("backend.core.intake.views.intake_service", return_value=self.service),
            patch("backend.core.intake.views.timezone.localdate", return_value=TODAY),
        ):
            body: dict[str, object] = {"messages": [m.model_dump() for m in self.link.messages]}
            while True:
                response = client.post(
                    "/api/intake/draft/",
                    data=json.dumps(body),
                    content_type="application/json",
                    **csrf_headers(client),
                )
                self.assertEqual(response.status_code, 200)
                step = response.json()
                self.assertEqual(len(step), 1)
                if "result" in step:
                    self.assertIsNone(step["result"]["sourceToken"])
                    break
                self.assertIsNone(step["draft"]["source"]["album"])
                body = {"draftToken": step["draft"]["token"]}
                if step["draft"]["research"]:
                    body["researchAction"] = "skip"
        result = step["result"]
        project = Project.objects.get(pk=result["projectId"], owner=owner)
        self.assertEqual(project.artist, "")
        self.assertEqual(str(project.briefs.get().pk), result["revisionId"])
        query = {
            "query": (
                "query($id:ID!){project(id:$id){id brief{id actions{plan} estimate{postCapMinor}}}}"
            ),
            "variables": {"id": result["projectId"]},
        }
        loaded = client.post(
            "/api/graphql/",
            data=json.dumps(query),
            content_type="application/json",
            **csrf_headers(client),
        ).json()["data"]["project"]
        self.assertEqual(loaded["brief"]["actions"]["plan"], result["brief"]["actions"]["plan"])
        self.assertEqual(loaded["brief"]["estimate"]["postCapMinor"], 15000)
        self.assertEqual(loaded["id"], result["projectId"])
        self.assertEqual(loaded["brief"]["id"], result["revisionId"])

    def test_failure_does_not_leave_an_empty_project(self) -> None:
        """Roll back project creation when storing its initial brief fails."""
        owner = User.objects.create_user(username="owner")
        with (
            patch(
                "backend.core.intake.releases.save_brief",
                side_effect=DomainError("VALIDATION_ERROR", "Invalid brief."),
            ),
            self.assertRaises(DomainError),
        ):
            drafted(self.service, self.link, owner)
        self.assertFalse(Project.objects.exists())

    def test_card_chat_shares_the_release_and_only_changes_explicit_fields(self) -> None:
        """Keep questions read-only and preserve unrelated fields on a successful edit."""
        owner = User.objects.create_user(username="owner")
        initial = drafted(self.service, self.link, owner)
        self.generator.generate.side_effect = None
        project = Project.objects.get(pk=initial.project_id)
        conversation_id = UUID(initial.conversation_id)
        request = TurnRequest(
            content="Explain the costs.",
            revisionId=initial.revision_id,
            section="budget",
        )
        self.generator.generate.return_value = GenerationResult(
            BriefDiscussion(
                intent="answer",
                reply="The estimate covers two clips.",
                changes=BriefChanges(budgetEur=1),
            ),
            "model",
            1,
        )
        question = conversation_payload(
            self.chats.send(owner, conversation_id, request, today=TODAY)
        )["release"]
        context = self.generator.generate.call_args.args[0]
        self.assertEqual(context["section"], "budget")
        self.assertEqual(context["today"], TODAY.isoformat())
        self.assertEqual(context["brief"]["budgetEur"], 430)
        self.assertIsNone(context["tab"])
        self.assertEqual(context["budget"]["budgetEur"], 430)
        self.assertEqual(context["budget"]["reserveEur"], 43)
        self.assertIsNone(context["budget"]["splitPercent"])
        self.assertEqual(question["revisionId"], initial.revision_id)
        self.assertEqual(project.briefs.count(), 1)
        self.generator.generate.return_value = GenerationResult(
            BriefDiscussion(
                intent="edit",
                reply="Use your own footage.",
                changes=BriefChanges(
                    budgetEur=0,
                    reservePercent=0,
                    cards=[{"card": "budget", "text": "Film the clips in-house."}],
                ),
            ),
            "model",
            1,
        )
        request.content = "Use a zero budget and no reserve."
        updated = conversation_payload(
            self.chats.send(owner, conversation_id, request, today=TODAY)
        )["release"]
        self.assertEqual(updated["projectId"], initial.project_id)
        self.assertEqual(updated["brief"]["budgetMinor"], 0)
        self.assertEqual(updated["brief"]["actions"]["budget"], "Film the clips in-house.")
        self.assertEqual(updated["brief"]["actions"]["video"], initial.brief.actions.video)
        self.assertEqual(project.briefs.count(), 2)
        self.assertEqual(project.briefs.first().data["budgetMinor"], 0)
        self.assertEqual(project.briefs.last().data["budgetMinor"], 43000)
        self.reader.inspect.assert_called_once()
        self.generator.reset_mock()
        with self.assertRaises(DomainError) as failure:
            self.chats.send(owner, conversation_id, request, today=TODAY)
        self.assertEqual(failure.exception.code, "STALE_BRIEF")
        self.generator.generate.assert_not_called()

    def test_chat_saves_a_requested_allocation_and_keeps_expenses(self) -> None:
        """Save a chat split as the budget page allocation; a question saves nothing."""
        owner = User.objects.create_user(username="owner")
        initial = drafted(self.service, self.link, owner)
        project = Project.objects.get(pk=initial.project_id)
        conversation_id = UUID(initial.conversation_id)
        brief = project.briefs.first()
        expense = {"title": "Cover art", "category": "production", "day": 1}
        BudgetRevision.objects.create(
            brief=brief,
            plan={
                "creators": 50,
                "ads": 20,
                "production": 20,
                "promo": 10,
                "expenses": [{**expense, "amountMinor": 2000, "status": "Planned"}],
                "adCpmMinor": None,
                "soundBps": None,
                "streamBps": None,
            },
            packages=[],
        )
        self.generator.reset_mock()
        self.generator.generate.side_effect = None
        split = {"creators": 70, "ads": 0, "production": 30, "promo": 0}
        self.generator.generate.return_value = GenerationResult(
            BriefDiscussion(
                intent="answer", reply="Organic first would suit it.", changes=None, split=split
            ),
            "model",
            1,
        )
        request = TurnRequest(
            content="Which allocation is best?", revisionId=initial.revision_id, section="budget"
        )
        self.chats.send(owner, conversation_id, request, today=TODAY)
        self.assertEqual(BudgetRevision.objects.filter(brief__project=project).count(), 1)
        context = self.generator.generate.call_args.args[0]
        self.assertEqual(context["budget"]["splitPercent"]["creators"], 50)
        self.assertEqual(context["budget"]["afterReserveEur"], 387)
        self.generator.generate.return_value = GenerationResult(
            BriefDiscussion(
                intent="edit", reply="Creators 70%, production 30%.", changes=None, split=split
            ),
            "model",
            1,
        )
        request.content = "Make the best allocation in your opinion."
        self.chats.send(owner, conversation_id, request, today=TODAY)
        saved = allocation(latest_budget(project))
        self.assertEqual((saved.creators, saved.ads, saved.production, saved.promo), (70, 0, 30, 0))
        self.assertEqual(saved.expenses[0].amount_minor, 2000)
        self.assertEqual(project.briefs.count(), 1)
        self.generator.generate.return_value = GenerationResult(
            BriefDiscussion(
                intent="edit",
                reply="All on ads.",
                changes=None,
                split={"creators": 0, "ads": 100, "production": 0, "promo": 0},
            ),
            "model",
            1,
        )
        request.content = "Put everything into ads."
        messages = ConversationMessage.objects.filter(conversation_id=conversation_id).count()
        with self.assertRaises(DomainError) as failure:
            self.chats.send(owner, conversation_id, request, today=TODAY)
        self.assertEqual(failure.exception.code, "VALIDATION_ERROR")
        self.assertEqual(
            ConversationMessage.objects.filter(conversation_id=conversation_id).count(), messages
        )
        self.assertEqual(allocation(latest_budget(project)).creators, 70)

    def test_tiktok_link_in_release_chat_is_read_once_after_consent(self) -> None:
        """Read a linked TikTok video as an example, never as the release, and pay once."""
        owner = User.objects.create_user(username="owner")
        initial = drafted(self.service, self.link, owner)
        conversation_id = UUID(initial.conversation_id)
        self.generator.reset_mock()
        self.generator.generate.side_effect = None
        self.reader.reset_mock()
        self.reader.inspect.side_effect = lambda target: SourceObservation(
            kind="video",
            provider="ScrapeCreators",
            url=target.url,
            retrieved_at="2026-12-12T12:00:00+00:00",
            title="Nightcall",
            artist="Kavinsky",
            description="neon dashboard pov #nightdrive",
            handle=target.handle,
        )
        request = TurnRequest(
            content="Make it like https://www.tiktok.com/@nightdriver/video/7234567890123456789",
            revisionId=initial.revision_id,
        )
        with self.assertRaises(DomainError) as failure:
            self.chats.send(owner, conversation_id, request, today=TODAY)
        self.assertEqual(failure.exception.code, "SPEND_CONFIRMATION_REQUIRED")
        self.reader.inspect.assert_not_called()
        self.generator.generate.assert_not_called()
        self.generator.generate.return_value = GenerationResult(
            BriefDiscussion(
                intent="edit",
                reply="I based the video card on its neon dashboard caption.",
                changes=BriefChanges(
                    cards=[{"card": "video", "text": "Open on a neon dashboard at night."}]
                ),
            ),
            "model",
            1,
        )
        request.allow_paid_sources = True
        release = conversation_payload(
            self.chats.send(owner, conversation_id, request, today=TODAY)
        )["release"]
        reference = self.generator.generate.call_args.args[0]["reference"]
        self.assertEqual(reference["description"], "neon dashboard pov #nightdrive")
        self.assertEqual(release["source"]["url"], initial.source.url)
        self.assertEqual(release["brief"]["actions"]["video"], "Open on a neon dashboard at night.")
        self.generator.generate.return_value = GenerationResult(
            BriefDiscussion(intent="answer", reply="It uses a neon dashboard shot.", changes=None),
            "model",
            1,
        )
        request.revision_id = release["revisionId"]
        self.chats.send(owner, conversation_id, request, today=TODAY)
        self.reader.inspect.assert_called_once()
        self.assertEqual(
            self.generator.generate.call_args.args[0]["reference"]["title"], "Nightcall"
        )

    def test_forged_cross_account_and_cross_track_context_fails_before_io(self) -> None:
        """Bind the continuation to the original source and enforce current ownership."""
        owner = User.objects.create_user(username="owner")
        other = User.objects.create_user(username="other")
        initial = drafted(self.service, self.link)
        self.generator.reset_mock()
        self.reader.reset_mock()
        with self.assertRaises(DomainError):
            self.service.analyze(
                IntakeRequest(
                    messages=[{"role": "user", "content": "Continue."}],
                    sourceToken=initial.source_token + "bad",
                ),
                today=TODAY,
            )
        self.generator.generate.assert_not_called()
        self.generator.generate.side_effect = None
        self.generator.generate.return_value = GenerationResult(
            BriefDiscussion(
                intent="answer", reply="Noted, I will keep that reference in mind.", changes=None
            ),
            "model",
            1,
        )
        reference = "Make it like https://open.spotify.com/track/other"
        answer = self.service.analyze(
            IntakeRequest(
                messages=[{"role": "user", "content": reference}],
                sourceToken=initial.source_token,
            ),
            today=TODAY,
        )
        self.assertEqual(answer.source.url, initial.source.url)
        self.assertEqual(answer.brief, initial.brief)
        self.generator.reset_mock()
        history = ConversationHistory(
            messages=[*self.link.messages, {"role": "assistant", "content": initial.reply}],
            sourceToken=initial.source_token,
        )
        chat = self.chats.start(owner, history)
        saved = conversation_payload(chat)["release"]
        self.assertEqual(saved["projectId"], str(Project.objects.get(owner=owner).pk))
        self.assertEqual(saved["brief"], initial.brief.model_dump(mode="json", by_alias=True))
        self.assertIsNone(saved["sourceToken"])
        for actor in (other, AnonymousUser()):
            with self.assertRaises(DomainError):
                self.chats.send(
                    actor,
                    chat.pk,
                    TurnRequest(content="Continue.", revisionId=saved["revisionId"]),
                    today=TODAY,
                )
        self.reader.inspect.assert_not_called()
        self.generator.generate.assert_not_called()

    def test_tiktok_sound_and_video_urls_use_bounded_explicit_routes(self) -> None:
        """Resolve full platform links and reject unsafe, short, or malformed source URLs."""
        video = source_target("https://www.tiktok.com/@artist/video/1234567890123456789?x=1")
        sound = source_target("https://www.tiktok.com/music/Test-Sound-1234567890123456789")
        self.assertEqual(
            (video.resource, video.handle, video.resource_id),
            ("video", "artist", "1234567890123456789"),
        )
        self.assertEqual((sound.resource, sound.resource_id), ("sound", "1234567890123456789"))
        self.assertEqual(
            ProviderRequest.track_video(video.handle, video.resource_id).endpoint, Endpoints.VIDEO
        )
        self.assertEqual(
            ProviderRequest.song(sound.resource_id).params, {"clipId": "1234567890123456789"}
        )
        self.assertEqual(ProviderRequest.song(sound.resource_id).endpoint.estimated_credits, 1)

    def test_video_inspection_uses_sound_metadata_instead_of_caption_or_uploader(self) -> None:
        """Keep exact sound IDs and expose the sound's artist and clip duration."""
        caller = Mock()
        caller.call.return_value.payload = {
            "aweme_detail": {
                "desc": "A clip by another uploader",
                "author": {"nickname": "Uploader"},
                "music": {
                    "id_str": "1234567890123456789",
                    "id": 1234567890123456000,
                    "title": "Actual Song",
                    "author": "Sound owner",
                    "duration": 15,
                    "is_author_artist": False,
                },
            }
        }
        reader = PublicSourceReader(lambda: caller, ResponseParser())
        source = reader.inspect(
            source_target("https://www.tiktok.com/@artist/video/1234567890123456789")
        )
        self.assertEqual(
            (source.title, source.artist, source.artist_role),
            ("Actual Song", "Sound owner", "unknown"),
        )
        self.assertEqual((source.track_id, source.duration_ms), ("1234567890123456789", 15000))
        self.assertNotIn("download_media", caller.call.call_args.args[0].params)
        caller.call.return_value.payload = {
            "aweme_detail": {"desc": "Looks like a song", "music": {}}
        }
        silent = reader.inspect(
            source_target("https://www.tiktok.com/@artist/video/1234567890123456789")
        )
        self.assertIsNone(silent.title)
        self.assertEqual((silent.kind, silent.description), ("video", "Looks like a song"))
        caller.call.return_value.payload = {"aweme_detail": {"music": {}}}
        with self.assertRaises(DomainError):
            reader.inspect(
                source_target("https://www.tiktok.com/@artist/video/1234567890123456789")
            )

    def test_youtube_channel_is_never_labelled_as_a_confirmed_performer(self) -> None:
        """Expose the oEmbed author as an uploader hint for explicit user review."""
        reader = PublicSourceReader(Mock(), ResponseParser())
        payload = {"title": "A music video", "author_name": "Fan channel"}
        with patch.object(
            reader.opener, "open", return_value=io.BytesIO(json.dumps(payload).encode())
        ):
            source = reader.inspect(source_target("https://youtu.be/dQw4w9WgXcQ"))
        self.assertEqual(source.artist_role, "uploader")


class PaidTrackConsentTests(TestCase):
    def test_paid_inspection_requires_an_account_and_explicit_consent_before_io(self) -> None:
        """Anonymous or unconfirmed requests must not charge credits or run the model."""
        generator, reader = Mock(), Mock()
        service = IntakeService(generator, reader)
        request = IntakeRequest(
            messages=[
                {"role": "user", "content": "https://www.tiktok.com/music/Test-1234567890123456789"}
            ]
        )
        with self.assertRaises(DomainError) as anonymous:
            service.analyze(request, AnonymousUser(), today=TODAY)
        self.assertEqual(anonymous.exception.code, "AUTH_REQUIRED")
        actor = User.objects.create_user(username="track-reviewer")
        with self.assertRaises(DomainError) as unconfirmed:
            service.analyze(request, actor, today=TODAY)
        self.assertEqual(unconfirmed.exception.code, "SPEND_CONFIRMATION_REQUIRED")
        reader.inspect.assert_not_called()
        generator.generate.assert_not_called()
