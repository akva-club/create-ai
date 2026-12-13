"""Regression coverage for research ownership, evidence and campaign cost assumptions."""

from unittest.mock import Mock
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

from django.contrib.auth.models import AnonymousUser, User
from django.test import SimpleTestCase, TestCase, override_settings
from django.utils import timezone
from pydantic import ValidationError

from backend.core.briefs.proposals import BriefChanges
from backend.core.browser.models import PageCapture
from backend.core.browser.results import SearchResults
from backend.core.creators.budget import spendable
from backend.core.errors import DomainError
from backend.core.intake.contracts import SourceObservation
from backend.core.intake.drafts import DraftRequest, DraftResponse, DraftView, IdeaPart
from backend.core.intake.models import Conversation
from backend.core.intake.serialization import conversation_payload
from backend.core.intake.services import IntakeService
from backend.core.jobs.models import Job
from backend.core.tests.test_track_brief import TODAY, parts, scripted, track


def capture(job: Job, url: str, text: str, title: str = "Artist profile") -> None:
    """Store an isolated browser observation for one real job without making a network call."""
    PageCapture.objects.create(
        job=job,
        url=url,
        title=title,
        text=text,
        content_hash=uuid4().hex,
        byte_size=len(text),
        artifact_path="isolated.html",
    )


