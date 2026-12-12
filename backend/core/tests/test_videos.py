"""Video templates, card rendering and render records."""

import shutil
import subprocess
import tempfile
import uuid
from copy import deepcopy
from pathlib import Path
from typing import cast

from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase
from pydantic import BaseModel

from backend.core.briefs.models import BriefRevision
from backend.core.common.types import JsonObject
from backend.core.creators.models import SearchRun
from backend.core.errors import DomainError
from backend.core.integrations.ollama import GenerationResult
from backend.core.projects.models import Project
from backend.core.tests.test_campaign import BRIEF
from backend.core.uploads.models import Upload
from backend.core.uploads.services import AudioStorage
from backend.core.videos.contracts import SceneCopy, TemplateCopy
from backend.core.videos.models import VideoRender
from backend.core.videos.references import ReferenceSample
from backend.core.videos.rendering import PALETTES, CardRenderer, CardVideo
from backend.core.videos.renders import RenderRequest, VideoRenders, file_url
from backend.core.videos.templates import TemplateSource, VideoTemplates

TEXTS = ["Heard this beat in a dream", "One track, one night city", "What do you fall asleep to?"]


def template_copy() -> TemplateCopy:
    """Return a valid three-scene model output."""
    return TemplateCopy(
        name="Night city",
        scenes=[SceneCopy(text=text, direction="Close-up, slow push in.") for text in TEXTS],
        caption="Night drive soundtrack",
        assumptions=["The artist films at night."],
    )


class TemplateGenerator:
    """Return a fixed template or raise a fixed error, recording every call."""

    def __init__(self, outcome: TemplateCopy | DomainError) -> None:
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


class VideoTemplateTests(VideoStudioSetup):
    """Generate templates from a base and the brief; save nothing on failure."""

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
        template = VideoTemplates(generator).create(self.user, self.project.pk, source)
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
            VideoTemplates(generator).create(self.user, self.project.pk, source)
        self.assertFalse(self.project.video_templates.exists())

    def test_other_users_cannot_create_templates(self) -> None:
        """Another account cannot use the project."""
        other = get_user_model().objects.create_user(username=f"other-{uuid.uuid4()}")
        source = TemplateSource.validated("en", None, None, None, None)
        with self.assertRaises(DomainError):
            VideoTemplates(TemplateGenerator(template_copy())).create(
                other, self.project.pk, source
            )


class VideoRenderTests(VideoStudioSetup):
    """Record renders as READY or FAILED and serve only owned finished files."""

    def setUp(self) -> None:
        """Create a template to render."""
        super().setUp()
        source = TemplateSource.validated("en", None, None, None, None)
        self.template = VideoTemplates(TemplateGenerator(template_copy())).create(
            self.user, self.project.pk, source
        )

    def renders(self, renderer: FileRenderer) -> VideoRenders:
        """Compose renders over the temporary media root."""
        return VideoRenders(renderer, AudioStorage(self.root), self.root)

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
