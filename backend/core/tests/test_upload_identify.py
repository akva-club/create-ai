"""Uploaded songs without an artist tag are identified by title, then by a sung line."""

from datetime import timedelta
from unittest.mock import Mock
from urllib.parse import parse_qs, urlsplit

from django.contrib.auth.models import User
from django.test import SimpleTestCase, TestCase
from django.utils import timezone

from backend.core.errors import DomainError
from backend.core.intake.drafts import BriefDraft, DraftRequest, DraftResponse, DraftView
from backend.core.intake.models import Conversation
from backend.core.intake.services import IntakeService
from backend.core.intake.uploads import (
    LyricsProfile,
    TrackIdentity,
    UploadIdentifier,
    sung_line,
)
from backend.core.integrations.ollama import GenerationResult
from backend.core.jobs.models import Job
from backend.core.projects.models import Project
from backend.core.tests.test_artist_research import capture
from backend.core.tests.test_track_brief import TODAY, scripted_parts
from backend.core.uploads.models import Upload
from backend.core.videos.jobs import JobKind, JobStatus
from backend.core.videos.models import VideoJob

CHORUS = "we ride through the neon night"
LYRICS = [
    {"start": 0.0, "end": 2.0, "text": "City lights are calling"},
    {"start": 2.0, "end": 4.0, "text": CHORUS},
    {"start": 4.0, "end": 6.0, "text": "Hold on to the radio tonight"},
    {"start": 6.0, "end": 8.0, "text": CHORUS},
]


class SungLineTests(SimpleTestCase):
    def test_the_repeated_line_with_enough_words_is_searched(self) -> None:
        """Prefer the chorus, and skip lines too short to identify a song."""
        self.assertEqual(sung_line(LYRICS), CHORUS)
        self.assertIsNone(sung_line([{"start": 0, "end": 1, "text": "oh yeah"}]))

    def test_an_identity_needs_a_quote_from_a_page_that_names_the_artist(self) -> None:
        """Discard a name the pages do not state, even when the model claims a match."""
        generator = Mock()
        pages = [{"title": "Lyrics", "url": "https://lyrics.example/a", "excerpt": "by Kavinsky"}]
        for quote in ("Nightcall by Kavinsky, 2010", "Nightcall by Someone"):
            generator.generate.return_value = GenerationResult(
                TrackIdentity(found=True, artist="Kavinsky", title="Nightcall", quote=quote),
                "model",
                1,
            )
            self.assertIsNone(UploadIdentifier(generator).identify(pages, {}))
        generator.generate.return_value = GenerationResult(
            TrackIdentity(found=True, artist="Kavinsky", title="Nightcall", quote="by Kavinsky"),
            "model",
            1,
        )
        self.assertEqual(UploadIdentifier(generator).identify(pages, {}).artist, "Kavinsky")


