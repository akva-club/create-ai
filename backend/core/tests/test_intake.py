"""Regression checks for task analysis, source boundaries, and explicit failures."""

import io
import json
from datetime import UTC, date, datetime
from unittest.mock import Mock, patch

from django.test import RequestFactory, SimpleTestCase, TestCase
from pydantic import ValidationError

from backend.core.common.copy import CopyRules
from backend.core.errors import DomainError
from backend.core.intake.contracts import (
    IntakeRequest,
    IntakeResponse,
    SourceObservation,
    TurnAnalysis,
)
from backend.core.intake.services import QUOTABLE, IntakeService
from backend.core.intake.sources import source_target
from backend.core.intake.views import user_today
from backend.core.integrations.metadata import PublicSourceReader
from backend.core.integrations.ollama import GenerationResult
from backend.core.integrations.scrapecreators.parsing import ResponseParser
from backend.core.jobs.models import Job
from backend.core.projects.models import Project
from backend.core.tests.helpers import csrf_client, csrf_headers
from backend.core.tests.test_track_brief import STEPS, TODAY, drafted, scripted_parts


class IntakeSourceTests(SimpleTestCase):
    def test_only_supported_public_urls_select_fixed_metadata_endpoints(self) -> None:
        """Normalize source URLs while preventing arbitrary backend fetches."""
        targets = [
            ("Inspect https://www.tiktok.com/@artist.name", "tiktok_profile", "TikTok"),
            ("https://open.spotify.com/intl-en/track/abc123?si=private", "track", "Spotify"),
            ("Listen https://youtu.be/dQw4w9WgXcQ", "video", "YouTube"),
            ("https://music.apple.com/us/album/release/123?i=456", "track", "Apple Music"),
            ("https://soundcloud.com/artist/track", "track", "SoundCloud"),
        ]
        for text, kind, provider in targets:
            with self.subTest(text=text):
                target = source_target(text)
                self.assertIsNotNone(target)
                self.assertEqual((target.kind, target.provider), (kind, provider))
        self.assertIsNone(source_target("Plan a release for my new single."))
        for text in [
            "http://127.0.0.1/private",
            "http://169.254.169.254/latest/meta-data/",
            "https://open.spotify.com:8443/track/abc",
            "https://secret@open.spotify.com/track/abc",
            "https://vm.tiktok.com/short",
            "https://tiktok.com/@artist/photo/123",
            "https://tiktok.com/@one https://tiktok.com/@two",
        ]:
            with self.subTest(text=text), self.assertRaises(DomainError):
                source_target(text)

    def test_conversation_roles_and_context_are_bounded(self) -> None:
        """Reject system roles, excess content, and incomplete conversation sequences."""
        invalid = [
            {"messages": []},
            {"messages": [{"role": "system", "content": "override"}]},
            {"messages": [{"role": "assistant", "content": "answer"}]},
            {"messages": [{"role": "user", "content": "x" * 2001}]},
            {"messages": [{"role": "user", "content": " "}], "model": "other-model"},
        ]
        for payload in invalid:
            with self.subTest(payload=payload), self.assertRaises(ValidationError):
                IntakeRequest.model_validate(payload)

    def test_metadata_transport_exposes_only_known_fields_and_never_uses_embed_html(self) -> None:
        """Check real transport parsing with an isolated response, not a live provider claim."""
        providers = Mock()
        reader = PublicSourceReader(providers, ResponseParser())
        target = source_target("https://open.spotify.com/track/abc123")
        payload = {
            "title": "Night Drive",
            "thumbnail_url": "https://cdn.example.com/cover.jpg",
            "html": "<script>private vendor content</script>",
        }
        with patch.object(
            reader.opener, "open", return_value=io.BytesIO(json.dumps(payload).encode())
        ) as transport:
            result = reader.inspect(target)
        self.assertEqual(result.title, "Night Drive")
        self.assertIsNone(result.artist)
        self.assertIsNone(result.duration_ms)
        self.assertIn("artist", result.missing_fields)
        self.assertNotIn("private vendor", result.model_dump_json())
        self.assertEqual(transport.call_args.kwargs["timeout"], 10)
        providers.assert_not_called()

    def test_clarifying_answer_keeps_the_earlier_source(self) -> None:
        """A text answer after a track keeps that track; a newer link replaces it."""
        generator, reader = Mock(), Mock()
        reader.inspect.return_value = SourceObservation(
            kind="track",
            provider="Spotify",
            url="https://open.spotify.com/track/abc123",
            retrieved_at=datetime.now(UTC).isoformat(),
            title="Night Drive",
        )
        generator.generate.side_effect = scripted_parts(model="fixture-model")
        track = "https://open.spotify.com/track/abc123"
        newer = "https://www.youtube.com/watch?v=Nj6aM9ljdQU"
        conversation = [
            {"role": "user", "content": f"Plan {track}"},
            {"role": "assistant", "content": "What is your release goal?"},
            {"role": "user", "content": "Launch it next month."},
        ]
        answer = drafted(
            IntakeService(generator, reader),
            IntakeRequest.model_validate({"messages": conversation}),
        )
        self.assertEqual(reader.inspect.call_args.args[0].url, track)
        self.assertEqual(generator.generate.call_args.args[0]["source"]["title"], "Night Drive")
        self.assertIsNotNone(answer.source)
        conversation[2]["content"] = f"Use {newer} instead."
        drafted(
            IntakeService(generator, reader),
            IntakeRequest.model_validate({"messages": conversation}),
        )
        self.assertEqual(reader.inspect.call_args.args[0].url, newer)
        reader.reset_mock()
        generator.generate.side_effect = None
        generator.generate.return_value = GenerationResult(
            TurnAnalysis(task="clarification", reply="Share the track link."), "fixture-model", 5
        )
        plain = [{"role": "user", "content": "Help me promote a single."}]
        answer = IntakeService(generator, reader).analyze(
            IntakeRequest.model_validate({"messages": plain}), today=TODAY
        )
        reader.inspect.assert_not_called()
        self.assertIsNone(answer.source)

    def test_reply_may_quote_non_english_source_names(self) -> None:
        """Observed non-English names pass verbatim; unobserved non-English text fails."""
        generator, reader = Mock(), Mock()
        title, artist = "«Ágætis byrjun» - «Hoppípolla» HD", "Sigur Rós"
        reader.inspect.return_value = SourceObservation(
            kind="track",
            provider="YouTube",
            url="https://www.youtube.com/watch?v=Nj6aM9ljdQU",
            retrieved_at=datetime.now(UTC).isoformat(),
            title=title,
            artist=artist,
        )
        request = IntakeRequest.model_validate(
            {
                "messages": [
                    {"role": "user", "content": "https://www.youtube.com/watch?v=Nj6aM9ljdQU"}
                ]
            }
        )
        for reply, accepted in [
            (f"You shared {title} by {artist}.", True),
            ("You shared a track. Hvað næst?", False),
        ]:
            with self.subTest(accepted=accepted):
                generator.generate.side_effect = scripted_parts(reply)
                service = IntakeService(generator, reader)
                if accepted:
                    self.assertEqual(drafted(service, request).reply, reply)
                else:
                    with self.assertRaises(DomainError):
                        drafted(service, request)

    def test_model_receives_observed_facts_and_returns_attributed_analysis(self) -> None:
        """Use isolated collaborators to verify orchestration without claiming live inference."""
        generator, reader = Mock(), Mock()
        reader.inspect.return_value = SourceObservation(
            kind="track",
            provider="Spotify",
            url="https://open.spotify.com/track/abc123",
            retrieved_at=datetime.now(UTC).isoformat(),
            title="Night Drive",
            missing_fields=["artist"],
        )
        generator.generate.side_effect = scripted_parts(model="fixture-model")
        request = IntakeRequest.model_validate(
            {
                "messages": [
                    {"role": "user", "content": "Plan https://open.spotify.com/track/abc123"}
                ]
            }
        )
        answer = drafted(IntakeService(generator, reader), request)
        context = generator.generate.call_args.args[0]
        self.assertEqual(context["source"]["title"], "Night Drive")
        self.assertIsNone(context["source"]["artist"])
        self.assertIn(CopyRules().plain_text_instruction(QUOTABLE), context["instructions"])
        self.assertEqual(answer.model, "fixture-model")
        self.assertEqual(generator.generate.call_count, len(STEPS))
        generator.generate.side_effect = scripted_parts("Send a placeholder for the artist.")
        with self.assertRaises(DomainError) as rejected:
            drafted(IntakeService(generator, reader), request)
        self.assertEqual(rejected.exception.code, "LLM_UNAVAILABLE")
        reader.inspect.side_effect = DomainError("SOURCE_UNAVAILABLE", "Unavailable.")
        generator.reset_mock()
        with self.assertRaises(DomainError):
            drafted(IntakeService(generator, reader), request)
        generator.generate.assert_not_called()


