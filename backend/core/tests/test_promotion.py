"""Regression coverage for metadata routing, ownership and campaign continuity."""

from unittest.mock import Mock, patch

from django.contrib.auth.models import User
from django.test import TestCase
from pydantic import ValidationError

from backend.core.briefs.promotion import Promotion
from backend.core.briefs.services import save_brief
from backend.core.campaigns.context import retrieve_context
from backend.core.errors import DomainError
from backend.core.intake.contracts import (
    BriefDiscussion,
    IntakeMessage,
    IntakeRequest,
    SourceObservation,
)
from backend.core.intake.drafts import DraftRequest
from backend.core.intake.formats import detect_promotion
from backend.core.intake.receipts import observed_release
from backend.core.intake.services import IntakeService
from backend.core.intake.sources import source_target
from backend.core.integrations.metadata import PublicSourceReader
from backend.core.integrations.ollama import GenerationResult
from backend.core.integrations.scrapecreators.parsing import ResponseParser
from backend.core.marketing.strategy import prompt
from backend.core.projects.models import Project
from backend.core.tests.helpers import csrf_client, csrf_headers
from backend.core.tests.test_track_brief import TODAY, drafted, scripted_parts

VIDEO = "https://www.youtube.com/watch?v=Nj6aM9ljdQU"
POST = "https://www.tiktok.com/@walks/video/1234567890123456789"
PROFILE = "https://www.tiktok.com/@walks"


def link(url: str) -> list[IntakeMessage]:
    """Build the same initial message as the promotion input."""
    return [IntakeMessage(role="user", content=url)]


