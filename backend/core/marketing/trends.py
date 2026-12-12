"""Brief-scoped TikTok topic searches and regional feed observations."""

from collections.abc import Callable
from typing import Protocol
from uuid import UUID

from django.db import transaction

from backend.core.common.operations import operation
from backend.core.common.types import Actor
from backend.core.integrations.scrapecreators.snapshots import (
    FetchedSnapshot,
    InvalidCachedSnapshot,
)
from backend.core.marketing.contracts import TopicSearch, TrendSearch
from backend.core.marketing.evidence import InvalidTrend, TrendSample
from backend.core.marketing.models import MarketingTrend
from backend.core.marketing.strategy import current
from backend.core.projects.models import Project
from backend.core.projects.services import owned
from backend.core.research.services import ResearchSource


class TrendSource(ResearchSource, Protocol):
    """Provide one cached or accounted page for the requested discovery mode."""

    def trending_feed(
        self, project: Project, region: str, *, operation_id: UUID
    ) -> FetchedSnapshot:
        """Return a feed through the selected proxy country without a topic or date filter."""
        ...


def find_trends(
    actor: Actor,
    project: Project,
    brief_id: UUID,
    search: TrendSearch,
    source: Callable[[], TrendSource],
) -> None:
    """Fetch once under the project lock and save only if the brief is still current."""
    with operation(project) as operation_id:
        brief = current(project, brief_id)
        try:
            if isinstance(search, TopicSearch):
                fetched = source().research_page(
                    project, search.topic, search.days, refresh=False, operation_id=operation_id
                )
            else:
                fetched = source().trending_feed(project, search.region, operation_id=operation_id)
        except InvalidCachedSnapshot as error:
            raise InvalidTrend() from error
        with transaction.atomic():
            current(owned(actor, project.pk, lock=True), brief_id)
            row = MarketingTrend(
                id=operation_id,
                brief=brief,
                snapshot=fetched.snapshot,
                search=search.model_dump(mode="json"),
                cached=fetched.cached,
                credits=fetched.credits_charged,
            )
            TrendSample.read(row, brief)
            row.save(force_insert=True)