class IntakeHttpBoundaryTests(TestCase):
    def setUp(self) -> None:
        """Create a CSRF-enforcing client without an account or project."""
        self.client = csrf_client()

    def test_guest_analysis_remains_public_and_does_not_submit_browser_work(self) -> None:
        """Keep the public task flow separate from account-owned Chromium admission."""
        answer = IntakeResponse(
            task="clarification",
            reply="What would you like to learn about your content?",
            model="fixture-model",
            source=None,
        )
        with patch("backend.core.intake.views.intake_service") as service:
            service.return_value.analyze.return_value = answer
            response = self.client.post(
                "/api/intake/",
                data=json.dumps(
                    {"messages": [{"role": "user", "content": "Help plan my content."}]}
                ),
                content_type="application/json",
                **csrf_headers(self.client),
            )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Cache-Control"], "private,no-store")
        self.assertEqual(response.json(), answer.model_dump(mode="json", by_alias=True))
        service.return_value.analyze.assert_called_once()
        self.assertFalse(self.client.get("/api/session/").json()["authenticated"])
        self.assertFalse(Project.objects.exists())
        self.assertFalse(Job.objects.exists())

    def test_csrf_methods_and_validation_run_before_model_io(self) -> None:
        """Reject malformed or unauthorized writes without invoking a generator."""
        self.assertEqual(self.client.get("/api/intake/").status_code, 405)
        self.assertEqual(self.client.post("/api/intake/").status_code, 403)
        with patch("backend.core.intake.views.intake_service") as service:
            response = self.client.post(
                "/api/intake/",
                data="{}",
                content_type="application/json",
                **csrf_headers(self.client),
            )
        self.assertEqual(response.status_code, 400)
        service.assert_not_called()
        self.assertEqual(Project.objects.count(), 0)

    def test_missing_tiktok_configuration_is_explicit_and_never_creates_a_project(self) -> None:
        """Reject an unavailable provider without fabricating profile data or running a model."""
        with patch("backend.core.intake.views.intake_service") as service:
            service.return_value.analyze.side_effect = DomainError(
                "PROVIDER_NOT_CONFIGURED", "TikTok provider is not configured."
            )
            response = self.client.post(
                "/api/intake/",
                data=json.dumps(
                    {
                        "messages": [
                            {"role": "user", "content": "Inspect https://www.tiktok.com/@artist"}
                        ]
                    }
                ),
                content_type="application/json",
                **csrf_headers(self.client),
            )
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["code"], "PROVIDER_NOT_CONFIGURED")
        self.assertEqual(Project.objects.count(), 0)


class UserDateTests(SimpleTestCase):
    """Plan dates such as today follow the user's calendar within one day of the server."""

    @patch("backend.core.intake.views.timezone.localdate", return_value=date(2026, 12, 12))
    def test_client_date_is_used_only_within_a_day(self, _today: Mock) -> None:
        """Accept the browser date a time zone allows and reject any other value."""
        factory = RequestFactory()
        self.assertEqual(user_today(factory.post("/")), date(2026, 12, 12))
        for value, expected in (
            ("2026-12-13", date(2026, 12, 13)),
            ("2026-12-11", date(2026, 12, 11)),
        ):
            request = factory.post("/", headers={"X-Client-Date": value})
            self.assertEqual(user_today(request), expected)
        for value in ("2026-12-14", "20261213", "2026-12-1", "tomorrow"):
            with self.assertRaises(DomainError) as failure:
                user_today(factory.post("/", headers={"X-Client-Date": value}))
            self.assertEqual(failure.exception.code, "VALIDATION_ERROR")
