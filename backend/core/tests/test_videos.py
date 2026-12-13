"""Video templates, card rendering and render records."""

import io
import json
import shutil
import subprocess
import tempfile
import uuid
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
from typing import cast
from unittest.mock import patch

from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import Client, SimpleTestCase, TestCase, override_settings
from pydantic import BaseModel

from backend.core.briefs.models import BriefRevision
from backend.core.campaigns.assembly import assemble
from backend.core.campaigns.context import retrieve_context
from backend.core.campaigns.models import CampaignRun
from backend.core.common.types import JsonObject
from backend.core.creators.models import SearchRun
from backend.core.errors import DomainError
from backend.core.integrations.ollama import GenerationResult
from backend.core.projects.models import Project
from backend.core.schema import schema
from backend.core.tests.test_campaign import BRIEF, valid_copy
from backend.core.uploads.models import Upload
from backend.core.uploads.services import AudioStorage
from backend.core.videos.contracts import LyricScenePrompts, SceneCopy, TemplateCopy
from backend.core.videos.jobs import JobKind, JobStatus, VideoJobs, WorkerFile
from backend.core.videos.lyrics import LyricsMatcher, scene_lyrics
from backend.core.videos.models import VideoJob, VideoRender, VideoTemplate
from backend.core.videos.references import ReferenceSample
from backend.core.videos.rendering import PALETTES, CardRenderer, CardVideo
from backend.core.videos.renders import RenderRequest, VideoRenders, file_url
from backend.core.videos.songs import SongProcessor, loudest_start
from backend.core.videos.templates import CampaignPostSource, TemplateSource, VideoTemplates

TEXTS = ["Heard this beat in a dream", "One track, one night city", "What do you fall asleep to?"]


def template_copy() -> TemplateCopy:
    """Return a valid three-scene model output."""
    return TemplateCopy(
        name="Night city",
        scenes=[
            SceneCopy(
                text=text,
                direction="Close-up, slow push in.",
                visual_prompt="Neon city street at night, slow dolly forward, rain reflections.",
            )
            for text in TEXTS
        ],
        caption="Night drive soundtrack",
        assumptions=["The artist films at night."],
    )


class TemplateGenerator:
    """Return a fixed template or raise a fixed error, recording every call."""

    def __init__(self, outcome: TemplateCopy | LyricScenePrompts | DomainError) -> None:
        """Bind the outcome of every call."""
        self.outcome = outcome
        self.calls: list[tuple[JsonObject, str, int | None]] = []

    def generate[T: BaseModel](
        self,
        context: JsonObject,
        output_model: type[T],
        *,
        task: str,
        timeout_seconds: float,
        max_tokens: int | None = None,
    ) -> GenerationResult[T]:
        """Record the call; return the scripted output or raise the scripted error."""
        self.calls.append((context, task, max_tokens))
        if isinstance(self.outcome, DomainError):
            raise self.outcome
        return GenerationResult(cast(T, self.outcome), "fixture-model", 5)


class FileRenderer(CardRenderer):
    """Write placeholder bytes instead of running ffmpeg, or raise a fixed error."""

    def __init__(self, error: DomainError | None = None) -> None:
        """Bind the optional failure of every render."""
        super().__init__("ffmpeg", Path("font.ttf"), 1)
        self.error = error
        self.videos: list[CardVideo] = []

    def render(self, video: CardVideo, audio: Path, output: Path) -> None:
        """Record the video; write the output or raise the scripted error."""
        self.videos.append(video)
        if self.error is not None:
            raise self.error
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_bytes(b"mp4")


class RenderRequestTests(SimpleTestCase):
    """Validate editor input before any record or file is created."""

    def test_accepts_three_texts_and_normalizes_whitespace(self) -> None:
        """Valid input keeps the palette and offset and collapses spaces."""
        request = RenderRequest.validated(["  a  b ", "c", "d"], 2, "violet")
        self.assertEqual((request.texts, request.start_seconds), (("a b", "c", "d"), 2.0))

    def test_rejects_invalid_input(self) -> None:
        """Wrong counts, empty or long text, bad offsets and palettes are refused."""
        cases = [
            (["a", "b"], 0, "mint"),
            (["a", "", "c"], 0, "mint"),
            (["a" * 121, "b", "c"], 0, "mint"),
            (TEXTS, -1, "mint"),
            (TEXTS, float("nan"), "mint"),
            (TEXTS, True, "mint"),
            (TEXTS, 0, "gold"),
        ]
        for texts, start, palette in cases:
            with self.subTest(start=start, palette=palette), self.assertRaises(DomainError):
                RenderRequest.validated(texts, start, palette)


