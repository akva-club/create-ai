"""Keyword matching, exact video metrics and the content-v2 and idea-v1 scores."""

from datetime import UTC, datetime, timedelta
from fractions import Fraction

from django.test import SimpleTestCase

from backend.core.common.text import Keywords, normalize_text
from backend.core.common.types import JsonObject
from backend.core.creators.scoring import ContentScorer, CreatorScore
from backend.core.research.scoring import IdeaScorer
from backend.core.videos.metrics import (
    VideoCollection,
    VideoRecord,
    format_timestamp,
    median_counter,
    parse_counter,
    parse_timestamp,
    round_half_up,
)

NOW = datetime(2026, 12, 12, 12, 0, tzinfo=UTC)


def video(
    vid: str,
    *,
    days_ago: float | None = 1.0,
    views: str | None = "1000",
    likes: str | None = "50",
    comments: str | None = "5",
    shares: str | None = "5",
    caption: str = "",
) -> JsonObject:
    """Build a normalized video snapshot published ``days_ago`` before NOW."""
    published = None if days_ago is None else format_timestamp(NOW - timedelta(days=days_ago))
    return {
        "providerVideoId": vid,
        "caption": caption,
        "publishedAt": published,
        "views": views,
        "likes": likes,
        "comments": comments,
        "shares": shares,
    }


class KeywordTests(SimpleTestCase):
    def test_normalize_text(self) -> None:
        """Fold width, case and whitespace."""
        self.assertEqual(normalize_text("  ＩＮＤＩＥ \t Pop\n"), "indie pop")
        self.assertEqual(normalize_text("Straße"), "strasse")
        self.assertEqual(normalize_text("Ｃafé"), "café")

    def test_keywords_are_normalized_and_deduplicated(self) -> None:
        """Drop blanks and keywords that normalize to the same text."""
        keywords = Keywords(["Indie Pop", "indie  pop", " ", "", "CAFÉ"])
        self.assertEqual(keywords.values, ["indie pop", "café"])

    def test_word_boundaries_not_substring(self) -> None:
        """Match whole words only, including non-ASCII words."""
        texts = ["Popular indie-pop #romania vibes", "Morning café playlist"]
        self.assertEqual(Keywords(["pop"]).matched(texts), ["pop"])
        self.assertEqual(Keywords(["popul"]).matched(texts), [])
        self.assertEqual(Keywords(["romania"]).matched(texts), ["romania"])
        self.assertEqual(Keywords(["café"]).matched(texts), ["café"])
        self.assertEqual(Keywords(["caf"]).matched(texts), [])

    def test_phrases_and_literal_metacharacters(self) -> None:
        """Match phrases across whitespace and treat regex metacharacters literally."""
        self.assertEqual(Keywords(["Indie Pop"]).matched(["INDIE    pop night"]), ["indie pop"])
        self.assertEqual(Keywords(["indie pop"]).matched(["indiepop"]), [])
        self.assertEqual(Keywords(["c++"]).matched(["learning c++ today"]), ["c++"])
        self.assertEqual(Keywords(["a.b"]).matched(["axb"]), [])

    def test_coverage(self) -> None:
        """Report matched keywords and their exact share."""
        result = Keywords(["pop", "rock", "Pop", "jazz"]).coverage(["pop and jazz"])
        self.assertEqual(result.keywords, ["pop", "rock", "jazz"])
        self.assertEqual(result.matched, ["pop", "jazz"])
        self.assertEqual(result.coverage, Fraction(2, 3))
        self.assertEqual(Keywords([]).coverage(["anything"]).coverage, 0)


class ValueTests(SimpleTestCase):
    def test_parse_counter(self) -> None:
        """Accept non-negative integers and digit strings only."""
        self.assertEqual(parse_counter("0"), 0)
        self.assertEqual(parse_counter("9007199254740993"), 9007199254740993)
        self.assertEqual(parse_counter(7), 7)
        for bad in [None, True, False, -1, "-3", "1.5", " 5", "", "1e3", 2.0, "٣"]:
            with self.subTest(bad=bad):
                self.assertIsNone(parse_counter(bad))

    def test_parse_and_format_timestamp(self) -> None:
        """Require an offset and format UTC with a Z suffix."""
        expected = datetime(2026, 12, 12, 12, tzinfo=UTC)
        self.assertEqual(parse_timestamp("2026-12-12T12:00:00Z"), expected)
        self.assertEqual(parse_timestamp("2026-12-12T14:00:00+02:00"), expected)
        for bad in [None, "", "2026-12-12T12:00:00", "not a date", 1765540800]:
            with self.subTest(bad=bad):
                self.assertIsNone(parse_timestamp(bad))
        self.assertEqual(format_timestamp(NOW), "2026-12-12T12:00:00Z")

    def test_median_counter(self) -> None:
        """Return exact medians, including .5 for large integers."""
        self.assertIsNone(median_counter([]))
        self.assertEqual(median_counter([3, 1, 2]), "2")
        self.assertEqual(median_counter([1, 2]), "1.5")
        self.assertEqual(median_counter([1, 3]), "2")
        self.assertEqual(median_counter([9007199254740993, 9007199254740994]), "9007199254740993.5")

    def test_round_half_up(self) -> None:
        """Round exact halves away from zero."""
        self.assertEqual(round_half_up(Fraction(1, 4)), 0.3)
        self.assertEqual(round_half_up(2.675, 2), 2.68)
        self.assertEqual(round_half_up(Fraction(185, 3)), 61.7)
        self.assertEqual(round_half_up(0), 0.0)
        self.assertEqual(round_half_up(Fraction(-1, 4)), -0.3)


