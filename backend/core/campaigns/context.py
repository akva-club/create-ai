import re
from copy import deepcopy
from dataclasses import dataclass

from pydantic import JsonValue, ValidationError

from backend.core.briefs.models import BriefRevision
from backend.core.campaigns.contracts import (
    ContextBundle,
    EvidenceSnapshot,
    SelectedCreator,
)
from backend.core.campaigns.performance import project_learning
from backend.core.campaigns.planning import PlanOptions
from backend.core.common.types import Identifier
from backend.core.common.validation import identifier, invalid
from backend.core.creators.budget import allocation, funded_categories, latest_budget
from backend.core.creators.matches import SearchStatus
from backend.core.creators.models import DataSnapshot, SearchRun
from backend.core.errors import DomainError
from backend.core.marketing.contracts import Strategy
from backend.core.marketing.evidence import TrendEvidence
from backend.core.marketing.models import MarketingPlan
from backend.core.projects.models import Project
from backend.core.research.contracts import MAX_IDEAS, MAX_VIDEOS_PER_IDEA
from backend.core.research.inspiration import Inspiration
from backend.core.research.models import IdeaResearchRun
from backend.core.research.runs import GenerationMode


def _snapshot_id(provenance: JsonValue) -> str:
    """Require and normalize the identity recorded in snapshot provenance."""
    if not isinstance(provenance, dict) or not provenance.get("snapshotId"):
        invalid("Saved evidence is missing its snapshot ID.")
    return str(identifier(provenance["snapshotId"]))


@dataclass(frozen=True)
class CampaignEvidence:
    """Explicit optional evidence kept separate from the plan's required brief."""

    search: SearchRun | None
    creators: list[SelectedCreator]
    references: list[dict[str, JsonValue]]
    snapshots: list[EvidenceSnapshot]


def retrieve_context(
    project: Project, search_id: Identifier | None = None, options: PlanOptions | None = None
) -> ContextBundle:
    """Freeze the current brief and, when selected, strictly validated saved search evidence."""
    options = options or PlanOptions()
    brief = project.briefs.order_by("-version").first()
    if brief is None:
        invalid("A saved brief from this project is required.")
    data = brief.data
    if (
        not isinstance(data, dict)
        or (
            "actions" in data
            and (
                not isinstance(data["actions"], dict)
                or not isinstance(data["actions"].get("plan"), str)
                or not data["actions"]["plan"].strip()
            )
        )
        or any(
            not isinstance(data.get(key), list)
            or not data[key]
            or any(not isinstance(value, str) or not value.strip() for value in data[key])
            for key in ("keywords", "languages", "targetCountries")
        )
        or any(not isinstance(data.get(key), str) for key in ("genre", "targetRegion", "startDate"))
    ):
        invalid("The saved brief is missing confirmed campaign fields.")
    selected = (
        search_evidence(project, brief, search_id)
        if search_id is not None
        else CampaignEvidence(None, [], [], [])
    )
    search = selected.search
    plan = allocation(latest_budget(project))
    try:
        start = options.start(data["startDate"])
        options = options.model_copy(update={"startDate": start.isoformat()})
        ideas, research_captions = research_ideas(project, brief, options.researchRunId)
        return ContextBundle(
            options=options,
            ideas=ideas,
            research_captions=research_captions,
            marketing=marketing_context(brief),
            trend_examples=TrendEvidence.read(brief).examples(),
            learning=project_learning(project, options.goal),
            project_id=str(project.pk),
            brief_revision_id=str(brief.pk),
            brief_version=brief.version,
            search_run_id=str(search.pk) if search else None,
            track={
                "title": project.title,
                "artist": project.artist,
                "tags": deepcopy(project.tags),
            },
            brief=deepcopy(brief.data),
            spending_focus=funded_categories(plan, data),
            creators=selected.creators if options.collaborations else [],
            references=selected.references,
            snapshots=selected.snapshots,
        )
    except (KeyError, TypeError, ValueError, OverflowError):
        invalid("The saved brief cannot form a campaign context.")


