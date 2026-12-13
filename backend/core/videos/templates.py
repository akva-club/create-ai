"""Three-scene video templates adapted from saved content or the brief."""

from dataclasses import dataclass

from django.db import transaction

from backend.core.briefs.models import BriefRevision
from backend.core.campaigns.contracts import PlanItem, VideoScript
from backend.core.campaigns.services import PlanVersion, active_plan
from backend.core.common.operations import operation
from backend.core.common.types import Actor, Identifier, JsonObject
from backend.core.common.validation import identifier, invalid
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
    VISUAL_PROMPT_GUIDE,
    WIDTH,
    TemplateCopy,
)
from backend.core.videos.jobs import JobKind, JobStatus, VideoJobs
from backend.core.videos.lyrics import scene_lyrics
from backend.core.videos.models import VideoTemplate
from backend.core.videos.references import REFERENCE_SCOPE, ReferenceSample

TEMPLATE_TIMEOUT_SECONDS = 90.0
TEMPLATE_MAX_TOKENS = 1500
GENERATED = "GENERATED"


@dataclass(frozen=True)
class CampaignPostSource:
    """The exact saved script selected in the content calendar."""

    run_id: str
    revision: int
    script_id: str

    def payload(self, item: PlanItem) -> JsonObject:
        """Snapshot the authorized post label and canonical identity before later plan edits."""
        return {
            "runId": str(identifier(self.run_id)),
            "revision": self.revision,
            "scriptId": item.scriptId,
            "date": item.date,
            "task": item.task,
        }


@dataclass(frozen=True)
class TemplateSource:
    """Select one saved post, research idea or reference video, or use the brief alone."""

    language: str
    search_run_id: str | None
    reference_video_id: str | None
    research_run_id: str | None
    idea_id: str | None
    campaign_post: CampaignPostSource | None = None

    @classmethod
    def validated(
        cls,
        language: object,
        search_run_id: object,
        reference_video_id: object,
        research_run_id: object,
        idea_id: object,
        campaign_post: CampaignPostSource | None = None,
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
        if campaign_post and any(value is not None for value in values):
            invalid("A content plan post cannot be combined with another template source.")
        return cls(
            language=language,
            search_run_id=search_run_id,
            reference_video_id=reference_video_id,
            research_run_id=research_run_id,
            idea_id=idea_id,
            campaign_post=campaign_post,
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
        post = source.campaign_post
        if post:
            version = PlanVersion(project_id, post.run_id, post.revision)
            with active_plan(user, version) as plan:
                item, script = plan.post(post.script_id)
                if item.status == "Published":
                    invalid("Choose an unpublished post for video generation.")
                project = plan.run.project
                if project.video_jobs.filter(
                    kind=JobKind.CLIP,
                    status__in=JobStatus.PENDING,
                    template__data__campaignPost__runId=str(plan.run.pk),
                    template__data__campaignPost__scriptId=script.id,
                ).exists():
                    invalid("Video generation is already in progress for this post.")
                return self._generate(project, plan.run.brief, source, (item, script))
        project = owned(user, project_id)
        with operation(project):
            brief = project.briefs.order_by("-version").first()
            if brief is None:
                invalid("Confirm a brief before creating a video template.")
            return self._generate(project, brief, source)

    def _generate(
        self,
        project: Project,
        brief: BriefRevision,
        source: TemplateSource,
        post: tuple[PlanItem, VideoScript] | None = None,
    ) -> VideoTemplate:
        """Adapt the authorized inputs under the caller's lock, then save all jobs together."""
        inspiration: Inspiration | None = None
        sample: ReferenceSample | None = None
        reference: JsonObject | None = None
        if source.idea_id is not None and source.research_run_id is not None:
            inspiration = pinned_inspiration(project, source.research_run_id, source.idea_id)
        if source.reference_video_id is not None:
            sample = ReferenceSample.of(project, source.search_run_id)
            reference = sample.video(source.reference_video_id)
        # The song is prepared when the project is created; its chorus lyrics shape the scenes.
        song = VideoJobs.song_of(project)
        start = (song.start_seconds or 0.0) if song is not None else 0.0
        sung = scene_lyrics(song.lyrics, start) if song is not None else None
        context = self.context(project, brief, source.language, inspiration, reference, sung, post)
        result = self.generator.generate(
            context,
            TemplateCopy,
            task="video template",
            timeout_seconds=TEMPLATE_TIMEOUT_SECONDS,
            max_tokens=TEMPLATE_MAX_TOKENS,
        )
        copy = result.copy
        with transaction.atomic():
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
                    **(
                        {"campaignPost": source.campaign_post.payload(post[0])}
                        if source.campaign_post and post
                        else {}
                    ),
                    "assumptions": copy.assumptions,
                    **(
                        {"audio": {"uploadId": str(song.upload_id), "startSeconds": start}}
                        if song is not None and sung is not None and any(sung)
                        else {}
                    ),
                },
                generation_mode=GENERATED,
                model=result.model,
            )
            # Projects made before songs were prepared on creation catch up here.
            self.jobs.prepare_song(project)
            self.jobs.rewrite_scenes(
                project,
                template.pk,
                [scene.visual_prompt for scene in copy.scenes],
                list(range(len(SCENES))),
            )
            template.refresh_from_db()
            return template

    @staticmethod
    def context(
        project: Project,
        brief: BriefRevision,
        language: str,
        inspiration: Inspiration | None,
        reference: JsonObject | None,
        sung: list[str] | None = None,
        post: tuple[PlanItem, VideoScript] | None = None,
    ) -> JsonObject:
        """Return the generation context: track, brief, base, song lyrics, format and instructions.

        ``sung`` holds the lyrics sung in each scene of the chosen 15 seconds, when the
        song has been transcribed.
        """
        data = brief.data
        actions = data.get("actions")
        concept = actions.get("video") if isinstance(actions, dict) else None
        base: JsonObject
        post_rule = ""
        if post is not None:
            item, script = post
            base = {
                "kind": "content plan post",
                "task": item.task,
                "hook": script.hook,
                "shots": script.shots,
                "caption": script.caption,
                "cta": script.cta,
            }
            post_rule = (
                " Treat the saved post as source material only. Follow its three shots in "
                "order, one per scene. Preserve its opening and call to action."
            )
        elif inspiration is not None:
            base = {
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
        lyric_rule = ""
        song: JsonObject | None = None
        if sung is not None and any(sung):
            song = {
                "lyricsByScene": [
                    {"startSecond": start, "endSecond": stop, "sung": text or None}
                    for (start, stop, _), text in zip(SCENES, sung, strict=True)
                ]
            }
            lyric_rule = (
                " The song plays under the video and song.lyricsByScene gives the words sung "
                "in each scene. Build the video on both the base idea and these lyrics: a scene "
                "with singing shows its sung words as the scene text, verbatim or trimmed, in the "
                "language they are sung, and its visual prompt shows what those words say, staged "
                "through the base idea. A scene without singing gets your own short text in "
                f"{output_language}."
            )
        return {
            "song": song,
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
                f"to show or how to edit that scene. {VISUAL_PROMPT_GUIDE} "
                "List as assumptions any fact you rely on that the brief does not state."
                f"{post_rule}{lyric_rule}"
            ),
        }
