"""The fixed card video format and the model output contract of a video template."""

from typing import Annotated

from pydantic import BaseModel, Field

DURATION_SECONDS = 15
WIDTH = 1080
HEIGHT = 1920
FPS = 24
MAX_SCENE_CHARS = 120
# Scene windows in seconds and the job of each scene; the editor labels them the same way.
SCENES: tuple[tuple[int, int, str], ...] = (
    (0, 3, "hook: stop the scroll in one short line"),
    (3, 11, "development: deliver the idea of the video"),
    (11, 15, "question: invite comments with a direct question"),
)
LANGUAGES = {"uk": "Ukrainian", "en": "English", "ro": "Romanian"}
MAX_VISUAL_PROMPT_CHARS = 600
# Scene clips from the local video model: LTX-Video needs sides divisible by 32 and
# 8n+1 frames; renders scale them to the card format and loop them to the scene length.
CLIP_WIDTH = 512
CLIP_HEIGHT = 896
CLIP_FRAMES = 97
CLIP_FPS = 24


class SceneCopy(BaseModel):
    """On-screen text of one scene, a shooting note and a prompt for the video model."""

    text: str = Field(min_length=1, max_length=MAX_SCENE_CHARS)
    direction: str = Field(min_length=1, max_length=240)
    visual_prompt: str = Field(min_length=1, max_length=MAX_VISUAL_PROMPT_CHARS)


class TemplateCopy(BaseModel):
    """Model-written template: a name, three scenes in order, a post caption and assumptions."""

    name: str = Field(min_length=1, max_length=60)
    scenes: list[SceneCopy] = Field(min_length=len(SCENES), max_length=len(SCENES))
    caption: str = Field(min_length=1, max_length=220)
    assumptions: list[str] = Field(max_length=4)


MAX_LYRIC_LINES = 600
MAX_LYRIC_CHARS = 200


class LyricLine(BaseModel):
    """One transcribed line of the song with its time span in seconds."""

    start: float = Field(ge=0)
    end: float = Field(ge=0)
    text: str = Field(min_length=1, max_length=MAX_LYRIC_CHARS)


class LyricsResult(BaseModel):
    """What the worker's speech-to-text model heard in the song."""

    lines: list[LyricLine] = Field(max_length=MAX_LYRIC_LINES)


class LyricScenePrompts(BaseModel):
    """Model output: one visual prompt per scene that shows what its lyrics say."""

    prompts: list[Annotated[str, Field(min_length=1, max_length=MAX_VISUAL_PROMPT_CHARS)]] = Field(
        min_length=len(SCENES), max_length=len(SCENES)
    )