class TemplateSourceTests(SimpleTestCase):
    """Accept at most one complete base and a supported language."""

    def test_rejects_unknown_language_and_mixed_or_partial_bases(self) -> None:
        """An unknown language, half an idea or two bases are refused."""
        cases = [
            ("de", None, None, None, None),
            ("uk", None, None, str(uuid.uuid4()), None),
            ("uk", str(uuid.uuid4()), None, None, None),
            ("uk", None, "video-1", str(uuid.uuid4()), "I1"),
        ]
        for case in cases:
            with self.subTest(case=case), self.assertRaises(DomainError):
                TemplateSource.validated(*case)

    def test_accepts_own_idea(self) -> None:
        """No base at all is the own-idea template."""
        source = TemplateSource.validated("en", None, None, None, None)
        self.assertEqual(source.language, "en")


class CardRendererTests(SimpleTestCase):
    """Build ffmpeg input safely and report missing dependencies explicitly."""

    def test_filter_graph_reads_text_from_files_in_palette_colors(self) -> None:
        """Scene and footer text come from files; colors come from the palette."""
        graph = CardRenderer("ffmpeg", Path("font.ttf"), 30).filter_graph(PALETTES["sunset"])
        self.assertIn("textfile=scene0.txt", graph)
        self.assertIn("textfile=scene2.txt", graph)
        self.assertIn("textfile=artist.txt", graph)
        self.assertIn("fontcolor=0xffbe95", graph)
        self.assertNotRegex(graph, r"[:,]text=")

    def test_missing_ffmpeg_is_a_configuration_error(self) -> None:
        """A missing executable fails before any file is written."""
        renderer = CardRenderer("ffmpeg-missing-" + uuid.uuid4().hex, Path("font.ttf"), 30)
        video = CardVideo(tuple(TEXTS), PALETTES["mint"], 0, "Moment", "Artist")
        with tempfile.TemporaryDirectory() as directory, self.assertRaises(DomainError) as raised:
            renderer.render(video, Path(directory) / "a.wav", Path(directory) / "out.mp4")
        self.assertEqual(raised.exception.code, "CONFIGURATION_ERROR")

    def test_rejects_non_positive_timeout(self) -> None:
        """The render time limit must be positive."""
        with self.assertRaises(DomainError):
            CardRenderer("ffmpeg", Path("font.ttf"), 0)

    def test_renders_a_fifteen_second_vertical_mp4(self) -> None:
        """With ffmpeg and the configured font, a real render has the card format."""
        font = Path(settings.VIDEO_FONT_PATH)
        ffmpeg = shutil.which(settings.FFMPEG_PATH)
        ffprobe = shutil.which("ffprobe")
        if ffmpeg is None or ffprobe is None or not font.is_file():
            self.skipTest("ffmpeg, ffprobe or the video font is not installed.")
        with tempfile.TemporaryDirectory() as directory:
            work = Path(directory)
            audio = work / "track.wav"
            subprocess.run(
                [ffmpeg, "-loglevel", "error", "-f", "lavfi", "-i", "sine=d=20", str(audio)],
                check=True,
                timeout=30,
            )
            output = work / "card.mp4"
            video = CardVideo(tuple(TEXTS), PALETTES["mint"], 2, "Moment", "Artist")
            CardRenderer(settings.FFMPEG_PATH, font, 60).render(video, audio, output)
            probe = subprocess.run(
                [
                    ffprobe,
                    "-v",
                    "error",
                    "-show_entries",
                    "stream=width,height:format=duration",
                    "-of",
                    "csv=p=0",
                    str(output),
                ],
                capture_output=True,
                check=True,
                text=True,
                timeout=30,
            ).stdout.split()
        self.assertIn("1080,1920", probe)
        self.assertAlmostEqual(float(probe[-1]), 15, delta=0.1)


