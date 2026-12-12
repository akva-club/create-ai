"""Model-written research ideas over a sample, validated before they are kept."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from time import monotonic

from backend.core.briefs.models import BriefRevision
from backend.core.common.types import JsonObject
from backend.core.errors import DomainError
from backend.core.integrations.ollama import CopyGenerator
from backend.core.marketing.contracts import trend_prompt
from backend.core.marketing.evidence import TrendEvidence
from backend.core.projects.models import Project
from backend.core.research.contracts import MAX_IDEAS, ResearchIdeaCopy
from backend.core.research.runs import GenerationMode
from backend.core.research.sampling import ResearchSample
from backend.core.research.validation import IdeaValidator

IDEA_TIMEOUT_SECONDS = 60.0
MIN_IDEA_SECONDS = 20.0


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
    """Ask the model for one idea per call over a sample and keep the valid ones."""

    def __init__(self, generator: CopyGenerator, timer: Callable[[], float] = monotonic) -> None:
        """Bind the generator reused across research operations and the clock of the budget."""
        self.generator = generator
        self.timer = timer

    def write(
        self,
        project: Project,
        brief: BriefRevision,
        queries: Sequence[str],
        sample: ResearchSample,
        budget_seconds: float,
    ) -> IdeaGeneration:
        """Return validated ideas, or a NOT_RUN or FAILED generation; never raises.

        Each idea is one model call of at most ``IDEA_TIMEOUT_SECONDS`` that sees the
        ideas already written; a call starts only while ``budget_seconds`` leaves room
        for it. A failed call stops the series and keeps the earlier ideas. An empty
        sample or a spent budget skips the model, so the caller keeps the paid sample.
        """
        if not sample.videos:
            return IdeaGeneration(
                GenerationMode.NOT_RUN,
                error="INSUFFICIENT_DATA: No videos in the window to research.",
            )
        if budget_seconds <= 0:
            return IdeaGeneration.failed(
                DomainError("DEADLINE_EXCEEDED", "The research time budget ran out.")
            )
        track: JsonObject = {"title": project.title, "artist": project.artist}
        examples = TrendEvidence.read(brief).examples()
        validator = IdeaValidator(sample, self._confirmed_texts(project, brief, queries), examples)
        context = sample.llm_context(track=track, brief=brief.data)
        context.update(trend_prompt(examples))
        started = self.timer()
        kept: list[ResearchIdeaCopy] = []
        model = ""
        failure = DomainError("LLM_UNAVAILABLE", "No generated research idea passed validation.")
        for number in range(1, MAX_IDEAS + 1):
            remaining = budget_seconds - (self.timer() - started)
            if number > 1 and remaining < MIN_IDEA_SECONDS:
                break
            try:
                result = self.generator.generate(
                    {
                        **context,
                        "written": [{"title": idea.title, "hook": idea.hook} for idea in kept],
                        "instructions": f"Write idea {number}, unlike the written ideas.",
                    },
                    ResearchIdeaCopy,
                    task="research",
                    timeout_seconds=min(IDEA_TIMEOUT_SECONDS, remaining),
                )
            except DomainError as error:
                failure = error
                break
            model = result.model
            idea = result.copy
            if not validator.issues(idea) and all(idea.title != item.title for item in kept):
                kept.append(idea)
        if not kept:
            return IdeaGeneration.failed(failure)
        return IdeaGeneration(GenerationMode.OLLAMA, sample.materialize(kept), model=model)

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
