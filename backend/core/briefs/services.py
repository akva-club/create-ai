from datetime import date

from django.db import transaction
from pydantic import ValidationError

from backend.core.briefs.contracts import BriefData
from backend.core.briefs.countries import valid_country_code
from backend.core.briefs.models import BriefRevision
from backend.core.briefs.proposals import ReleaseBrief
from backend.core.common.types import Actor, Identifier, JsonObject
from backend.core.common.validation import clean_list, integer, invalid
from backend.core.creators.budget import allocation, enforce_budget, latest_budget
from backend.core.creators.contracts import Allocation
from backend.core.errors import DomainError
from backend.core.projects.models import Project
from backend.core.projects.services import owned


def validate_brief(data: JsonObject) -> BriefData:
    """Validate and normalize structured brief fields without performing I/O."""
    data = dict(data)
    for key in ("freeText", "genre", "targetRegion", "startDate"):
        if not isinstance(data.get(key), str):
            invalid()
    data["genre"] = data["genre"].strip()
    data["keywords"] = clean_list(data.get("keywords"), 20)
    data["languages"] = clean_list(data.get("languages"), 100)
    data["targetCountries"] = clean_list(data.get("targetCountries"), 249)
    if any(not valid_country_code(c) for c in data["targetCountries"]):
        invalid("Countries must use uppercase ISO alpha-2 codes.")
    if not data["genre"] or not any(data[k] for k in ("keywords", "languages", "targetCountries")):
        invalid(
            "A topic or genre and at least one keyword, language, or target country are required."
        )
    integer(data.get("budgetMinor"))
    integer(data.get("reserveBps"), 10000)
    try:
        if date.fromisoformat(data["startDate"]).isoformat() != data["startDate"]:
            invalid()
    except ValueError:
        invalid("The date must use YYYY-MM-DD.")
    return data


@transaction.atomic
def save_brief(
    user: Actor, project_id: Identifier, data: BriefData, *, previous_id: str | None = None
) -> BriefRevision:
    """Lock the project and append a validated brief revision within the current budget."""
    project = owned(user, project_id, lock=True)
    return append_brief(project, data, allocation(latest_budget(project)), previous_id=previous_id)


def append_brief(
    project: Project, data: BriefData, plan: Allocation | None, *, previous_id: str | None = None
) -> BriefRevision:
    """Append within the caller's project lock, enforcing the proposed campaign allocation."""
    data = validate_brief(data)
    latest = project.briefs.first()
    if previous_id is not None and (latest is None or str(latest.pk) != previous_id):
        raise DomainError("STALE_BRIEF", "The brief changed. Reload the release before editing.")
    if latest and "promotion" in latest.data:
        data["promotion"] = latest.data["promotion"]
    if latest and "actions" in latest.data and "actions" not in data:
        # A structured GraphQL edit keeps the recommendations attached to this release.
        data["actions"] = latest.data["actions"]
    if latest and latest.data.get("estimate"):
        if any(
            data[key] != latest.data[key]
            for key in ("budgetMinor", "reserveBps", "targetCountries")
        ):
            data["estimate"] = None
        else:
            data.setdefault("estimate", latest.data["estimate"])
    if "actions" in data:
        try:
            ReleaseBrief.model_validate(data)
        except ValidationError as error:
            raise DomainError("VALIDATION_ERROR", "Invalid release brief.") from error
    brief = BriefRevision(project=project, version=latest.version + 1 if latest else 1, data=data)
    enforce_budget(brief, list(project.shortlist.all()), plan)
    brief.save(force_insert=True)
    return brief
