"""Plan capacity, creative directions and publication dates independently of copy."""

from datetime import date, timedelta
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

type Goal = Literal["Discovery", "Community", "Followers", "Release", "Conversion"]
type Direction = Literal[
    "Organic",
    "Storytelling",
    "Behind the scenes",
    "Community",
    "Participation",
    "Series",
    "Experiment",
    "Conversion",
    "Collaboration",
    "Reference remix",
]
type PostStatus = Literal["Idea", "Planned", "Recorded", "Published"]
type Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=280)]
BATCH_SIZE = 3

# The first positions matter for authors who can only make one or two posts a week.
DIRECTIONS: dict[Goal, tuple[Direction, ...]] = {
    "Discovery": (
        "Organic",
        "Experiment",
        "Participation",
        "Storytelling",
        "Series",
        "Community",
        "Behind the scenes",
    ),
    "Community": (
        "Community",
        "Storytelling",
        "Participation",
        "Behind the scenes",
        "Series",
        "Organic",
        "Experiment",
    ),
    "Followers": (
        "Series",
        "Storytelling",
        "Community",
        "Series",
        "Experiment",
        "Organic",
        "Participation",
    ),
    "Release": (
        "Storytelling",
        "Behind the scenes",
        "Participation",
        "Organic",
        "Experiment",
        "Conversion",
        "Community",
    ),
    "Conversion": (
        "Conversion",
        "Storytelling",
        "Experiment",
        "Community",
        "Organic",
        "Behind the scenes",
        "Conversion",
    ),
}
METRICS: dict[Goal, str] = {
    "Discovery": "Video views",
    "Community": "Comments per view",
    "Followers": "New follows",
    "Release": "Sound uses",
    "Conversion": "Link clicks",
}


class ContractModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)


class PlanOptions(ContractModel):
    """Author preferences for a single frozen plan."""

    goal: Goal = "Release"
    stage: Literal["Starting out", "Growing", "Launching"] = "Launching"
    format: Literal["Flexible", "On camera", "Faceless", "Voiceover", "Animation"] = "Flexible"
    days: Literal[7, 14, 30] = 7
    postsPerWeek: int = Field(default=3, ge=1, le=7)
    minutesPerPost: int = Field(default=30, ge=5, le=240)
    resources: str = Field(default="", max_length=300)
    researchRunId: str | None = None
    collaborations: bool = True
    startDate: str | None = None

    @property
    def offsets(self) -> list[int]:
        """Spread posts over full weeks and include only in-range days of a short final week."""
        days = {i * 7 // self.postsPerWeek for i in range(self.postsPerWeek)}
        return [day for day in range(self.days) if day % 7 in days]

    def start(self, brief_date: str) -> date:
        """Check calendar syntax and that all days fit the supported date range."""
        raw = self.startDate if self.startDate is not None else brief_date
        start = date.fromisoformat(raw)
        if start.isoformat() != raw or (date.max - start).days < self.days - 1:
            raise ValueError("Invalid calendar range.")
        return start


class Slot(ContractModel):
    """The application owns the schedule, workload and eligible assignments."""

    offset: int
    direction: Direction
    creator: str | None
    metric: str
    researchIndex: int | None


def schedule(options: PlanOptions, creators: list[str], ideas: int) -> list[Slot]:
    """Rotate goal-specific formats and reserve at most one collaboration per week."""
    directions = DIRECTIONS[options.goal]
    slots = []
    offsets = options.offsets
    for index, offset in enumerate(offsets):
        week, position = divmod(index, options.postsPerWeek)
        direction = directions[index % len(directions)]
        creator = None
        idea = index % ideas if ideas else None
        if ideas and position == 1:
            direction = "Reference remix"
        if creators and week < len(creators) and position == options.postsPerWeek - 1:
            direction = "Collaboration"
            creator = creators[week]
        slots.append(
            Slot(
                offset=offset,
                direction=direction,
                creator=creator,
                metric=METRICS[options.goal],
                researchIndex=idea,
            )
        )
    return slots


def calendar_date(start: date, offset: int) -> str:
    """Format the persisted UTC calendar label for one day."""
    return (start + timedelta(days=offset)).isoformat()