class VideoStudioSetup(TestCase):
    """A project with a brief, a saved search and an owned audio file."""

    def setUp(self) -> None:
        """Create the owner, project, brief, references and an audio file on disk."""
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root)
        self.user = get_user_model().objects.create_user(username=f"video-{uuid.uuid4()}")
        self.project = Project.objects.create(
            owner=self.user, title="Moment", artist="Artist", source_url="https://example.org/t"
        )
        self.brief = BriefRevision.objects.create(
            project=self.project, version=1, data=deepcopy(BRIEF)
        )
        references = [
            {"providerVideoId": "low", "caption": "Low", "views": "10"},
            {"providerVideoId": "top", "caption": "Top", "views": "900"},
            {"providerVideoId": "unknown", "caption": "Unknown", "views": None},
        ]
        self.search = SearchRun.objects.create(
            project=self.project,
            brief=self.brief,
            query="indie",
            status="LIVE",
            result={"references": references},
        )
        (self.root / "tracks").mkdir()
        (self.root / "tracks/a.wav").write_bytes(b"RIFF")
        self.upload = Upload.objects.create(
            owner=self.user, file_path="tracks/a.wav", filename="a.wav", duration=30.0
        )
        self.jobs = VideoJobs(
            AudioStorage(self.root), self.root, SongProcessor(settings.FFMPEG_PATH, 60)
        )


class VideoTemplateTests(VideoStudioSetup):
    """Generate templates from a base and the brief; save nothing on failure."""

    def test_selected_post_queues_one_batch_from_the_saved_script(self) -> None:
        """Only the current, owned script reaches the model and a double click cannot requeue it."""
        plan = assemble(retrieve_context(self.project), valid_copy())
        run = CampaignRun.objects.create(
            project=self.project,
            brief=self.brief,
            status="OLLAMA",
            result=plan.model_dump(mode="json"),
        )
        item, script = plan.planItems[1], plan.videoScripts[1]
        generator = TemplateGenerator(template_copy())
        service = VideoTemplates(generator, self.jobs)
        query = """mutation($id: ID!, $source: TemplateSourceInput!) {
            createVideoTemplate(projectId: $id, source: $source) { id data }
        }"""
        post = {"runId": str(run.pk), "revision": plan.revision, "scriptId": script.id}
        variables = {"id": str(self.project.pk), "source": {"language": "en", "campaignPost": post}}
        with patch("backend.core.videos.schema.video_templates", return_value=service):
            response = schema.execute_sync(
                query,
                variable_values=variables,
                context_value=SimpleNamespace(request=SimpleNamespace(user=self.user)),
            )
        self.assertIsNone(response.errors)
        template = response.data["createVideoTemplate"]
        self.assertEqual(
            template["data"]["campaignPost"], {**post, "date": item.date, "task": item.task}
        )
        base = generator.calls[0][0]["base"]
        self.assertEqual(base["hook"], script.hook)
        self.assertEqual(base["shots"], script.shots)
        jobs = self.project.video_jobs.filter(template_id=template["id"], status=JobStatus.QUEUED)
        self.assertCountEqual(jobs.values_list("scene", flat=True), [0, 1, 2])
        for revision, script_id, code in (
            (plan.revision, script.id, "VALIDATION_ERROR"),
            (plan.revision, "unknown", "VALIDATION_ERROR"),
            (plan.revision + 1, script.id, "STALE_PLAN"),
        ):
            source = CampaignPostSource(str(run.pk), revision, script_id)
            with self.subTest(source=source), self.assertRaises(DomainError) as error:
                service.create(
                    self.user,
                    self.project.pk,
                    TemplateSource.validated("en", None, None, None, None, source),
                )
            self.assertEqual(error.exception.code, code)
        self.assertEqual(len(generator.calls), 1)

    def test_post_cannot_be_combined_with_a_reference(self) -> None:
        """Reject ambiguous sources before attempting generation."""
        with self.assertRaises(DomainError):
            TemplateSource.validated(
                "en", None, "top", None, None, CampaignPostSource(str(uuid.uuid4()), 1, "S1")
            )

    def test_references_are_ranked_by_views(self) -> None:
        """Videos without a view count count in the sample but are not ranked."""
        payload = ReferenceSample.of(self.project, None).payload()
        ids = [video["providerVideoId"] for video in payload["videos"]]
        self.assertEqual(ids, ["top", "low"])
        self.assertEqual((payload["sampleSize"], payload["rankedSampleSize"]), (3, 2))

    def test_creates_a_template_from_a_reference(self) -> None:
        """The reference caption reaches the model and the saved template keeps the base."""
        generator = TemplateGenerator(template_copy())
        source = TemplateSource.validated("uk", str(self.search.pk), "top", None, None)
        template = VideoTemplates(generator, self.jobs).create(self.user, self.project.pk, source)
        context, task, max_tokens = generator.calls[0]
        self.assertEqual((task, context["outputLanguage"]), ("video template", "Ukrainian"))
        self.assertEqual(context["base"]["caption"], "Top")
        self.assertIsNotNone(max_tokens)
        self.assertEqual(template.search_id, self.search.pk)
        self.assertEqual(template.data["reference"]["providerVideoId"], "top")
        self.assertEqual([s["endSecond"] for s in template.data["scenes"]], [3, 11, 15])
        self.assertEqual((template.generation_mode, template.model), ("GENERATED", "fixture-model"))

    def test_generation_failure_saves_nothing(self) -> None:
        """A failed model call raises and leaves no template."""
        generator = TemplateGenerator(DomainError("LLM_UNAVAILABLE", "Down."))
        source = TemplateSource.validated("en", None, None, None, None)
        with self.assertRaises(DomainError):
            VideoTemplates(generator, self.jobs).create(self.user, self.project.pk, source)
        self.assertFalse(self.project.video_templates.exists())

    def test_other_users_cannot_create_templates(self) -> None:
        """Another account cannot use the project."""
        other = get_user_model().objects.create_user(username=f"other-{uuid.uuid4()}")
        source = TemplateSource.validated("en", None, None, None, None)
        with self.assertRaises(DomainError):
            VideoTemplates(TemplateGenerator(template_copy()), self.jobs).create(
                other, self.project.pk, source
            )


