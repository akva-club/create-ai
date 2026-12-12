"""Model-written research ideas over a sample, validated before they are kept."""

from collections.abc import Sequence
from dataclasses import dataclass, field

from backend.core.briefs.models import BriefRevision
from backend.core.common.types import JsonObject
from backend.core.errors import DomainError
from backend.core.integrations.ollama import CopyGenerator
from backend.core.projects.models import Project
from backend.core.research.contracts import ResearchCopy
from backend.core.research.runs import GenerationMode
from backend.core.research.sampling import ResearchSample
from backend.core.research.validation import IdeaValidator


@dataclass(frozen=True)
class IdeaGeneration:
    """Validated ideas of one model call, or why there are none."""

    mode: str
    ideas: list[JsonObject] = field(default_factory=list)
    model: str = ""
    error: str = ""

    @classmethod
    def failed(cls, error: DomainError) -> "IdeaGeneration":
        """Return a failed generation recording the error code and message."""
        return cls(GenerationMode.FAILED, error=f"{error.code}: {error.message}")

    @property
    def validated(self) -> bool:
        """Return True when the ideas passed model output validation."""
        return self.mode == GenerationMode.OLLAMA


class IdeaWriter:
    """Ask the model for ideas over a sample and keep the ones that pass validation."""

    def __init__(self, generator: CopyGenerator) -> None:
        """Bind the generator reused across research operations."""
        self.generator = generator

    def write(
        self,
        project: Project,
        brief: BriefRevision,
        queries: Sequence[str],
        sample: ResearchSample,
        timeout_seconds: float,
    ) -> IdeaGeneration:
        """Return validated ideas, or a NOT_RUN or FAILED generation; never raises.

        An empty sample or a spent time budget skips the model. A model or validation
        failure is returned, so the caller keeps the paid sample.
        """
        if not sample.videos:
            return IdeaGeneration(
                GenerationMode.NOT_RUN,
                error="INSUFFICIENT_DATA: No videos in the window to research.",
            )
        if timeout_seconds <= 0:
            return IdeaGeneration.failed(
                DomainError("DEADLINE_EXCEEDED", "The research time budget ran out.")
            )
        track: JsonObject = {"title": project.title, "artist": project.artist}
        validator = IdeaValidator(sample, self._confirmed_texts(project, brief, queries))
        try:
            result = self.generator.generate(
                sample.llm_context(track=track, brief=brief.data),
                ResearchCopy,
                task="research",
                timeout_seconds=timeout_seconds,
            )
            ideas = validator.validate(result.copy)
        except DomainError as error:
            return IdeaGeneration.failed(error)
        return IdeaGeneration(GenerationMode.OLLAMA, sample.materialize(ideas), model=result.model)

    @staticmethod
    def _confirmed_texts(
        project: Project, brief: BriefRevision, queries: Sequence[str]
    ) -> list[str]:
        """Return the texts whose names the ideas may use: track, queries and brief."""
        data = brief.data
        return [
            project.title,
            project.artist,
            *queries,
            data["genre"],
            data["freeText"],
            *data["keywords"],
        ]
