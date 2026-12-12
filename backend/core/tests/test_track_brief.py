"""Track draft grounding, metadata receipts, paid consent, and identity boundaries."""

import io
import json
from datetime import UTC, date, datetime
from unittest.mock import Mock, patch
from uuid import UUID

from django.contrib.auth.models import AnonymousUser, User
from django.test import SimpleTestCase, TestCase
from pydantic import ValidationError

from backend.core.briefs.proposals import BriefChanges, ReleaseBrief
from backend.core.errors import DomainError
from backend.core.intake.contracts import (
    BriefDiscussion,
    ConversationHistory,
    IntakeRequest,
    SourceObservation,
    TurnRequest,
)
from backend.core.intake.conversations import ConversationService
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


class ProposalSchemaTests(SimpleTestCase):
    def test_total_edit_preserves_reserve_and_replaces_outdated_total(self) -> None:
        """A budget-only message cannot change the reserve or leave an old quote in the card."""
        brief = proposal()
        brief.actions.budget = "Allocate 43000 cents for two clips."
        updated = BriefChanges(budgetMinor=60000, reserveBps=1).apply(
            brief, "budget", "Set the budget to 600 EUR, leave everything else unchanged."
        )
        self.assertEqual(updated.reserve_bps, 1000)
        self.assertEqual(updated.budget_minor, 60000)
        self.assertEqual(updated.actions.budget, "Allocate 60000 cents for two clips.")
        self.assertEqual(brief.actions.budget, "Allocate 43000 cents for two clips.")
        changed = BriefChanges(reserveBps=500).apply(updated, "budget", "Use a 5% reserve.")
        self.assertEqual(changed.reserve_bps, 500)

    def test_country_generation_uses_bounded_syntax_and_validates_actual_markets(self) -> None:
        """Keep constrained decoding small and normalize the common UK label to ISO GB."""
        items = ReleaseBrief.model_json_schema()["$defs"]["Country"]
        self.assertNotIn("enum", items)
        self.assertEqual(items["pattern"], "^[A-Z]{2}$")
        data = proposal().model_dump(mode="json", by_alias=True)
        data["targetCountries"] = ["UK", "US"]
        self.assertEqual(ReleaseBrief.model_validate(data).target_countries, ["GB", "US"])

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
        self.generator.generate.return_value = GenerationResult(proposal(), "isolated-model", 1)
        self.service = IntakeService(self.generator, self.reader)
        self.chats = ConversationService(self.service)
        self.link = IntakeRequest(messages=[{"role": "user", "content": track().url}])

    def test_guest_gets_a_complete_proposal_without_working_through_a_form(self) -> None:
        """Return a budget and all card actions from one link while preserving source facts."""
        answer = self.service.analyze(self.link, today=TODAY)
        self.assertEqual(answer.brief.genre, "Indie pop")
        self.assertEqual(answer.brief.budget_minor, 43000)
        self.assertEqual(answer.brief.actions.video, proposal().actions.video)
        self.assertIsNone(answer.project_id)
        self.assertFalse(Project.objects.exists())
        self.assertEqual(observed_release(answer.source_token).brief, answer.brief)
        self.assertEqual(self.generator.generate.call_args.args[1], ReleaseBrief)
        self.generator.generate.assert_called_once()
        self.reader.inspect.assert_called_once()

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
            response = client.post(
                "/api/intake/",
                data=self.link.model_dump_json(),
                content_type="application/json",
                **csrf_headers(client),
            )
        self.assertEqual(response.status_code, 200)
        result = response.json()
        project = Project.objects.get(pk=result["projectId"], owner=owner)
        self.assertEqual(project.artist, "")
        self.assertEqual(str(project.briefs.get().pk), result["revisionId"])
        query = {
            "query": "query($id:ID!){project(id:$id){id brief{id actions{plan}}}}",
            "variables": {"id": result["projectId"]},
        }
        loaded = client.post(
            "/api/graphql/",
            data=json.dumps(query),
            content_type="application/json",
            **csrf_headers(client),
        ).json()["data"]["project"]
        self.assertEqual(loaded["brief"]["actions"]["plan"], result["brief"]["actions"]["plan"])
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
            self.service.analyze(self.link, owner, today=TODAY)
        self.assertFalse(Project.objects.exists())

    def test_card_chat_shares_the_release_and_only_changes_explicit_fields(self) -> None:
        """Keep questions read-only and preserve unrelated fields on a successful edit."""
        owner = User.objects.create_user(username="owner")
        initial = self.service.analyze(self.link, owner, today=TODAY)
        project = Project.objects.get(pk=initial.project_id)
        conversation_id = UUID(initial.conversation_id)
        request = TurnRequest(
            content="Explain the costs.",
            revisionId=initial.revision_id,
            section="budget",
        )
        self.generator.generate.return_value = GenerationResult(
            BriefDiscussion(reply="The estimate covers two clips.", changes=None), "model", 1
        )
        question = conversation_payload(self.chats.send(owner, conversation_id, request))["release"]
        self.assertEqual(self.generator.generate.call_args.args[0]["section"], "budget")
        self.assertEqual(question["revisionId"], initial.revision_id)
        self.assertEqual(project.briefs.count(), 1)
        self.generator.generate.return_value = GenerationResult(
            BriefDiscussion(
                reply="Use your own footage.",
                changes=BriefChanges(
                    budgetMinor=0, reserveBps=0, action="Film the clips in-house."
                ),
            ),
            "model",
            1,
        )
        request.content = "Use a zero budget and no reserve."
        updated = conversation_payload(self.chats.send(owner, conversation_id, request))["release"]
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
            self.chats.send(owner, conversation_id, request)
        self.assertEqual(failure.exception.code, "STALE_BRIEF")
        self.generator.generate.assert_not_called()

    def test_forged_cross_account_and_cross_track_context_fails_before_io(self) -> None:
        """Bind the continuation to the original source and enforce current ownership."""
        owner = User.objects.create_user(username="owner")
        other = User.objects.create_user(username="other")
        initial = self.service.analyze(self.link, today=TODAY)
        self.generator.reset_mock()
        self.reader.reset_mock()
        for token, message in (
            (initial.source_token + "bad", "Continue."),
            (initial.source_token, "https://open.spotify.com/track/other"),
        ):
            with self.assertRaises(DomainError):
                self.service.analyze(
                    IntakeRequest(
                        messages=[{"role": "user", "content": message}], sourceToken=token
                    ),
                    today=TODAY,
                )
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
                    actor, chat.pk, TurnRequest(content="Continue.", revisionId=saved["revisionId"])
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