class VideoRenderTests(VideoStudioSetup):
    """Record renders as READY or FAILED and serve only owned finished files."""

    def setUp(self) -> None:
        """Create a template to render."""
        super().setUp()
        source = TemplateSource.validated("en", None, None, None, None)
        self.template = VideoTemplates(TemplateGenerator(template_copy()), self.jobs).create(
            self.user, self.project.pk, source
        )

    def renders(self, renderer: FileRenderer) -> VideoRenders:
        """Compose renders over the temporary media root."""
        return VideoRenders(renderer, AudioStorage(self.root), self.jobs, self.root)

    def test_ready_render_has_a_file_for_its_owner_only(self) -> None:
        """A finished render is READY, has a URL and resolves only for the owner."""
        service = self.renders(FileRenderer())
        render = service.render(
            self.user,
            self.project.pk,
            self.template.pk,
            self.upload.pk,
            RenderRequest.validated(TEXTS, 5, "mint"),
        )
        self.assertEqual(render.status, "READY")
        self.assertEqual(render.config["trackTitle"], "Moment")
        self.assertEqual(file_url(render), f"/api/videos/renders/{render.pk}/file")
        _, path = service.file(self.user, render.pk)
        self.assertEqual(path.read_bytes(), b"mp4")
        other = get_user_model().objects.create_user(username=f"other-{uuid.uuid4()}")
        with self.assertRaises(DomainError) as raised:
            service.file(other, render.pk)
        self.assertEqual(raised.exception.code, "NOT_FOUND")

    def test_failed_render_is_recorded_and_raised(self) -> None:
        """A renderer error marks the render FAILED and reaches the caller."""
        service = self.renders(FileRenderer(DomainError("RENDER_FAILED", "Broken.")))
        with self.assertRaises(DomainError):
            service.render(
                self.user,
                self.project.pk,
                self.template.pk,
                self.upload.pk,
                RenderRequest.validated(TEXTS, 0, "mint"),
            )
        render = VideoRender.objects.get(project=self.project)
        self.assertEqual(
            (render.status, render.error, file_url(render)), ("FAILED", "Broken.", None)
        )

    def test_short_audio_is_refused_before_rendering(self) -> None:
        """A clip past the end of the audio is refused without a render record."""
        renderer = FileRenderer()
        with self.assertRaises(DomainError):
            self.renders(renderer).render(
                self.user,
                self.project.pk,
                self.template.pk,
                self.upload.pk,
                RenderRequest.validated(TEXTS, 20, "mint"),
            )
        self.assertEqual(renderer.videos, [])
        self.assertFalse(VideoRender.objects.exists())