def search_evidence(
    project: Project, brief: BriefRevision, search_id: Identifier
) -> CampaignEvidence:
    """Validate the requested search and bind its shortlisted creators and exact sources."""
    search = (
        SearchRun.objects.select_related("brief")
        .filter(
            pk=identifier(search_id),
            project=project,
        )
        .first()
    )
    if search is None or search.brief.project_id != project.pk:
        invalid("Select a completed search from this project.")
    if search.brief_id != brief.pk:
        invalid("The search belongs to a previous brief; run a new search first.")
    if search.status not in {
        SearchStatus.LIVE,
        SearchStatus.CACHED,
        SearchStatus.MIXED,
        SearchStatus.PARTIAL,
        SearchStatus.EMPTY,
    }:
        raise DomainError("INSUFFICIENT_DATA", "The selected search has no completed result.")
    result = search.result
    if not isinstance(result, dict) or not isinstance(result.get("matches"), list):
        invalid("Invalid saved search result.")
    for key, expected in (
        ("id", str(search.pk)),
        ("briefRevisionId", str(brief.pk)),
        ("briefVersion", brief.version),
    ):
        if key in result and result[key] != expected:
            invalid("Saved search identity does not match its project and brief.")
    matches = {}
    for match in result["matches"]:
        if not isinstance(match, dict) or "creatorId" not in match:
            invalid("Invalid saved creator match.")
        creator_id = str(identifier(match["creatorId"]))
        if creator_id in matches:
            invalid("Duplicate creator in saved search.")
        matches[creator_id] = match
    selected = [
        item
        for item in project.shortlist.filter(included=True)
        .select_related("creator")
        .order_by(
            "created_at",
            "id",
        )
        if str(item.creator_id) in matches
    ]
    if len(selected) > 3:
        invalid("Shortlist exceeds the supported number of creators.")
    selected_creators = {str(item.creator_id): item.creator for item in selected}

    # Each source ID gets the exact creator/kind expected by its position in the saved DTO.
    expected_sources = {}

    def source(source_id: Identifier, kind: str, creator_id: str | None = None) -> str:
        """Register one evidence identity and reject conflicting creator or kind bindings."""
        source_id = str(identifier(source_id))
        expected = (kind, creator_id)
        if source_id in expected_sources and expected_sources[source_id] != expected:
            invalid("Conflicting saved evidence bindings.")
        expected_sources[source_id] = expected
        return source_id

    references = result.get("references", [])
    if not isinstance(references, list):
        invalid("Invalid saved references.")
    for reference in references:
        if not isinstance(reference, dict):
            invalid("Invalid saved reference.")
        source(_snapshot_id(reference.get("provenance")), "REFERENCES")

    from_videos = result.get("discovery") is not None
    search_source = source(
        _snapshot_id(result.get("provenance")), "REFERENCES" if from_videos else "SEARCH"
    )
    video_authors: dict[str, dict[str, str]] = {}
    creators = []
    for item in selected:
        creator_id = str(item.creator_id)
        match = matches[creator_id]
        profile = match.get("profile", {})
        if not isinstance(profile, dict) or profile.get("providerId") != item.creator.provider_id:
            invalid("Creator identity differs from the selected search.")
        handle = profile.get("handle", "")
        if not isinstance(handle, str):
            invalid("The saved creator handle is invalid.")
        handle = handle.lstrip("@")
        if not re.fullmatch(r"[\w.]{1,200}", handle, flags=re.ASCII):
            invalid("The saved creator handle is invalid.")
        discovery_source = search_source
        if from_videos:
            origin = match.get("sourceVideoId")
            reference = next(
                (v for v in references if v.get("providerVideoId") == origin),
                None,
            )
            if (
                not origin
                or not reference
                or reference.get("creatorId") != item.creator.provider_id
            ):
                invalid("The selected creator does not own the discovery video.")
            discovery_source = source(_snapshot_id(reference.get("provenance")), "REFERENCES")
            video_authors.setdefault(discovery_source, {})[origin] = item.creator.provider_id
        ids = [
            discovery_source,
            source(_snapshot_id(profile.get("provenance")), "PROFILE", creator_id),
        ]
        if match.get("videoProvenance") is not None:
            ids.append(source(_snapshot_id(match["videoProvenance"]), "VIDEOS", creator_id))
        if not isinstance(match.get("videos", []), list):
            invalid("Invalid saved creator videos.")
        for video in match.get("videos", []):
            if not isinstance(video, dict):
                invalid("Invalid saved creator video.")
            if video.get("creatorId") not in (None, item.creator.provider_id):
                invalid("Saved video belongs to another creator.")
            if video.get("provenance"):
                ids.append(source(_snapshot_id(video["provenance"]), "VIDEOS", creator_id))
        declared = match.get("evidenceIds", [])
        if not isinstance(declared, list) or not set(declared).issubset(ids):
            invalid("Creator evidence does not belong to its saved search sources.")
        creators.append(
            SelectedCreator(
                creator_id=creator_id,
                handle=handle,
                match=deepcopy(match),
                evidence_ids=list(dict.fromkeys(ids)),
            )
        )
    snapshots = {
        str(s.pk): s
        for s in DataSnapshot.objects.filter(
            project=project,
            pk__in=expected_sources,
        )
    }
    if snapshots.keys() != expected_sources.keys():
        invalid("Evidence is unavailable or belongs to another project.")
    evidence = []
    for snapshot_id, (kind, creator_id) in sorted(expected_sources.items()):
        snapshot = snapshots[snapshot_id]
        actual_creator = str(snapshot.creator_id) if snapshot.creator_id else None
        if snapshot.kind != kind or actual_creator != creator_id:
            invalid("Snapshot kind or creator differs from its selected source.")
        if _snapshot_id(snapshot.provenance) != snapshot_id:
            invalid("Snapshot provenance identity mismatch.")
        if snapshot_id in video_authors:
            authors = {
                v["providerVideoId"]: v.get("creatorId") for v in snapshot.data.get("videos", [])
            }
            if not video_authors[snapshot_id].items() <= authors.items():
                invalid("Discovery video identity differs from its saved source.")
        if kind == "PROFILE" and (
            not isinstance(snapshot.data, dict)
            or snapshot.data.get("providerId")
            not in (
                None,
                selected_creators[creator_id].provider_id,
            )
        ):
            invalid("Profile snapshot provider identity mismatch.")
        evidence.append(
            EvidenceSnapshot(
                snapshot_id=snapshot_id,
                creator_id=creator_id,
                kind=kind,
                endpoint=snapshot.endpoint,
                data=deepcopy(snapshot.data),
                provenance=deepcopy(snapshot.provenance),
            )
        )
    return CampaignEvidence(search, creators, deepcopy(references), evidence)


