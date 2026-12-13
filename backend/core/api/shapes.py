from enum import Enum


class Leaf(Enum):
    VALUE = "scalar"


type Shape = Leaf | dict[str, Shape] | list[Shape]
LEAF = Leaf.VALUE


def fields(names: str) -> dict[str, Shape]:
    """Construct an allowlist for scalar fields with the shared leaf marker."""
    return dict.fromkeys(names.split(), LEAF)


PROVENANCE = fields(
    "provider endpoint sourceUrl retrievedAt providerObservedAt snapshotId "
    "isCached isStale missingFields"
)


VIDEO = fields(
    "providerVideoId creatorId url coverUrl caption publishedAt views likes comments shares"
) | {"provenance": PROVENANCE}


PROFILE = fields(
    "providerId handle displayName bio profileUrl followerCount followingCount likeCount "
    "verified avatarUrl"
) | {"provenance": PROVENANCE}


PARTIAL_ERROR = fields("code message handle query")


RESEARCH_VIDEO = (
    VIDEO
    | fields("matchedQueries evidenceIds evidenceAlias ageDays researchScore erView")
    | {
        "scoreBreakdown": fields(
            "keywordCoverage matchedKeywords freshness relativeLogViews formula"
        )
    }
)


RESEARCH_IDEA = fields(
    "id title proposal hook score scoreVersion evidenceIds sampleSize knownCreatorCount "
    "medianEr validErSampleSize warnings"
) | {"referenceVideos": [RESEARCH_VIDEO]}


RESEARCH_DATA = fields(
    "windowStart windowEnd sourceTimeFilter scoreFormula scope assumptions llmOutputValidated "
    "parentResearchRunId"
) | {
    "ideas": [RESEARCH_IDEA],
    "videos": [RESEARCH_VIDEO],
    "stats": fields(
        "returnedRecords duplicateRecords excludedUnknownDate excludedOutsideWindow "
        "eligibleUniqueVideos sampleSize llmSampleSize knownCreatorCount unknownCreatorCount"
    ),
    "queryResults": [fields("query status returnedCount") | {"provenance": PROVENANCE}],
    "partialErrors": [PARTIAL_ERROR],
}


TEMPLATE_DATA = fields(
    "name durationSeconds width height language caption referenceSampleSize "
    "referenceScope assumptions"
) | {
    "scenes": [fields("startSecond endSecond text direction visualPrompt")],
    "reference": VIDEO,
    "audio": fields("uploadId startSeconds"),
    "campaignPost": fields("runId revision scriptId date task"),
    "inspiration": fields(
        "researchRunId ideaId title proposal hook evidenceIds days generationMode"
    ),
}


RENDER_CONFIG = fields(
    "texts palette startSeconds durationSeconds width height fps trackTitle artist"
) | {"clipIds": [LEAF]}


JSON_SHAPES = {
    ("CreatorMatch", "scoreBreakdown"): fields(
        "keywordCoverage matchedKeywords keywords erComponent formula "
        "topicComponent activeWeeks reachComponent consistency contactSignal"
    ),
    ("SearchRun", "partialErrors"): PARTIAL_ERROR,
    ("IdeaResearchRun", "data"): RESEARCH_DATA,
    ("VideoTemplate", "data"): TEMPLATE_DATA,
    ("VideoRender", "config"): RENDER_CONFIG,
}


SOURCE_SHAPES = {
    "SEARCH": {"creators": [PROFILE]},
    "PROFILE": PROFILE,
    "VIDEOS": {"videos": [VIDEO]},
    "REFERENCES": {"videos": [VIDEO]},
    "AUDIENCE": fields("creatorId measurementWindow coverage completeness verification")
    | {"countries": [fields("countryCode share")]},
    "RESEARCH": {"videos": [VIDEO]},
    "TRENDING": {"videos": [VIDEO]},
}
