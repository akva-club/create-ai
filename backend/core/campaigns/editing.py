"""Validated edits, safe calendar moves and immutable publication evidence."""

from datetime import date

from backend.core.campaigns.contracts import CampaignResult, PlanItem, ScriptContent, VideoScript
from backend.core.campaigns.performance import publication
from backend.core.campaigns.planning import PostStatus, Text
from backend.core.common.validation import invalid


class PostEdit(ScriptContent):
    """Complete user-authored fields with no editable attribution or metrics."""

    date: str
    task: Text
    status: PostStatus
    locked: bool
    videoUrl: str | None


def replace_post(
    result: CampaignResult,
    item: PlanItem,
    script: VideoScript,
    swap: PlanItem | None = None,
) -> CampaignResult:
    """Replace by stable script identity and keep the calendar in date order."""
    changed = {item.scriptId: item}
    if swap:
        changed[swap.scriptId] = swap
    items = [changed.get(row.scriptId, row) for row in result.planItems]
    scripts = [script if row.id == script.id else row for row in result.videoScripts]
    return result.model_copy(
        update={
            "planItems": sorted(items, key=lambda row: row.dayOffset),
            "videoScripts": scripts,
            "revision": result.revision + 1,
        }
    )


def edit_post(
    result: CampaignResult,
    item: PlanItem,
    script: VideoScript,
    edit: PostEdit,
) -> CampaignResult:
    """Move or swap unlocked posts; a published script may only acquire its video link."""
    try:
        day = date.fromisoformat(edit.date)
        offset = (day - date.fromisoformat(result.options.startDate or "")).days
    except ValueError:
        invalid("Use a valid publication date.")
    if day.isoformat() != edit.date or not 0 <= offset < result.options.days:
        invalid("Choose a date in the saved plan.")
    link = publication(edit.videoUrl).url if edit.videoUrl else None
    if link and edit.status != "Published":
        invalid("Only published posts can have a TikTok URL.")
    if link and any(
        other.scriptId != item.scriptId
        and other.videoUrl
        and other.videoUrl.split("/")[-1] == link.split("/")[-1]
        for other in result.planItems
    ):
        invalid("This TikTok video is already linked to another post.")
    script_fields = edit.model_dump(include=set(ScriptContent.model_fields))
    updated = script.model_copy(update=script_fields)
    changed = offset != item.dayOffset or edit.task != item.task or updated != script
    if item.locked and changed:
        invalid("Unlock the post before editing its content or date.")
    if item.status == "Published" and (
        changed or edit.status != "Published" or (item.videoUrl and link != item.videoUrl)
    ):
        invalid("Published content and its saved attribution cannot be replaced.")
    swap = next((row for row in result.planItems if row.dayOffset == offset and row != item), None)
    if swap:
        if swap.locked or swap.status == "Published":
            invalid("That date belongs to a locked or published post.")
        swap = swap.model_copy(update={"dayOffset": item.dayOffset, "date": item.date})
    return replace_post(
        result,
        item.model_copy(
            update={
                "date": edit.date,
                "dayOffset": offset,
                "task": edit.task,
                "status": edit.status,
                "locked": edit.locked,
                "videoUrl": link,
            }
        ),
        updated,
        swap,
    )