MP4_BYTES = b"\x00\x00\x00\x18ftypisom" + b"\x00" * 64


def worker_file(data: bytes, name: str = "clip.mp4") -> WorkerFile:
    """Wrap bytes as a streamed worker result."""
    return WorkerFile(name=name, size=len(data), stream=io.BytesIO(data))


class ClipGraphTests(SimpleTestCase):
    """Scene clips replace the palette background with readable text on top."""

    def test_clip_graph_loops_each_scene_and_boxes_text(self) -> None:
        """Each clip plays forward and backward; text gets a dark box over video."""
        graph = CardRenderer("ffmpeg", Path("font.ttf"), 30).filter_graph(
            PALETTES["mint"], clips=True
        )
        self.assertEqual(graph.count("reverse"), 3)
        self.assertIn("concat=n=3", graph)
        self.assertIn("boxcolor=black@0.45", graph)
        self.assertNotIn("[1:v]null", graph)


class VideoJobTests(VideoStudioSetup):
    """Queue soundtrack and clip work, hand it to the worker and store results."""

    def template(self) -> VideoTemplate:
        """Create a template, which also queues the link project's soundtrack."""
        source = TemplateSource.validated("en", None, None, None, None)
        return VideoTemplates(TemplateGenerator(template_copy()), self.jobs).create(
            self.user, self.project.pk, source
        )

    def test_template_queues_one_soundtrack_for_a_link_project(self) -> None:
        """A second template does not queue the download again."""
        self.template()
        self.template()
        jobs = VideoJob.objects.filter(project=self.project, kind=JobKind.SOUNDTRACK)
        self.assertEqual(jobs.count(), 1)
        claimed = self.jobs.claim()
        self.assertEqual(VideoJobs.instructions(claimed)["sourceUrl"], self.project.source_url)

    def test_clip_requests_save_prompts_and_replace_queued_clips(self) -> None:
        """Edited prompts are kept on the template; a queued clip of the scene is replaced."""
        template = self.template()
        prompts = ["Calm sea at dawn", "City lights", "Empty stage"]
        first = self.jobs.request_clips(self.user, self.project.pk, template.pk, prompts, [1])
        second = self.jobs.request_clips(self.user, self.project.pk, template.pk, prompts, [0, 1])
        template.refresh_from_db()
        self.assertEqual([s["visualPrompt"] for s in template.data["scenes"]], prompts)
        first[0].refresh_from_db()
        self.assertEqual(first[0].status, JobStatus.FAILED)
        self.assertEqual([job.scene for job in second], [0, 1])

    def test_clip_requests_reject_invalid_input(self) -> None:
        """Wrong prompt counts, empty prompts and unknown scenes are refused."""
        template = self.template()
        for prompts, scenes in (
            (["a", "b"], [0]),
            (["a", "", "c"], [0]),
            (["a", "b", "c"], [3]),
            (["a", "b", "c"], []),
        ):
            with self.subTest(scenes=scenes), self.assertRaises(DomainError):
                self.jobs.request_clips(self.user, self.project.pk, template.pk, prompts, scenes)

    def test_worker_completes_clips_and_the_render_uses_all_of_them(self) -> None:
        """Ready clips for every scene become the render background."""
        template = self.template()
        VideoJob.objects.filter(kind=JobKind.SOUNDTRACK).delete()
        self.jobs.request_clips(self.user, self.project.pk, template.pk, ["a", "b", "c"], [0, 1, 2])
        for _ in range(3):
            job = self.jobs.claim()
            self.assertEqual(VideoJobs.instructions(job)["frames"], 97)
            self.jobs.complete(job.pk, worker_file(MP4_BYTES), "ltxv-2b")
        renderer = FileRenderer()
        render = VideoRenders(renderer, AudioStorage(self.root), self.jobs, self.root).render(
            self.user,
            self.project.pk,
            template.pk,
            self.upload.pk,
            RenderRequest.validated(TEXTS, 0, "mint"),
        )
        self.assertEqual(len(renderer.videos[0].backgrounds), 3)
        self.assertEqual(len(render.config["clipIds"]), 3)

    def test_worker_rejects_non_mp4_clips_and_records_failures(self) -> None:
        """A non-MP4 body is refused and a reported failure is kept on the job."""
        template = self.template()
        VideoJob.objects.filter(kind=JobKind.SOUNDTRACK).delete()
        self.jobs.request_clips(self.user, self.project.pk, template.pk, ["a", "b", "c"], [0])
        job = self.jobs.claim()
        with self.assertRaises(DomainError):
            self.jobs.complete(job.pk, worker_file(b"not a video"), "ltxv")
        failed = self.jobs.fail(job.pk, "Out of memory")
        self.assertEqual((failed.status, failed.error), (JobStatus.FAILED, "Out of memory"))
        self.assertFalse(list((self.root / "clips").glob("*")))

    @override_settings(VIDEO_WORKER_TOKEN="worker-secret")
    def test_worker_api_requires_the_token(self) -> None:
        """Claims without the token are refused; with it an empty queue answers 204."""
        VideoJob.objects.all().delete()
        client = Client()
        url = "/api/videos/worker/jobs/claim"
        self.assertEqual(client.post(url).status_code, 401)
        wrong = client.post(url, HTTP_AUTHORIZATION="Bearer nope")
        self.assertEqual(wrong.status_code, 401)
        right = client.post(url, HTTP_AUTHORIZATION="Bearer worker-secret")
        self.assertEqual(right.status_code, 204)