def marketing_context(brief: BriefRevision) -> dict[str, str] | None:
    """Use only the current saved positioning and organic tests, never outreach or contacts."""
    plan = MarketingPlan.objects.filter(brief=brief).first()
    if plan is None:
        return None
    try:
        strategy = Strategy.model_validate(plan.content)
    except ValidationError as error:
        raise DomainError("INVALID_STORED_DATA", "Invalid saved marketing plan.") from error
    return {
        "positioning": strategy.positioning,
        "participation": strategy.participation,
        "organic": strategy.organic,
        "conversion": strategy.conversion,
    }


def research_ideas(
    project: Project, brief: BriefRevision, run_id: str | None
) -> tuple[list[Inspiration], list[str]]:
    """Bind the selected validated ideas to this brief's sample and project-owned snapshots."""
    if run_id is None:
        return [], []
    run = IdeaResearchRun.objects.filter(
        project=project,
        brief=brief,
        pk=identifier(run_id),
        generation_mode=GenerationMode.OLLAMA,
        status__in=["LIVE", "CACHED", "MIXED", "PARTIAL", "SAVED_DATA"],
    ).first()
    if (
        run is None
        or not isinstance(run.result, dict)
        or run.result.get("llmOutputValidated") is not True
    ):
        invalid("Select completed video research for the current brief.")
    ideas = run.result.get("ideas")
    videos = run.result.get("videos")
    if (
        not isinstance(ideas, list)
        or not 1 <= len(ideas) <= MAX_IDEAS
        or not isinstance(videos, list)
    ):
        invalid("Saved research has no usable ideas.")
    selected: list[Inspiration] = []
    captions: list[str] = []
    for idea in ideas:
        if not isinstance(idea, dict):
            invalid("Invalid saved research idea.")
        pinned = Inspiration.from_saved(run, idea)
        refs = idea.get("referenceVideos")
        if not isinstance(refs, list) or not 1 <= len(refs) <= MAX_VIDEOS_PER_IDEA:
            invalid("Missing research references.")
        sources: list[str] = []
        for video in refs:
            if (
                not isinstance(video, dict)
                or video not in videos
                or not isinstance(video.get("caption"), str)
            ):
                invalid("Research reference is outside the saved sample.")
            ids = video.get("evidenceIds")
            if not isinstance(ids, list) or not ids:
                invalid("Missing video research evidence.")
            sources.extend(str(identifier(i)) for i in ids)
            captions.append(video["caption"])
        ids = list(dict.fromkeys(sources))
        if ids != idea.get("evidenceIds"):
            invalid("Research idea evidence differs from its references.")
        selected.append(pinned)
    expected = {key for idea in selected for key in idea.evidence_ids}
    if DataSnapshot.objects.filter(
        project=project, kind="RESEARCH", pk__in=expected
    ).count() != len(expected):
        invalid("Video research sources are unavailable for this project.")
    return selected, captions
