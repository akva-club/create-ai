"""The fixed card video format and the model output contract of a video template."""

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


class SceneCopy(BaseModel):
    """On-screen text of one scene and a shooting or editing note for it."""

    text: str = Field(min_length=1, max_length=MAX_SCENE_CHARS)
    direction: str = Field(min_length=1, max_length=240)


class TemplateCopy(BaseModel):
    """Model-written template: a name, three scenes in order, a post caption and assumptions."""

    name: str = Field(min_length=1, max_length=60)
    scenes: list[SceneCopy] = Field(min_length=len(SCENES), max_length=len(SCENES))
    caption: str = Field(min_length=1, max_length=220)
    assumptions: list[str] = Field(max_length=4)