def tone_wav(ffmpeg: str, parts: list[tuple[float, float]]) -> bytes:
    """Return a mono WAV of sine tones, one (seconds, volume) part after another."""
    with tempfile.TemporaryDirectory() as directory:
        output = Path(directory) / "tone.wav"
        inputs: list[str] = []
        for seconds, _ in parts:
            inputs += ["-f", "lavfi", "-i", f"sine=frequency=440:duration={seconds}"]
        chain = "".join(f"[{i}:a]volume={volume}[a{i}];" for i, (_, volume) in enumerate(parts))
        joined = "".join(f"[a{i}]" for i in range(len(parts)))
        graph = f"{chain}{joined}concat=n={len(parts)}:v=0:a=1"
        subprocess.run(
            [ffmpeg, "-v", "error", *inputs, "-filter_complex", graph, "-ac", "1", str(output)],
            check=True,
            timeout=60,
        )
        return output.read_bytes()


def lyric_lines() -> list[JsonObject]:
    """Return lines sung across the first twenty seconds."""
    return [
        {"start": 0.5, "end": 2.5, "text": "Lights go down"},
        {"start": 4.0, "end": 9.0, "text": "We run through the rain"},
        {"start": 12.0, "end": 14.5, "text": "Do you feel it too"},
        {"start": 30.0, "end": 32.0, "text": "Outro"},
    ]