class ArtistResearchTests(TestCase):
    def setUp(self) -> None:
        """Use actual signed drafts and job admission with isolated metadata and model I/O."""
        self.user = User.objects.create_user(username="listener")
        self.reader, self.generator = Mock(), Mock()
        self.generator.generate.side_effect = scripted
        self.service = IntakeService(self.generator, self.reader)

    def start(self, source: SourceObservation) -> DraftView:
        """Submit a new recording with user constraints that must stay out of public queries."""
        self.reader.inspect.return_value = source
        request = DraftRequest(messages=[{"role": "user", "content": f"Private goal {source.url}"}])
        return self.service.draft(request, self.user, today=TODAY).draft

    def advance(self, draft: DraftView, action: str | None = None) -> DraftResponse:
        """Send a signed continuation for the same owner."""
        return self.service.draft(
            DraftRequest(draft_token=draft.token, research_action=action), self.user, today=TODAY
        )

    def test_only_owned_original_music_pages_feed_every_step_and_saved_conversation(self) -> None:
        """Block generation during browsing and preserve bounded, attributable evidence."""
        draft = self.start(track())
        job = Job.objects.get(pk=draft.research.job_id, owner=self.user)
        target = urlsplit(job.input["target"])
        self.assertEqual((target.hostname, target.path), ("www.google.com", "/search"))
        self.assertIn("Test Artist", parse_qs(target.query)["q"][0])
        self.assertNotIn("Private goal", str(job.input))
        self.assertTrue(job.input["automatic"])
        self.assertEqual(self.advance(draft).draft.research.job_id, job.id)
        self.generator.generate.assert_not_called()
        for actor in (AnonymousUser(), User.objects.create_user(username="other")):
            with self.assertRaises(DomainError):
                self.service.draft(DraftRequest(draft_token=draft.token), actor, today=TODAY)
        capture(job, job.input["target"], "Test Artist album snippets")
        capture(job, "https://127.0.0.1/", "Test Artist music")
        capture(job, "https://news.example/other", "Other band's chart history.")
        capture(job, "https://news.example/terms", "Test Artist permission is required.")
        capture(job, "https://news.example/bio", "Test Artist released a platinum album. " * 80)
        job.status = Job.Status.SUCCEEDED
        job.save()
        step = self.advance(draft)
        self.assertIsNone(step.draft.research)
        self.assertEqual(len(step.draft.source.artist_sources), 1)
        self.assertLessEqual(len(step.draft.source.artist_sources[0].excerpt), 800)
        self.generator.generate.assert_not_called()
        while step.draft:
            step = self.advance(step.draft)
        self.assertEqual(self.generator.generate.call_count, 4)
        for call in self.generator.generate.call_args_list:
            context = call.args[0]
            self.assertEqual(context["source"]["artistSources"][0]["site"], "news.example")
            self.assertIn("platinum album", str(context["source"]))
            self.assertNotIn("snippets", str(context))
            self.assertNotIn("400 EUR", context["instructions"])
        saved = conversation_payload(Conversation.objects.get(owner=self.user))["release"]
        self.assertEqual(saved["source"]["artistSources"][0]["url"], "https://news.example/bio")
        self.assertEqual(saved["brief"]["estimate"]["postsPerMarket"], 2)
        self.assertIsNone(
            BriefChanges(budgetEur=900).apply(step.result.brief, "Change it").estimate
        )
        self.reader.inspect.assert_called_once()

    def test_retry_and_skip_never_repeat_the_lookup_or_accept_search_snippets(self) -> None:
        """Empty evidence defaults to metadata and an explicit retry reuses the next job."""
        draft = self.start(track())
        job = Job.objects.get()
        capture(job, job.input["target"], "Test Artist topped music charts.")
        job.status = Job.Status.SUCCEEDED
        job.save()
        failed = self.advance(draft).draft
        self.assertEqual(failed.research.code, "NO_ARTIST_SOURCES")
        self.assertIsNone(self.advance(failed).draft.research)
        retry = self.advance(failed, "retry").draft
        self.assertNotEqual(job.id, retry.research.job_id)
        self.assertEqual(self.advance(failed, "retry").draft.research, retry.research)
        skipped = self.advance(retry, "skip").draft
        self.assertIsNone(skipped.research)
        self.assertEqual(skipped.source.artist_sources, [])
        self.assertEqual(Job.objects.get(pk=retry.research.job_id).status, Job.Status.CANCELLED)
        self.generator.generate.assert_not_called()
        self.assertEqual(self.advance(skipped).draft.next, "idea")
        self.reader.inspect.assert_called_once()

    def test_worker_failure_finishes_from_metadata_without_importing_partial_results(self) -> None:
        """Continue all four steps without a user action, a second job or a paid reread."""
        source = track()
        draft = self.start(source)
        job = Job.objects.get()
        capture(job, "https://music.example/bio", "Test Artist released a platinum album.")
        job.status = Job.Status.FAILED
        job.error_code = "WORKER_FAILURE"
        job.save()
        failed = self.advance(draft).draft
        self.assertEqual(failed.research.code, "WORKER_FAILURE")
        step = self.advance(failed)
        self.assertEqual(step.draft.next, "market")
        self.assertIsNone(step.draft.research)
        self.generator.generate.assert_not_called()
        while step.draft:
            step = self.advance(step.draft)
        self.assertEqual(step.result.source, source)
        self.assertEqual(self.generator.generate.call_count, 4)
        for call in self.generator.generate.call_args_list:
            self.assertNotIn("artistSources", call.args[0]["source"])
            self.assertNotIn("platinum album", str(call.args[0]))
        self.assertEqual(Job.objects.get().status, Job.Status.FAILED)
        self.reader.inspect.assert_called_once()

    @override_settings(BROWSER_MAX_PENDING=0)
    def test_full_queue_continues_without_a_job(self) -> None:
        """An unavailable browser slot cannot block a draft with inspected metadata."""
        draft = self.start(track())
        self.assertEqual(draft.research.code, "CAPACITY_LIMIT")
        self.assertIsNone(self.advance(draft).draft.research)
        self.assertFalse(Job.objects.exists())
        self.reader.inspect.assert_called_once()

    def test_deadline_and_cancellation_end_polling_without_user_input(self) -> None:
        """Continue even before the dispatcher records a missed deadline."""
        for status in (Job.Status.CANCELLED, Job.Status.EXPIRED, Job.Status.RUNNING):
            with self.subTest(status=status):
                draft = self.start(track())
                Job.objects.filter(pk=draft.research.job_id).update(
                    status=status, deadline=timezone.now()
                )
                failed = self.advance(draft).draft
                self.assertTrue(failed.research.code)
                self.assertIsNone(self.advance(failed).draft.research)

    def test_spotify_credit_is_checked_before_search_and_remains_a_hint(self) -> None:
        """Use the exact embed only, without guessing a same-title song or performer."""
        source = track().model_copy(
            update={
                "provider": "Spotify",
                "url": "https://open.spotify.com/track/abc",
                "artist": None,
                "artist_role": "unknown",
                "missing_fields": ["artist"],
            }
        )
        draft = self.start(source)
        job = Job.objects.get()
        self.assertEqual(job.input["target"], "https://open.spotify.com/embed/track/abc")
        capture(
            job, "https://wrong.example/", "Evening Light\nOther", "Evening Light - Other | Spotify"
        )
        capture(
            job,
            job.input["target"],
            "Evening Light\nPreview\nTest Artist",
            "Evening Light - Test Artist | Spotify",
        )
        job.status = Job.Status.SUCCEEDED
        job.save()
        next_draft = self.advance(draft).draft
        self.assertIn("Test Artist", parse_qs(urlsplit(next_draft.research.target).query)["q"][0])
        self.assertEqual(next_draft.source, source)
        self.assertEqual(self.advance(draft).draft.research, next_draft.research)
        self.assertEqual(Job.objects.count(), 2)
        second = Job.objects.get(pk=next_draft.research.job_id)
        second.status = Job.Status.SUCCEEDED
        second.save()
        self.assertEqual(self.advance(next_draft, "skip").draft.source, source)
        failed = self.advance(next_draft).draft
        self.assertEqual(self.advance(failed).draft.source, source)
        capture(second, "https://music.example/bio", "Test Artist released a platinum album.")
        matched = self.advance(next_draft).draft.source
        self.assertEqual(matched.artist, "Test Artist")
        self.assertEqual(matched.artist_role, "unknown")
        self.assertEqual(matched.missing_fields, [])
        self.generator.generate.assert_not_called()

    def test_video_research_connects_the_act_to_the_song_and_demand(self) -> None:
        """A channel stays separate while the video title identifies relevant music passages."""
        source = track().model_copy(
            update={
                "provider": "YouTube",
                "artist": "Archive channel",
                "artist_role": "uploader",
                "title": "The Signals - Evening Light (Official Video)",
            }
        )
        draft = self.start(source)
        job = Job.objects.get()
        self.assertIn("The Signals", parse_qs(urlsplit(job.input["target"]).query)["q"][0])
        self.assertNotIn("Archive", job.input["target"])
        capture(
            job,
            job.input["reference"],
            "For the unrelated song, see The Signals (song).\n"
            "The Signals are a trip hop collective based in London.\n"
            + "Early career and concerts. " * 60
            + "\nThe album includes the song Evening Light.\n"
            + "The group won 2 awards for its second album.",
        )
        job.status = Job.Status.SUCCEEDED
        job.save()
        result = self.advance(draft).draft.source
        self.assertEqual(result.artist_role, "uploader")
        self.assertNotIn("unrelated", result.artist_sources[0].excerpt)
        for clue in ("trip hop", "Evening Light", "2 awards"):
            self.assertIn(clue, result.artist_sources[0].excerpt)

    def test_uncredited_mix_uses_the_video_and_does_not_infer_a_performer(self) -> None:
        """Use the canonical video without crediting its inspiration."""
        source = track().model_copy(
            update={
                "provider": "YouTube",
                "url": "https://www.youtube.com/watch?v=abcdefghijk",
                "artist": "Archive channel",
                "artist_role": "uploader",
                "title": "The Signals Inspired Mix | Late Night Beats",
            }
        )
        draft = self.start(source)
        job = Job.objects.get()
        self.assertEqual(job.input["reference"], source.url)
        self.assertEqual(job.input["subject"], "The Signals Inspired Mix")
        query = parse_qs(urlsplit(job.input["target"]).query)
        self.assertEqual(query["q"], ["The Signals Inspired Mix music"])
        capture(job, "https://consent.google.com/", f"{source.title} music snippets")
        capture(job, source.url, f"{source.title}\nAn independent electronic music collection.")
        job.status = Job.Status.SUCCEEDED
        job.save()
        result = self.advance(draft).draft.source
        self.assertEqual(result.artist_role, "uploader")
        self.assertEqual(result.artist, source.artist)
        self.assertEqual([page.url for page in result.artist_sources], [source.url])

    def test_stateless_drafts_do_not_launch_a_browser_or_accept_supplied_sources(self) -> None:
        """Only server-verified pages can enter a signed draft."""
        self.reader.inspect.return_value = track()
        messages = [{"role": "user", "content": track().url}]
        draft = self.service.draft(DraftRequest(messages=messages), today=TODAY).draft
        self.assertIsNone(draft.research)
        self.assertFalse(Job.objects.exists())
        with self.assertRaises(ValidationError):
            DraftRequest(draftToken=draft.token, artistSources=[{"url": "https://wrong.example/"}])
        with self.assertRaises(ValidationError):
            DraftRequest(messages=messages, researchAction="skip")


