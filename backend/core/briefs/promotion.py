"""Campaign goals shared by brief generation and the tools that use a brief."""

from enum import StrEnum


class Promotion(StrEnum):
    """The subject of a campaign, independent of the platform hosting it."""

    TRACK = "track"
    BLOG = "blog"
    NEWS = "news"
    EDUCATION = "education"
    OTHER = "other"

    def guidance(self) -> str:
        """State the audience promise, next action and outcome for this subject."""
        return GUIDANCE[self]


GUIDANCE = {
    Promotion.TRACK: (
        "Promote the song. Connect artist and genre evidence to a visual change fans can "
        "repeat using the sound. Give viewers a reason to listen again or use the sound. "
        "Measure saves, sound uses or listening clicks."
    ),
    Promotion.BLOG: (
        "Grow the creator's following. Build a recurring series around their point of view "
        "and one audience need. Show a personal moment, invite a comment, then answer it "
        "in the next post. Give a specific reason to follow. Compare follows per profile visit."
    ),
    Promotion.NEWS: (
        "Earn returning viewers with timely, attributed updates. Lead with the question "
        "that matters locally, show a dated source, separate verified facts from unknowns "
        "and schedule a follow-up when confirmed. A title alone verifies no event. Require "
        "verification before publication. Avoid speculation, invented dates, clickbait and "
        "stale paid boosts. Invite viewers to check the source and follow for updates."
    ),
    Promotion.EDUCATION: (
        "Teach one practical skill. Open on the result, demonstrate one step and invite "
        "viewers to try it. Turn a common mistake into the next lesson. Measure saves "
        "and returns for the next lesson."
    ),
    Promotion.OTHER: (
        "Use the specific niche and audience need in the supplied details. Demonstrate "
        "one concrete benefit, then invite a relevant action such as a visit, share or "
        "follow. Compare two demonstrations by that action."
    ),
}