class SongMeasureTests(SimpleTestCase):
    """The chorus search and the per-scene lyrics are deterministic calculations."""

    def test_loudest_window_wins_and_short_songs_start_at_zero(self) -> None:
        """The window with the most power is chosen; a short song starts at 0."""
        levels = [-40.0] * 10 + [-5.0] * 15 + [-40.0] * 10
        self.assertEqual(loudest_start(levels, 15), 10.0)
        self.assertEqual(loudest_start([-5.0] * 15, 15), 0.0)

    def test_scene_lyrics_follow_the_scene_windows(self) -> None:
        """Lines land in every scene they overlap; scenes without singing stay empty."""
        self.assertEqual(
            scene_lyrics(lyric_lines(), 0),
            ["Lights go down", "We run through the rain", "Do you feel it too"],
        )
        self.assertEqual(scene_lyrics(lyric_lines(), 15), ["", "", ""])
        long = [{"start": 0.0, "end": 2.0, "text": "word " * 60}]
        self.assertLessEqual(len(scene_lyrics(long, 0)[0]), 120)

    def test_real_song_is_converted_and_its_loud_part_found(self) -> None:
        """ffmpeg converts a song to MP3 and finds where its loud stretch begins."""
        ffmpeg = shutil.which(settings.FFMPEG_PATH)
        if ffmpeg is None:
            self.skipTest("ffmpeg is not installed.")
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "download"
            source.write_bytes(tone_wav(ffmpeg, [(8, 0.05), (16, 1.0), (6, 0.05)]))
            target = Path(directory) / "song.mp3"
            songs = SongProcessor(ffmpeg, 60)
            songs.to_mp3(source, target)
            self.assertGreater(target.stat().st_size, 0)
            self.assertAlmostEqual(songs.chorus_start(target, 15), 8.0, delta=1.0)
            with self.assertRaises(DomainError):
                songs.to_mp3(Path(directory) / "missing", target)


class SoundtrackAndLyricsJobTests(VideoStudioSetup):
    """The PC only downloads and transcribes; the server converts, measures and matches."""

    def setUp(self) -> None:
        """Skip without ffmpeg, which the server needs for every soundtrack."""
        super().setUp()
        self.ffmpeg = shutil.which(settings.FFMPEG_PATH)
        if self.ffmpeg is None:
            self.skipTest("ffmpeg is not installed.")

    def finish_soundtrack(self) -> VideoJob:
        """Queue, claim and complete a soundtrack download with a raw WAV."""
        VideoJob.objects.all().delete()
        self.jobs.request_soundtrack(self.user, self.project.pk)
        job = self.jobs.claim()
        body = tone_wav(str(self.ffmpeg), [(6, 0.05), (16, 1.0), (4, 0.05)])
        return self.jobs.complete(job.pk, worker_file(body, "Song title.webm"), "yt-dlp")

    def test_soundtrack_becomes_an_mp3_and_lyrics_find_the_chorus(self) -> None:
        """The server stores an MP3 upload, asks for the lyrics and then finds the loud part."""
        soundtrack = self.finish_soundtrack()
        self.assertEqual(soundtrack.upload.filename, "Song title.mp3")
        self.assertTrue(soundtrack.upload.file_path.endswith(".mp3"))
        lyrics_job = self.jobs.claim()
        self.assertEqual(lyrics_job.kind, JobKind.LYRICS)
        self.assertEqual(lyrics_job.upload_id, soundtrack.upload_id)
        self.assertTrue(self.jobs.lyrics_audio(lyrics_job.pk).is_file())
        body = json.dumps({"lines": lyric_lines()}).encode()
        done = self.jobs.complete(lyrics_job.pk, worker_file(body, "lyrics.json"), "whisper")
        self.assertEqual(done.lyrics[0]["text"], "Lights go down")
        self.assertAlmostEqual(done.start_seconds, 6.0, delta=1.0)
        self.assertEqual(VideoJobs.song_of(self.project, soundtrack.upload_id), done)

    def test_invalid_lyrics_are_refused(self) -> None:
        """A transcript that is not the lyrics contract keeps the job running."""
        self.finish_soundtrack()
        lyrics_job = self.jobs.claim()
        for body in (b"not json", b'{"lines": [{"start": -1, "end": 1, "text": "x"}]}'):
            with self.subTest(body=body), self.assertRaises(DomainError):
                self.jobs.complete(lyrics_job.pk, worker_file(body, "lyrics.json"), "whisper")
        lyrics_job.refresh_from_db()
        self.assertEqual(lyrics_job.status, JobStatus.RUNNING)

    def test_matching_puts_lyrics_on_scenes_and_queues_clips(self) -> None:
        """Scene texts become the sung lines and every scene gets a new clip job."""
        template = VideoTemplates(TemplateGenerator(template_copy()), self.jobs).create(
            self.user, self.project.pk, TemplateSource.validated("en", None, None, None, None)
        )
        VideoJob.objects.all().delete()
        VideoJob.objects.create(
            project=self.project,
            kind=JobKind.LYRICS,
            upload=self.upload,
            status=JobStatus.READY,
            lyrics=lyric_lines(),
        )
        prompts = LyricScenePrompts(prompts=["Dim stage", "Running in rain", "Face close-up"])
        generator = TemplateGenerator(prompts)
        jobs = LyricsMatcher(generator, self.jobs).match(
            self.user, self.project.pk, template.pk, self.upload.pk, 0.0
        )
        template.refresh_from_db()
        scenes = template.data["scenes"]
        self.assertEqual(scenes[1]["text"], "We run through the rain")
        self.assertEqual(scenes[2]["visualPrompt"], "Face close-up")
        self.assertEqual(template.data["audio"]["startSeconds"], 0.0)
        self.assertEqual([job.prompt for job in jobs], prompts.prompts)
        self.assertIn("We run through the rain", json.dumps(generator.calls[0][0]))
        with self.assertRaises(DomainError):
            LyricsMatcher(generator, self.jobs).match(
                self.user, self.project.pk, template.pk, self.upload.pk, 40.0
            )


