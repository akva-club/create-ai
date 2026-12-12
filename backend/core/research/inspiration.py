"""Saved ideas and evidence pinned to templates and campaign scripts."""

from dataclasses import dataclass

from backend.core.common.types import Identifier, JsonObject
from backend.core.common.validation import identifier, invalid
from backend.core.projects.models import Project
from backend.core.research.models import IdeaResearchRun
from backend.core.research.runs import GenerationMode


@dataclass(frozen=True)
class Inspiration:
    """The idea fields a template keeps, with the run and window they came from."""

    research_run_id: str
    idea_id: str
    title: str
    proposal: str
    hook: str
    evidence_ids: list[str]
    days: int
    generation_mode: str

    @classmethod
    def from_saved(cls, run: IdeaResearchRun, idea: JsonObject) -> "Inspiration":
        """Extract a validated source identity from the selected research run."""
        ids = idea.get("evidenceIds")
        if (
            not isinstance(ids, list)
            or not all(isinstance(value, str) for value in ids)
            or any(
                not isinstance(idea.get(key), str) or not idea[key].strip()
                for key in ("id", "title", "proposal", "hook")
            )
        ):
            invalid("Invalid saved research idea.")
        return cls(
            research_run_id=str(run.pk),
            idea_id=idea["id"],
            title=idea["title"],
            proposal=idea["proposal"],
            hook=idea["hook"],
            evidence_ids=list(ids),
            days=run.days,
            generation_mode=run.generation_mode,
        )

    def payload(self) -> JsonObject:
        """Return the ``inspiration`` object of template data."""
        return {
            "researchRunId": self.research_run_id,
            "ideaId": self.idea_id,
            "title": self.title,
            "proposal": self.proposal,
            "hook": self.hook,
            "evidenceIds": list(self.evidence_ids),
            "days": self.days,
            "generationMode": self.generation_mode,
        }


def pinned_inspiration(project: Project, research_run_id: Identifier, idea_id: str) -> Inspiration:
    """Read a generated idea of a project's research run; no provider or model calls.

    Raises VALIDATION_ERROR when the run belongs to another project, has no
    generated ideas, or lacks ``idea_id``.
    """
    run = IdeaResearchRun.objects.filter(
        pk=identifier(research_run_id),
        project=project,
        generation_mode=GenerationMode.OLLAMA,
    ).first()
    if run is None:
        invalid("A research run with generated ideas from this project is required.")
    idea = next((idea for idea in run.result["ideas"] if idea["id"] == idea_id), None)
    if idea is None:
        invalid("The idea is absent from this research run.")
    return Inspiration.from_saved(run, idea)