class EstimateTests(SimpleTestCase):
    def test_budget_explanation_can_be_longer_than_a_card(self) -> None:
        """Keep the complete explanation across generation and validated budget storage."""
        data = parts()[IdeaPart].model_dump()
        data["rationale"] = "One pilot tests whether listeners save the mix. " * 12
        idea = IdeaPart.model_validate(data)
        self.assertGreater(len(idea.rationale), 400)
        self.assertEqual(idea.proposal(1)["estimate"]["rationale"], data["rationale"].strip())
        for field, size in (("rationale", 1201), ("free_text", 401)):
            with self.subTest(field=field), self.assertRaises(ValidationError):
                IdeaPart.model_validate({**data, field: "x" * size})

    def test_cost_scales_with_scope_and_reserve_rounding_preserves_the_plan(self) -> None:
        """The totals derive from creator slots and one set of campaign expenses."""
        idea = parts()[IdeaPart]
        self.assertEqual(idea.proposal(1)["budgetMinor"], 43000)
        expanded = idea.proposal(3)
        self.assertGreater(expanded["budgetMinor"], 43000)
        self.assertEqual(spendable(expanded), 98700)
        self.assertEqual(
            idea.model_copy(
                update={
                    "posts_per_market": 0,
                    "post_cap_eur": 0,
                    "production_eur": 0,
                    "promotion_eur": 0,
                }
            ).proposal(2)["budgetMinor"],
            0,
        )
        for update in ({"post_cap_eur": 0}, {"post_cap_eur": 1000000}):
            with self.assertRaises(DomainError):
                idea.model_copy(update=update).proposal(2)

    def test_browser_skips_unrelated_destinations_before_navigation(self) -> None:
        """Use titles and decoded URL slugs to discard unrelated results for named subjects."""
        self.assertEqual(
            SearchResults(
                [
                    {"url": "https://other.example/consent", "title": "Sign in"},
                    {"url": "https://artist.example/Test_Artist"},
                    {"url": "https://news.example/bio", "title": "Test Artist tour"},
                ],
                "Test Artist",
            ).destinations(),
            ["https://artist.example/Test_Artist", "https://news.example/bio"],
        )