class SongPreparationTests(VideoStudioSetup):
    """Songs are prepared when the project is created and shape every new template."""

    def test_uploaded_audio_goes_straight_to_lyrics_once(self) -> None:
        """A project with uploaded audio needs no download, only a transcript."""
        project = Project.objects.create(
            owner=self.user, title="Upload", artist="Artist", upload=self.upload
        )
        job = VideoJobs.prepare_song(project)
        self.assertEqual((job.kind, job.upload_id), (JobKind.LYRICS, self.upload.pk))
        self.assertIsNone(VideoJobs.prepare_song(project))

    def test_a_downloaded_song_without_lyrics_gets_a_lyrics_job(self) -> None:
        """Songs downloaded before lyrics existed are transcribed on the next template."""
        VideoJob.objects.all().delete()
        VideoJob.objects.create(
            project=self.project,
            kind=JobKind.SOUNDTRACK,
            status=JobStatus.READY,
            upload=self.upload,
        )
        job = VideoJobs.prepare_song(self.project)
        self.assertEqual((job.kind, job.upload_id), (JobKind.LYRICS, self.upload.pk))

    def test_templates_use_the_idea_and_the_chorus_lyrics_and_queue_clips(self) -> None:
        """The model sees the lines sung in each scene; all three clips are queued."""
        VideoJob.objects.create(
            project=self.project,
            kind=JobKind.LYRICS,
            upload=self.upload,
            status=JobStatus.READY,
            lyrics=lyric_lines(),
            start_seconds=0.0,
        )
        generator = TemplateGenerator(template_copy())
        template = VideoTemplates(generator, self.jobs).create(
            self.user, self.project.pk, TemplateSource.validated("en", None, None, None, None)
        )
        song = generator.calls[0][0]["song"]
        self.assertEqual(song["lyricsByScene"][1]["sung"], "We run through the rain")
        self.assertEqual(template.data["audio"]["uploadId"], str(self.upload.pk))
        clips = VideoJob.objects.filter(template=template, kind=JobKind.CLIP)
        self.assertEqual(sorted(clips.values_list("scene", flat=True)), [0, 1, 2])

    def test_templates_without_lyrics_have_no_song(self) -> None:
        """Before the transcript is ready the template is built from the idea alone."""
        generator = TemplateGenerator(template_copy())
        template = VideoTemplates(generator, self.jobs).create(
            self.user, self.project.pk, TemplateSource.validated("en", None, None, None, None)
        )
        self.assertIsNone(generator.calls[0][0]["song"])
        self.assertNotIn("audio", template.data)