class VideoMetricsTests(SimpleTestCase):
    def test_engagement_rate(self) -> None:
        """Require every counter and positive views."""
        rate = VideoRecord(video("1", views="100", likes="7", comments="2", shares="1"))
        self.assertEqual(rate.engagement_rate, Fraction(1, 10))
        zero = VideoRecord(video("1", likes="0", comments="0", shares="0"))
        self.assertEqual(zero.engagement_rate, 0)
        self.assertIsNone(VideoRecord(video("1", views="0")).engagement_rate)
        self.assertIsNone(VideoRecord(video("1", shares=None)).engagement_rate)

    def test_unique_keeps_first_and_drops_missing_ids(self) -> None:
        """Keep the first record per ID and drop records without one."""
        rows = [video("1", caption="first"), video("1", caption="dup"), {"caption": "no id"}]
        self.assertEqual([r.caption for r in VideoCollection(rows).unique()], ["first"])

    def test_window_bounds(self) -> None:
        """Include both window edges and count excluded videos."""
        rows = [
            video("edge", days_ago=30),
            video("now", days_ago=0),
            video("old", days_ago=30.0001),
            video("future", days_ago=-0.01),
            video("unknown", days_ago=None),
        ]
        window = VideoCollection(rows).within(NOW, 30)
        self.assertEqual([r.video_id for r in window.videos], ["now", "edge"])
        self.assertEqual(window.excluded_unknown_date, 1)
        self.assertEqual(window.excluded_outside_window, 2)
        with self.assertRaises(ValueError):
            VideoCollection([]).within(datetime(2026, 1, 1), 30)

    def test_insufficient_engagement_sample(self) -> None:
        """Leave the median unknown below the minimum sample."""
        sample = VideoCollection([video("1"), video("2"), video("3", views=None)])
        summary = sample.engagement(3)
        self.assertEqual((summary.sample_size, summary.sufficient), (2, False))
        self.assertIsNone(summary.median_er)
        self.assertEqual(sample.median_views(), "1000")
        self.assertEqual(VideoCollection([]).engagement_dates(), (None, None))


