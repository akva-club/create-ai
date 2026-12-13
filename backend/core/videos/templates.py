"""Model-written video templates adapted from a research idea, a reference video or the brief."""

from dataclasses import dataclass

from backend.core.briefs.models import BriefRevision
from backend.core.common.operations import operation
from backend.core.common.types import Actor, Identifier, JsonObject
from backend.core.common.validation import invalid
from backend.core.integrations.ollama import CopyGenerator
from backend.core.projects.models import Project
from backend.core.projects.services import owned
from backend.core.research.inspiration import Inspiration, pinned_inspiration
from backend.core.videos.contracts import (
    DURATION_SECONDS,
    HEIGHT,
    LANGUAGES,
    MAX_SCENE_CHARS,
    SCENES,
    WIDTH,
    TemplateCopy,
)
from backend.core.videos.jobs import VideoJobs
from backend.core.videos.models import VideoTemplate
from backend.core.videos.references import REFERENCE_SCOPE, ReferenceSample

TEMPLATE_TIMEOUT_SECONDS = 90.0
TEMPLATE_MAX_TOKENS = 1500
GENERATED = "GENERATED"


@dataclass(frozen=True)
class TemplateSource:
    """The base of a template: a research idea, a saved reference video, or neither."""

    language: str
    search_run_id: str | None
    reference_video_id: str | None
    research_run_id: str | None
    idea_id: str | None

    @classmethod
    def validated(
        cls,
        language: object,
        search_run_id: object,
        reference_video_id: object,
        research_run_id: object,
        idea_id: object,
    ) -> "TemplateSource":
        """Validate the language and that at most one complete base is named.

        Raises VALIDATION_ERROR for an unknown language, a half-named base or two bases.
        """
        if not isinstance(language, str) or language not in LANGUAGES:
            invalid(f"The template language must be one of: {', '.join(LANGUAGES)}.")
        values = (search_run_id, reference_video_id, research_run_id, idea_id)
        if any(value is not None and not isinstance(value, str) for value in values):
            invalid("Invalid template base.")
        if (research_run_id is None) != (idea_id is None):
            invalid("A research idea needs both its run and its idea ID.")
        if reference_video_id is None and search_run_id is not None:
            invalid("A reference base needs the reference video ID.")
        if reference_video_id is not None and idea_id is not None:
            invalid("Use either a research idea or a reference video, not both.")
        return cls(
            language=language,
            search_run_id=search_run_id,
            reference_video_id=reference_video_id,
            research_run_id=research_run_id,
            idea_id=idea_id,
        )


class VideoTemplates:
    """Adapt a base into a three-scene template with one model call under the project lock."""

    def __init__(self, generator: CopyGenerator, jobs: VideoJobs) -> None:
        """Bind the generation client and the worker queue reused across template requests."""
        self.generator = generator
        self.jobs = jobs

    def create(self, user: Actor, project_id: Identifier, source: TemplateSource) -> VideoTemplate:
        """Generate and save a template for the latest brief; nothing is saved on failure.

        A link project also gets its soundtrack download queued for the worker.

        Raises VALIDATION_ERROR for a missing brief or base, OPERATION_IN_PROGRESS while
        another project operation runs, and LLM_UNAVAILABLE when generation fails.
        """
        project = owned(user, project_id)
        brief = project.briefs.order_by("-version").first()
        if brief is None:
            invalid("Confirm a brief before creating a video template.")
        inspiration: Inspiration | None = None
        sample: ReferenceSample | None = None
        reference: JsonObject | None = None
        if source.idea_id is not None and source.research_run_id is not None:
            inspiration = pinned_inspiration(project, source.research_run_id, source.idea_id)
        if source.reference_video_id is not None:
            sample = ReferenceSample.of(project, source.search_run_id)
            reference = sample.video(source.reference_video_id)
        context = self.context(project, brief, source.language, inspiration, reference)
        with operation(project):
            result = self.generator.generate(
                context,
                TemplateCopy,
                task="video template",
                timeout_seconds=TEMPLATE_TIMEOUT_SECONDS,
                max_tokens=TEMPLATE_MAX_TOKENS,
            )
            copy = result.copy
            template = VideoTemplate.objects.create(
                project=project,
                brief=brief,
                search=sample.search if sample else None,
                research_id=inspiration.research_run_id if inspiration else None,
                data={
                    "name": copy.name,
                    "durationSeconds": DURATION_SECONDS,
                    "width": WIDTH,
                    "height": HEIGHT,
                    "language": source.language,
                    "scenes": [
                        {
                            "startSecond": start,
                            "endSecond": stop,
                            "text": scene.text,
                            "direction": scene.direction,
                            "visualPrompt": scene.visual_prompt,
                        }
                        for (start, stop, _), scene in zip(SCENES, copy.scenes, strict=True)
                    ],
                    "caption": copy.caption,
                    "reference": reference,
                    "referenceSampleSize": sample.sample_size if sample else 0,
                    "referenceScope": REFERENCE_SCOPE if sample else "",
                    "inspiration": inspiration.payload() if inspiration else None,
                    "assumptions": copy.assumptions,
                },
                generation_mode=GENERATED,
                model=result.model,
            )
            self.jobs.queue_soundtrack(project)
            return template

    @staticmethod
    def context(
        project: Project,
        brief: BriefRevision,
        language: str,
        inspiration: Inspiration | None,
        reference: JsonObject | None,
    ) -> JsonObject:
        """Return the generation context: track, brief, base, format and instructions."""
        data = brief.data
        actions = data.get("actions")
        concept = actions.get("video") if isinstance(actions, dict) else None
        if inspiration is not None:
            base: JsonObject = {
                "kind": "research idea",
                "title": inspiration.title,
                "proposal": inspiration.proposal,
                "hook": inspiration.hook,
            }
        elif reference is not None:
            base = {
                "kind": "reference video caption",
                "caption": reference.get("caption"),
                "views": reference.get("views"),
            }
        else:
            base = {"kind": "own idea from the brief"}
        output_language = LANGUAGES[language]
        return {
            "track": {"title": project.title, "artist": project.artist},
            "brief": {
                "genre": data.get("genre"),
                "description": data.get("freeText"),
                "keywords": data.get("keywords"),
                "videoConcept": concept if isinstance(concept, str) else None,
            },
            "base": base,
            "format": {
                "durationSeconds": DURATION_SECONDS,
                "aspect": "9:16 vertical",
                "scenes": [
                    {"startSecond": start, "endSecond": stop, "job": job}
                    for start, stop, job in SCENES
                ],
            },
            "outputLanguage": output_language,
            "instructions": (
                f"Write a {DURATION_SECONDS}-second vertical video template that promotes the "
                "track. Adapt the base to the brief; never copy a reference caption. "
                f"Write each scene text and the caption in {output_language}; write the name, "
                "directions and assumptions in English. Scene text is short on-screen copy of "
                f"at most {MAX_SCENE_CHARS} characters without hashtags. A direction says what "
                "to show or how to edit that scene. A visual prompt, in English, describes one "
                "continuous vertical shot of about four seconds for a text-to-video model: "
                "subject, action, setting, lighting, camera movement and visual style in one "
                "or two sentences, with no on-screen text, logos or names of real people. "
                "List as assumptions any fact you rely on that the brief does not state."
            ),
        }
