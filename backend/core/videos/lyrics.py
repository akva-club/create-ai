"""Match a template to the song: scene texts from the sung lines, clips that show them."""

import math

from backend.core.common.operations import operation
from backend.core.common.types import Actor, Identifier, JsonObject
from backend.core.common.validation import identifier, invalid
from backend.core.integrations.ollama import CopyGenerator
from backend.core.projects.services import owned
from backend.core.videos.contracts import (
    DURATION_SECONDS,
    MAX_SCENE_CHARS,
    SCENES,
    LyricScenePrompts,
)
from backend.core.videos.jobs import VideoJobs
from backend.core.videos.models import VideoJob, VideoTemplate

PROMPTS_TIMEOUT_SECONDS = 60.0
PROMPTS_MAX_TOKENS = 1200


def scene_lyrics(lines: list[JsonObject], start_seconds: float) -> list[str]:
    """Return the lyrics sung during each scene window when the clip starts at ``start_seconds``.

    A line belongs to every scene it overlaps. Text longer than a scene allows is cut at
    a word boundary.
    """
    texts = []
    for scene_start, scene_end, _ in SCENES:
        begin, end = start_seconds + scene_start, start_seconds + scene_end
        sung = [str(line["text"]) for line in lines if line["start"] < end and line["end"] > begin]
        text = " / ".join(sung)
        if len(text) > MAX_SCENE_CHARS:
            text = text[: MAX_SCENE_CHARS - 1].rsplit(" ", 1)[0].rstrip(" /") + "..."
        texts.append(text)
    return texts


class LyricsMatcher:
    """Rewrite a template around the song's lyrics with one model call, then queue clips."""

    def __init__(self, generator: CopyGenerator, jobs: VideoJobs) -> None:
        """Bind the prompt-writing model client and the worker queue."""
        self.generator = generator
        self.jobs = jobs

    def match(
        self,
        user: Actor,
        project_id: Identifier,
        template_id: Identifier,
        upload_id: Identifier,
        start_seconds: float,
    ) -> list[VideoJob]:
        """Put the lyrics of the chosen 15 seconds on the scenes and queue matching clips.

        The model writes one visual prompt per scene that shows what is sung there. Raises
        VALIDATION_ERROR for a foreign template, lyrics that are not ready or a stretch
        without singing, OPERATION_IN_PROGRESS while another project operation runs, and
        LLM_UNAVAILABLE when generation fails.
        """
        project = owned(user, project_id)
        if not math.isfinite(start_seconds) or start_seconds < 0:
            invalid("The start must be 0 or more seconds.")
        template = VideoTemplate.objects.filter(pk=identifier(template_id), project=project).first()
        if template is None:
            invalid("The video template is unavailable.")
        texts = scene_lyrics(self.jobs.lyrics_of(project, upload_id), start_seconds)
        if not any(texts):
            invalid(f"Nothing is sung in these {DURATION_SECONDS} seconds; pick another start.")
        context = self.context(template, texts)
        with operation(project):
            result = self.generator.generate(
                context,
                LyricScenePrompts,
                task="lyric visual prompts",
                timeout_seconds=PROMPTS_TIMEOUT_SECONDS,
                max_tokens=PROMPTS_MAX_TOKENS,
            )
            prompts = [" ".join(prompt.split()) for prompt in result.copy.prompts]
            return self.jobs.rewrite_scenes(
                project,
                template.pk,
                prompts,
                list(range(len(SCENES))),
                texts=texts,
                audio={"uploadId": str(upload_id), "startSeconds": start_seconds},
            )

    @staticmethod
    def context(template: VideoTemplate, texts: list[str]) -> JsonObject:
        """Return the generation context: the template idea and the lyrics of each scene."""
        data = template.data
        return {
            "template": {"name": data.get("name"), "caption": data.get("caption")},
            "scenes": [
                {
                    "seconds": f"{start}-{end}",
                    "lyrics": text or "(instrumental)",
                    "direction": scene.get("direction"),
                    "currentVisualPrompt": scene.get("visualPrompt"),
                }
                for (start, end, _), text, scene in zip(SCENES, texts, data["scenes"], strict=True)
            ],
            "instructions": (
                "Write one English visual prompt per scene for a text-to-video model. Each "
                "prompt shows what the lyrics of that scene say, literally or as a clear "
                "metaphor, and keeps the scenes one consistent visual style and subject. "
                "Describe one continuous vertical shot of about four seconds: subject, action, "
                "setting, lighting, camera movement and visual style in one paragraph. No text, "
                "letters, logos, brands or real people's names. For an instrumental scene, "
                "continue the mood of the neighbouring scenes."
            ),
        }