class ContentScorerTests(SimpleTestCase):
    def score(self, **kwargs: object) -> CreatorScore:
        """Score at NOW with the given creator inputs."""
        return ContentScorer().score(now=NOW, **kwargs)

    def test_sample_takes_ten_newest(self) -> None:
        """Use the 10 newest unique videos of the last 30 days."""
        rows = [video(str(i), days_ago=i + 0.5, views=str(i * 10)) for i in range(15)]
        rows.append(video("3", days_ago=0.1))
        sample = ContentScorer().sample(rows, NOW).videos
        self.assertEqual([r.video_id for r in sample], [str(i) for i in range(10)])
        self.assertEqual(sample.engagement(3).sample_size, 9)
        self.assertEqual(sample.median_views(), "45")
        self.assertEqual(
            sample.engagement_dates(),
            (
                format_timestamp(NOW - timedelta(days=9.5)),
                format_timestamp(NOW - timedelta(days=1.5)),
            ),
        )

    def test_formula_and_breakdown(self) -> None:
        """Combine six bounded components, with no collaboration inference from the genre."""
        rows = [video(str(i), caption="indie pop") for i in range(3)]
        dto = self.score(
            bio="Romanian diaspora in London", videos=rows, keywords=["indie pop", "romanian", "x"]
        ).as_dto()
        self.assertEqual(dto["contentFitScore"], 48.8)
        self.assertEqual(dto["scoreVersion"], "content-v2")
        self.assertEqual(dto["medianEr"], 0.06)
        self.assertEqual(dto["sampleSize"], 3)
        self.assertEqual(
            dto["scoreBreakdown"],
            {
                "keywordCoverage": 2 / 3,
                "matchedKeywords": ["indie pop", "romanian"],
                "keywords": ["indie pop", "romanian", "x"],
                "erComponent": 0.6,
                "topicComponent": 2 / 3,
                "activeWeeks": 1,
                "reachComponent": 0.1,
                "consistency": 1.0,
                "contactSignal": False,
                "formula": ContentScorer.FORMULA,
            },
        )
        self.assertEqual(dto["warnings"], ["VIDEO_PAGE_INCOMPLETE", "AUDIENCE_UNVERIFIED"])

    def test_unknown_er_scores_zero(self) -> None:
        """Score an unknown ER as zero and warn about the sample."""
        score = self.score(bio="pop", videos=[video("1")], keywords=["pop"])
        self.assertIsNone(score.median_er)
        self.assertEqual(score.content_fit_score, 41.5)
        self.assertEqual(score.score_breakdown["erComponent"], 0.0)
        self.assertIn("INSUFFICIENT_SAMPLE", score.warnings)

    def test_er_component_capped(self) -> None:
        """Cap the ER component at 1."""
        rows = [video(str(i), views="10", likes="10", comments="0", shares="0") for i in range(3)]
        score = self.score(bio="", videos=rows, keywords=["pop"])
        self.assertEqual((score.median_er, score.content_fit_score), (1.0, 30.0))

    def test_half_up_rounding(self) -> None:
        """Round the final score half up."""
        rows = [video(str(i), views="1200", likes="1", comments="0", shares="0") for i in range(3)]
        self.assertEqual(self.score(bio="", videos=rows, keywords=["x"]).content_fit_score, 16.9)

    def test_keywords_ignore_expired_captions(self) -> None:
        """Exclude old content from topic coverage."""
        rows = [video("old", days_ago=90, caption="Bucharest nights")]
        score = self.score(bio="", videos=rows, keywords=["bucharest"])
        self.assertEqual(score.score_breakdown["matchedKeywords"], [])
        self.assertEqual(score.sample_size, 0)

    def test_large_exact_median_views(self) -> None:
        """Keep large view medians exact."""
        rows = [video("1", views="9007199254740993"), video("2", views="9007199254740994")]
        median = self.score(bio="", videos=rows, keywords=[]).median_views
        self.assertEqual(median, "9007199254740993.5")

    def test_verified_flags_remove_warnings(self) -> None:
        """Omit warnings for a complete page and verified audience."""
        rows = [video(str(i)) for i in range(3)]
        score = self.score(
            bio="", videos=rows, keywords=["x"], audience_verified=True, video_page_complete=True
        )
        self.assertEqual(score.warnings, [])


class IdeaScorerTests(SimpleTestCase):
    def test_components(self) -> None:
        """Clamp freshness and scale views logarithmically."""
        self.assertEqual(IdeaScorer.freshness(0, 7), 1.0)
        self.assertEqual(IdeaScorer.freshness(7, 7), 0.0)
        self.assertEqual(IdeaScorer.freshness(3.5, 7), 0.5)
        self.assertEqual(IdeaScorer.freshness(10, 7), 0.0)
        self.assertEqual(IdeaScorer.relative_log_views(999, 999), 1.0)
        self.assertEqual(IdeaScorer.relative_log_views(None, 999), 0.0)
        self.assertEqual(IdeaScorer.relative_log_views(5, 0), 0.0)
        self.assertAlmostEqual(IdeaScorer.relative_log_views(9, 99), 0.5)

    def test_score_videos(self) -> None:
        """Score each video in input order and require publish dates."""
        rows = [
            video("1", days_ago=0, views="99", caption="indie pop"),
            video("2", days_ago=3.5, views="9", caption="other"),
            video("3", days_ago=7, views=None, caption="folk"),
        ]
        metrics = IdeaScorer().score_videos(rows, ["indie pop", "folk"], NOW, 7)
        self.assertEqual([m["researchScore"] for m in metrics], [75.0, 25.0, 25.0])
        breakdown = metrics[0]["scoreBreakdown"]
        self.assertIsInstance(breakdown, dict)
        self.assertEqual(breakdown["matchedKeywords"], ["indie pop"])
        self.assertEqual(metrics[0]["erView"], 60 / 99)
        self.assertIsNone(metrics[2]["erView"])
        self.assertEqual(metrics[1]["ageDays"], 3.5)
        with self.assertRaises(ValueError):
            IdeaScorer().score_videos([video("1", days_ago=None)], [], NOW, 7)

    def test_idea_score(self) -> None:
        """Average reference scores exactly and round half up."""
        self.assertEqual(IdeaScorer.idea_score([75.0, 25.0, 25.0]), 41.7)
        self.assertEqual(IdeaScorer.idea_score([10.1, 10.2]), 10.2)
        self.assertEqual(IdeaScorer.idea_score([]), 0.0)