class PromotionTests(TestCase):
    """Use real normalization and signing with isolated provider and generation boundaries."""

    def setUp(self) -> None:
        """Create an isolated owner and bind one source reader for all continuations."""
        self.user = User.objects.create_user(username="promoter")
        self.caller = Mock()
        self.generator = Mock()
        self.generator.generate.side_effect = scripted_parts()
        self.reader = PublicSourceReader(lambda: self.caller, ResponseParser())
        self.service = IntakeService(self.generator, self.reader)

    def test_video_routes_from_title_and_channel(self) -> None:
        """Avoid classifying all YouTube videos as tracks or guessing from ambiguous titles."""
        for title, channel, expected in [
            ("No News (Official Audio)", "North", Promotion.TRACK),
            ("Summer", "North - Topic", Promotion.TRACK),
            ("A day in my life", "Sam", Promotion.BLOG),
            ("Travel vlog at the seaside", "Sam", Promotion.BLOG),
            ("New transport rules", "Local News", Promotion.NEWS),
            ("Breaking news from the council", "City", Promotion.NEWS),
            ("How to edit a music video", "Sam", Promotion.EDUCATION),
            ("Gamepad unboxing", "Sam", Promotion.OTHER),
            ("Just arrived", "Sam", None),
        ]:
            with (
                self.subTest(title=title),
                patch.object(
                    self.reader, "_fetch", return_value={"title": title, "author_name": channel}
                ),
            ):
                source = self.reader.inspect(source_target(VIDEO))
                self.assertEqual(source.kind, "video")
                self.assertEqual(detect_promotion(source), expected)

    def test_profile_brief_uses_bio_and_followers_and_survives_edits(self) -> None:
        """Generate four blog steps, persist the promotion and reuse it in downstream tools."""
        profile = SourceObservation(
            kind="tiktok_profile",
            url=PROFILE,
            provider="ScrapeCreators",
            retrieved_at=TODAY.isoformat(),
            handle="walks",
            bio="City walks on weekends",
            follower_count="5081",
        )
        with patch.object(self.reader, "inspect", return_value=profile) as inspect:
            response = self.service.draft(
                DraftRequest(messages=link(PROFILE), allowPaidSources=True), self.user, today=TODAY
            )
            while response.draft:
                self.assertEqual(response.draft.promotion, Promotion.BLOG)
                self.assertIsNone(response.draft.research)
                response = self.service.draft(
                    DraftRequest(draftToken=response.draft.token), self.user, today=TODAY
                )
            inspect.assert_called_once()
        self.assertEqual(self.generator.generate.call_count, 4)
        for call in self.generator.generate.call_args_list:
            context = call.args[0]
            self.assertIn("recurring series", context["instructions"])
            self.assertEqual(context["source"]["bio"], profile.bio)
            self.assertEqual(context["source"]["followerCount"], "5081")
            self.assertNotIn("artistSources", context["source"])
        project = Project.objects.get(pk=response.result.project_id)
        self.assertEqual((project.artist, project.title), ("", "@walks"))
        data = dict(project.briefs.get().data)
        self.assertEqual(data.pop("promotion"), "blog")
        data.pop("actions")
        updated = save_brief(self.user, project.id, data)
        self.assertEqual(updated.data["promotion"], "blog")
        campaign = retrieve_context(project).copy_context()
        self.assertIn("recurring series", campaign["rules"])
        self.assertNotIn("track", campaign)
        strategy = prompt(project, updated.data, None, [])
        self.assertIn("recurring series", strategy["instructions"])
        self.assertNotIn("repeat listening", strategy["instructions"])

    def test_news_clip_drops_incidental_audio_and_keeps_source_attribution(self) -> None:
        """Ignore even a credited backing track and skip artist jobs for the news format."""
        caption = "Local news from the school board"
        self.caller.call.return_value.payload = {
            "aweme_detail": {
                "desc": caption,
                "music": {
                    "title": "Summer",
                    "author": "The Trio",
                    "is_author_artist": True,
                    "id_str": "1234567890123456789",
                },
            }
        }
        draft = self.service.draft(
            DraftRequest(messages=link(POST), allowPaidSources=True), self.user, today=TODAY
        ).draft
        self.assertEqual(draft.promotion, Promotion.NEWS)
        self.assertIsNone(draft.research)
        self.assertEqual(draft.source.title, caption)
        self.assertIsNone(draft.source.track_id)
        self.assertIsNone(draft.source.artist)
        self.service.draft(DraftRequest(draftToken=draft.token), self.user, today=TODAY)
        context = self.generator.generate.call_args.args[0]
        self.assertIn("verification before publication", context["instructions"])
        self.assertEqual(context["source"]["handle"], "walks")
        self.assertNotIn("The Trio", str(context))

    def test_ambiguous_clip_choice_reuses_paid_lookup_and_locks_subject(self) -> None:
        """Only the owner can select a format before generation, without buying a second read."""
        self.caller.call.return_value.payload = {"aweme_detail": {"desc": "At the bridge"}}
        draft = self.service.draft(
            DraftRequest(messages=link(POST), allowPaidSources=True), self.user, today=TODAY
        ).draft
        self.assertIsNone(draft.promotion)
        choice = DraftRequest(draftToken=draft.token, promotion="other")
        other = User.objects.create_user(username="someone-else")
        with self.assertRaises(DomainError):
            self.service.draft(choice, other, today=TODAY)
        for invalid in [None, "track"]:
            with self.assertRaises(DomainError):
                self.service.draft(
                    DraftRequest(draftToken=draft.token, promotion=invalid), self.user, today=TODAY
                )
        resolved = self.service.draft(choice, self.user, today=TODAY).draft
        self.assertEqual(resolved.promotion, Promotion.OTHER)
        with self.assertRaises(DomainError):
            self.service.draft(
                DraftRequest(draftToken=resolved.token, promotion="blog"), self.user, today=TODAY
            )
        with self.assertRaises(ValidationError):
            DraftRequest(messages=link(POST), promotion="other")
        self.caller.call.assert_called_once()
        self.generator.generate.assert_not_called()

    def test_guest_can_confirm_a_tiktok_lookup_and_save_the_entire_brief(self) -> None:
        """Exercise the guest cookie through all draft steps with isolated external calls."""
        browser = csrf_client()
        workspace = browser.post(
            "/api/session/guest/",
            data=b"",
            content_type="application/octet-stream",
            **csrf_headers(browser),
        ).json()
        path = "/api/intake/draft/"
        options = {"content_type": "application/json", **csrf_headers(browser)}
        messages = [{"role": "user", "content": POST}]
        self.caller.call.return_value.payload = {"aweme_detail": {"desc": "Local news from town"}}
        with patch("backend.core.intake.views.intake_service", return_value=self.service):
            denied = browser.post(path, {"messages": messages}, **options)
            self.assertEqual(denied.json()["code"], "SPEND_CONFIRMATION_REQUIRED")
            self.caller.call.assert_not_called()
            step = browser.post(path, {"messages": messages, "allowPaidSources": True}, **options)
            for _ in range(4):
                self.assertEqual(step.status_code, 200, step.content)
                step = browser.post(path, {"draftToken": step.json()["draft"]["token"]}, **options)
        self.caller.call.assert_called_once()
        result = step.json()["result"]
        project = Project.objects.get(pk=result["projectId"], owner_id=workspace["guestId"])
        self.assertEqual(str(project.conversation.pk), result["conversationId"])
        self.assertEqual(str(project.briefs.get().pk), result["revisionId"])

    def test_stateless_lesson_survives_discussion(self) -> None:
        """A signed proposal can continue the same lesson without reading its source again."""
        with patch.object(
            self.reader, "_fetch", return_value={"title": "A pottery tutorial"}
        ) as fetch:
            result = drafted(self.service, IntakeRequest(messages=link(VIDEO)))
            self.generator.generate.side_effect = None
            self.generator.generate.return_value = GenerationResult(
                BriefDiscussion(
                    intent="edit", reply="Show a second example.", changes={"budgetEur": 0}
                ),
                "isolated-model",
                1,
            )
            reply = self.service.analyze(
                IntakeRequest(messages=link("Make this free."), sourceToken=result.source_token),
                today=TODAY,
            )
            fetch.assert_called_once()
        context = self.generator.generate.call_args.args[0]
        self.assertIn("Teach one practical skill", context["instructions"])
        self.assertEqual(observed_release(reply.source_token).brief.promotion, Promotion.EDUCATION)
        self.assertEqual(reply.brief.budget_minor, 0)