class UploadIdentifyTests(TestCase):
    def setUp(self) -> None:
        """Script each model reading by its output contract and keep browsing isolated."""
        self.user = User.objects.create_user(username="listener")
        self.identity = TrackIdentity(found=False)
        self.steps = scripted_parts()
        self.generator = Mock()
        self.generator.generate.side_effect = self.generate
        self.service = IntakeService(self.generator, Mock())

    def generate(self, context: object, output: type, **options: object) -> GenerationResult:
        """Answer identification and lyrics readings, then the brief steps."""
        if output is TrackIdentity:
            return GenerationResult(self.identity, "model", 1)
        if output is LyricsProfile:
            profile = LyricsProfile(
                language="en", genre="synthwave", mood="nocturnal", themes="driving at night"
            )
            return GenerationResult(profile, "model", 1)
        return self.steps(context, output, **options)

    def upload(self, tags: dict[str, str] | None = None) -> Upload:
        """Store an upload record of this account without touching the file system."""
        return Upload.objects.create(
            owner=self.user,
            file_path="song.mp3",
            filename="track_07.mp3",
            duration=31.5,
            tags=tags or {},
        )

    def advance(self, draft: DraftView, action: str | None = None) -> DraftResponse:
        """Continue the signed draft as the page does."""
        return self.service.draft(
            DraftRequest(draft_token=draft.token, research_action=action), self.user, today=TODAY
        )

    def finish(self, draft: DraftView) -> DraftResponse:
        """Run the remaining brief steps, skipping any research."""
        step = self.advance(draft)
        while step.draft is not None:
            step = self.advance(step.draft, "skip" if step.draft.research else None)
        return step

    def test_title_search_names_the_artist_and_the_brief_fills_the_upload_project(self) -> None:
        """Start the project and transcription at once, then credit the artist a page names."""
        upload = self.upload()
        draft = self.service.draft(DraftRequest(upload_id=upload.pk), self.user, today=TODAY).draft
        project = Project.objects.get(upload=upload, owner=self.user)
        self.assertEqual(project.artist, "")
        self.assertTrue(VideoJob.objects.filter(project=project, kind=JobKind.LYRICS).exists())
        self.assertEqual(draft.source.title, "track_07")
        self.assertTrue(draft.source.url.endswith(f"/api/uploads/{upload.pk}/audio/"))
        job = Job.objects.get(pk=draft.research.job_id)
        self.assertIn("track_07", parse_qs(urlsplit(job.input["target"]).query)["q"][0])
        capture(job, job.input["target"], "track_07 - Nightcall by Kavinsky - official audio")
        job.status = Job.Status.SUCCEEDED
        job.save()
        self.identity = TrackIdentity(
            found=True, artist="Kavinsky", title="Nightcall", quote="Nightcall by Kavinsky"
        )
        step = self.advance(draft)
        if step.draft.research and step.draft.research.code:
            step = self.advance(step.draft, "skip")
        draft = step.draft
        self.assertEqual((draft.source.artist, draft.source.title), ("Kavinsky", "Nightcall"))
        self.assertNotEqual(draft.research.job_id, job.pk)
        self.assertIsNone(draft.waiting)
        result = self.finish(draft).result
        self.assertEqual(result.project_id, str(project.pk))
        project.refresh_from_db()
        self.assertEqual((project.title, project.artist), ("Nightcall", "Kavinsky"))
        self.assertEqual(project.briefs.count(), 1)
        self.assertTrue(Conversation.objects.filter(project=project).exists())
        with self.assertRaises(DomainError):
            self.service.draft(DraftRequest(upload_id=upload.pk), self.user, today=TODAY)

    def test_an_unknown_song_is_searched_by_its_line_then_described_by_its_lyrics(self) -> None:
        """Wait for the transcript, search the chorus, and brief from the lyrics profile."""
        upload = self.upload()
        draft = self.service.draft(DraftRequest(upload_id=upload.pk), self.user, today=TODAY).draft
        draft = self.advance(draft, "skip").draft
        self.assertEqual(draft.waiting, "lyrics")
        self.assertEqual(self.advance(draft).draft.waiting, "lyrics")
        lyrics = VideoJob.objects.get(project__upload=upload, kind=JobKind.LYRICS)
        lyrics.lyrics, lyrics.status = LYRICS, JobStatus.READY
        lyrics.save()
        draft = self.advance(draft).draft
        self.assertIsNone(draft.waiting)
        line_job = Job.objects.get(pk=draft.research.job_id)
        self.assertEqual(parse_qs(urlsplit(line_job.input["target"]).query)["q"][0], f'"{CHORUS}"')
        line_job.status = Job.Status.SUCCEEDED
        line_job.save()
        draft = self.advance(draft).draft
        self.assertIsNone(draft.research)
        self.assertIsNone(draft.source.artist)
        self.assertIn("synthwave", draft.source.lyrics_summary)
        self.generator.generate.reset_mock()
        self.finish(draft)
        market = self.generator.generate.call_args_list[0].args[0]
        self.assertIn("driving at night", market["source"]["lyricsSummary"])

    def test_a_failed_transcription_or_a_long_wait_continues_from_the_file(self) -> None:
        """Never stall the brief on the video PC."""
        upload = self.upload()
        draft = self.service.draft(DraftRequest(upload_id=upload.pk), self.user, today=TODAY).draft
        draft = self.advance(draft, "skip").draft
        restored = BriefDraft.restore(draft.token)
        restored.lyrics_since = timezone.now() - timedelta(minutes=5)
        late = DraftView.of(restored)
        self.assertIsNone(self.advance(late).draft.waiting)
        VideoJob.objects.filter(project__upload=upload).update(status=JobStatus.FAILED)
        self.assertIsNone(self.advance(draft).draft.waiting)

    def test_a_tagged_artist_skips_identification_and_another_account_is_refused(self) -> None:
        """Research the credited artist directly; an upload stays with its owner."""
        upload = self.upload({"artist": "Test Artist", "title": "Evening Light"})
        other = User.objects.create_user(username="other")
        with self.assertRaises(DomainError) as failure:
            self.service.draft(DraftRequest(upload_id=upload.pk), other, today=TODAY)
        self.assertEqual(failure.exception.code, "NOT_FOUND")
        draft = self.service.draft(DraftRequest(upload_id=upload.pk), self.user, today=TODAY).draft
        self.assertEqual(draft.source.artist_role, "performer")
        job = Job.objects.get(pk=draft.research.job_id)
        self.assertIn("Test Artist", parse_qs(urlsplit(job.input["target"]).query)["q"][0])
        self.assertIsNone(self.advance(draft, "skip").draft.waiting)
