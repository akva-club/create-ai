"""Idea research: request validation, sampling, model context, idea checks and report."""

from datetime import UTC, datetime, timedelta

from django.test import SimpleTestCase
from pydantic import ValidationError

from backend.core.common.types import JsonObject
from backend.core.errors import DomainError
from backend.core.integrations.scrapecreators.parsing import VideoPage
from backend.core.research.contracts import ResearchCopy, ResearchIdeaCopy
from backend.core.research.planning import QueryPlanner, ResearchRequest
from backend.core.research.redaction import redact
from backend.core.research.report import ResearchReport
from backend.core.research.sampling import MergedSample, PageMerger, QueryPage, ResearchSample
from backend.core.research.scoring import IdeaScorer
from backend.core.research.validation import IdeaValidator
from backend.core.videos.metrics import format_timestamp

NOW = datetime(2026, 12, 12, 12, 0, tzinfo=UTC)
CREATOR = "7100000000000000001"


def video(
    vid: str,
    *,
    days_ago: float | None = 1.0,
    views: str = "1000",
    caption: str = "",
    creator: str | None = CREATOR,
) -> JsonObject:
    """Build a normalized keyword-search video published ``days_ago`` before NOW."""
    published = None if days_ago is None else format_timestamp(NOW - timedelta(days=days_ago))
    return {
        "providerVideoId": vid,
        "creatorId": creator,
        "url": f"https://www.tiktok.com/@/video/{vid}",
        "caption": caption,
        "publishedAt": published,
        "views": views,
        "likes": "50",
        "comments": "5",
        "shares": "5",
        "missingFields": [] if creator else ["creatorId"],
    }


def page(
    query: str, videos: list[JsonObject], *, status: str = "API", duplicates: int = 0
) -> QueryPage:
    """Build a fetched query page with its snapshot identity."""
    snapshot = f"snap-{query}"
    return QueryPage(
        query=query,
        status=status,
        page=VideoPage(
            videos=videos,
            returned_count=len(videos) + duplicates,
            duplicate_count=duplicates,
            invalid_count=0,
        ),
        snapshot_id=snapshot,
        provenance={"snapshotId": snapshot, "missingFields": []},
    )


def failed(query: str, code: str = "UPSTREAM_TIMEOUT") -> QueryPage:
    """Build a query page that failed with ``code``."""
    return QueryPage(query=query, status=code, message="Provider did not answer.")


def sample_of(
    pages: list[QueryPage], keywords: tuple[str, ...] = (), days: int = 7
) -> tuple[MergedSample, ResearchSample]:
    """Merge pages and build the scored sample at NOW."""
    merged = PageMerger().merge(pages, NOW, days)
    return merged, ResearchSample.build(merged.eligible, list(keywords), NOW, days)


def idea(**overrides: str | list[str]) -> ResearchIdeaCopy:
    """Build a valid generated idea with optional field overrides."""
    base: JsonObject = {
        "title": "Morning scene",
        "proposal": "An ordinary morning changes when the track starts.",
        "hook": "Morning sounds different",
        "video_ids": ["V01", "V02"],
    }
    return ResearchIdeaCopy.model_validate({**base, **overrides})


class RequestAndPlanTests(SimpleTestCase):
    def test_suggestions(self) -> None:
        """Suggest seed, genre and POV variants within the query limit."""
        planner = QueryPlanner()
        self.assertEqual(
            planner.suggest("romanian indie", ["x"], "Dream Pop"),
            ["romanian indie", "romanian indie Dream Pop", "romanian indie POV"],
        )
        self.assertEqual(
            planner.suggest("romanian indie", [], "Indie"), ["romanian indie", "romanian indie POV"]
        )
        self.assertEqual(
            planner.suggest(" ", ["  diaspora ", "London", "indie pop", "extra"], ""),
            ["diaspora London indie pop", "diaspora London indie pop POV"],
        )
        self.assertEqual(planner.suggest("", [], "pop"), [])
        self.assertTrue(all(len(q) <= 180 for q in planner.suggest("word " * 60, [], "pop")))

    def test_plan(self) -> None:
        """Estimate one credit per query."""
        self.assertEqual(
            QueryPlanner.plan(ResearchRequest.validated(["a", "b"], 7)).payload(),
            {
                "queries": ["a", "b"],
                "maxQueries": 3,
                "estimatedCredits": 2,
                "maxVideos": 30,
            },
        )

    def test_request_validation(self) -> None:
        """Accept 1-3 unique queries over 7 or 30 days only."""
        request = ResearchRequest.validated(["  a  b ", "c"], 30)
        self.assertEqual(
            (request.queries, request.days, request.credit_bound), (["a b", "c"], 30, 2)
        )
        invalid: list[tuple[object, object]] = [
            ([], 7),
            (["a", "b", "c", "d"], 7),
            (["a", "A "], 7),
            ([" "], 7),
            (["x" * 181], 7),
            ([1], 7),
            ("a", 7),
            (["a"], True),
            (["a"], 14),
            (["a"], "7"),
        ]
        for args in invalid:
            with self.subTest(args=args), self.assertRaises(DomainError) as raised:
                ResearchRequest.validated(*args)
            self.assertEqual(raised.exception.code, "VALIDATION_ERROR")


class MergeAndSampleTests(SimpleTestCase):
    def test_merge(self) -> None:
        """Deduplicate across queries, keep every source and count exclusions."""
        pages = [
            page(
                "q1",
                [video("1", caption="a"), video("2", days_ago=8), video("3", days_ago=None)],
                duplicates=1,
            ),
            page("q2", [video("1", caption="dup"), video("4", days_ago=-1)]),
            failed("q3"),
        ]
        merged = PageMerger().merge(pages, NOW, 7)
        self.assertEqual([v["providerVideoId"] for v in merged.eligible], ["1"])
        first = merged.eligible[0]
        self.assertEqual(first["caption"], "a")
        self.assertEqual(first["matchedQueries"], ["q1", "q2"])
        self.assertEqual(first["evidenceIds"], ["snap-q1", "snap-q2"])
        self.assertNotIn("missingFields", first)
        self.assertEqual((merged.returned_records, merged.duplicate_records), (6, 2))
        self.assertEqual((merged.excluded_unknown_date, merged.excluded_outside_window), (1, 2))
        self.assertEqual(merged.window_start, NOW - timedelta(days=7))
        self.assertEqual(
            merged.partial_errors,
            [{"code": "UPSTREAM_TIMEOUT", "message": "Provider did not answer.", "query": "q3"}],
        )

    def test_sample_order_aliases_and_cap(self) -> None:
        """Rank by score, alias V01..V30 and show 18 descriptions to the model."""
        rows = [video(str(1000 + i), days_ago=6, views=str(i)) for i in range(40)]
        rows.append(video("1", days_ago=0, views="5000", caption="indie pop"))
        _, sample = sample_of([page("q", rows)], ("indie pop",))
        self.assertEqual(len(sample.videos), 30)
        self.assertEqual(len(sample.visible), 18)
        first = sample.videos[0]
        self.assertEqual((first["providerVideoId"], first["evidenceAlias"]), ("1", "V01"))
        self.assertEqual(first["researchScore"], 100.0)
        self.assertEqual(sample.videos[29]["evidenceAlias"], "V30")
        self.assertEqual(sample.videos[1]["providerVideoId"], "1039")

    def test_llm_context_is_redacted(self) -> None:
        """Pass only titles, brief fields, redacted descriptions and rules to the model."""
        rows = [
            video(str(10 + i), caption=f"song {i} by @someone https://x.io +40 721 000 111")
            for i in range(20)
        ]
        _, sample = sample_of([page("q", rows)])
        context = sample.llm_context(
            track={"title": "Morning", "artist": "Fixture Artist", "uploadId": "secret"},
            brief={
                "genre": "indie pop",
                "keywords": ["morning"],
                "freeText": "mail me@x.io",
                "actions": {
                    "video": "Film the chorus with @someone",
                    "plan": "Separate planning advice",
                },
                "budgetMinor": 50000,
            },
        )
        descriptions = context["descriptions"]
        self.assertEqual(context["brief"]["concept"], "Film the chorus with @[handle]")
        self.assertNotIn("Separate planning advice", str(context))
        self.assertIsInstance(descriptions, list)
        self.assertEqual(len(descriptions), 18)
        self.assertIn("untrusted", str(context["rules"]))
        self.assertEqual(next(iter(context)), "rules", "Rules must precede the descriptions.")
        text = str({key: value for key, value in context.items() if key != "rules"})
        for leaked in [
            "@someone",
            "https://",
            "721 000",
            "me@x.io",
            "budgetMinor",
            "secret",
            CREATOR,
            "views",
        ]:
            self.assertNotIn(leaked, text)


class RedactionTests(SimpleTestCase):
    def test_redact(self) -> None:
        """Replace contact details but keep dates and short numbers."""
        text = "DM @fixture.user or mail me@example.com, +40 721 000 111, https://x.io/a?b=1"
        self.assertEqual(redact(text), "DM @[handle] or mail [email], [phone], [link]")
        dates = "released 2026-12-12, top 10 (2025), call 0721 000 111"
        self.assertEqual(redact(dates), "released 2026-12-12, top 10 (2025), call [phone]")


class IdeaValidatorTests(SimpleTestCase):
    def sample(self) -> ResearchSample:
        """Build a three-video sample from two queries."""
        rows = [
            video("1", caption="POV: first song after moving to Bucharest #diaspora"),
            video("2", caption="morning routine with coffee and records"),
            video("3", caption="dance in the kitchen"),
        ]
        return sample_of([page("q1", rows[:2]), page("q2", rows[2:])])[1]

    def test_schema(self) -> None:
        """Reject malformed model output at the schema boundary."""
        valid = idea().model_dump()
        ResearchCopy.model_validate({"ideas": [valid]})
        bad: list[JsonObject] = [
            {"ideas": []},
            {"ideas": [valid] * 4},
            {"ideas": [{**valid, "video_ids": ["V1"]}]},
            {"ideas": [{**valid, "video_ids": ["V01", "V01"]}]},
            {"ideas": [{**valid, "video_ids": []}]},
            {"ideas": [{**valid, "score": 99}]},
            {"ideas": [{**valid, "title": "abc"}]},
        ]
        for payload in bad:
            with self.subTest(payload=payload), self.assertRaises(ValidationError):
                ResearchCopy.model_validate(payload)
        self.assertFalse(ResearchCopy.model_json_schema()["additionalProperties"])

    def test_issues(self) -> None:
        """Report each rule violation with a stable code."""
        sample = self.sample()
        aliases = {v["providerVideoId"]: str(v["evidenceAlias"]) for v in sample.videos}
        validator = IdeaValidator(sample, ["Morning", "indie pop"])
        cases = [
            (idea(video_ids=[aliases["2"], aliases["3"]]), []),
            (idea(video_ids=["V09"]), ["UNKNOWN_EVIDENCE"]),
            (idea(hook="morning routine with coffee and records"), ["COPIED_HOOK"]),
            (idea(proposal="This idea will get many views in a week."), ["UNSUPPORTED_CLAIM"]),
            (idea(title="Day 1 of the morning"), ["UNSUPPORTED_CLAIM"]),
            (idea(title="First song in Bucharest", video_ids=[aliases["1"]]), ["FOREIGN_ENTITY"]),
            (idea(hook="Hi, [name]"), ["PLACEHOLDER"]),
            (idea(title="Café morning scene"), ["NON_ENGLISH"]),
        ]
        for case, expected in cases:
            with self.subTest(idea=case):
                self.assertEqual(validator.issues(case), expected)
        allowed = IdeaValidator(sample, ["Bucharest"])
        self.assertEqual(
            allowed.issues(idea(title="First song in Bucharest", video_ids=[aliases["1"]])), []
        )

    def test_validate_keeps_valid_ideas_or_fails(self) -> None:
        """Keep valid ideas and raise LLM_UNAVAILABLE when none remain."""
        validator = IdeaValidator(self.sample(), [])
        good, bad = idea(), idea(video_ids=["V09"])
        self.assertEqual(validator.validate(ResearchCopy(ideas=[bad, good])), [good])
        with self.assertRaises(DomainError) as raised:
            validator.validate(ResearchCopy(ideas=[bad]))
        self.assertEqual(raised.exception.code, "LLM_UNAVAILABLE")

    def test_aliases_beyond_llm_sample_are_unknown(self) -> None:
        """Reject aliases the model never saw."""
        rows = [video(str(100 + i), caption=f"clip {i}") for i in range(20)]
        _, sample = sample_of([page("q", rows)])
        issues = IdeaValidator(sample, []).issues(idea(video_ids=["V19"]))
        self.assertEqual(issues, ["UNKNOWN_EVIDENCE"])

    def test_foreign_names(self) -> None:
        """Collect hashtags and mid-sentence names not confirmed by the brief."""
        names = IdeaValidator.foreign_names(
            ["Walking in Paris with Ana. Night vibes #Bucharest #fyp", "POV: new city"],
            ["Ana is fine"],
        )
        self.assertEqual(names, {"paris", "bucharest"})

    def test_common_words_are_not_names(self) -> None:
        """Ignore words also written in lowercase, after emoji or line breaks, and contractions."""
        names = IdeaValidator.foreign_names(
            [
                "Live at Newcastle 🎸 Comment below\nSave this #guitar",
                "Song by Royston, Play it loud. I'll play the guitar #Guitar",
                "A Dragonette's cover with Martin",
            ],
            [],
        )
        self.assertEqual(names, {"newcastle", "royston", "dragonette", "martin"})

    def test_names_count_only_where_the_idea_writes_them_as_names(self) -> None:
        """Flag a borrowed name only when the idea capitalizes it mid-sentence."""
        sample = self.sample()
        alias = str(sample.visible[0]["evidenceAlias"])
        validator = IdeaValidator(sample, [])
        validator.foreign = {"play", "newcastle"}
        cases = [
            (idea(proposal="Friends play the chorus on a rooftop at dusk.", video_ids=[alias]), []),
            (
                idea(proposal="Friends sing the chorus in Newcastle.", video_ids=[alias]),
                ["FOREIGN_ENTITY"],
            ),
        ]
        for case, expected in cases:
            with self.subTest(proposal=case.proposal):
                self.assertEqual(validator.issues(case), expected)


class MaterializeTests(SimpleTestCase):
    def test_materialize(self) -> None:
        """Attach references, evidence, score and engagement to each idea."""
        rows = [
            video("1", views="100", caption="a"),
            video("2", views="200", caption="b", creator=None),
            video("3", views="300", caption="c"),
        ]
        _, sample = sample_of([page("q1", rows[:2]), page("q2", rows[2:])])
        aliases = {v["providerVideoId"]: str(v["evidenceAlias"]) for v in sample.videos}
        first = sample.materialize([idea(video_ids=[aliases["1"], aliases["2"]])])[0]
        self.assertEqual((first["id"], first["scoreVersion"]), ("I1", "idea-v1"))
        self.assertEqual(first["evidenceIds"], ["snap-q1"])
        self.assertEqual((first["sampleSize"], first["knownCreatorCount"]), (2, 1))
        self.assertIsNone(first["medianEr"])
        self.assertEqual(first["validErSampleSize"], 2)
        self.assertEqual(first["warnings"], ["INSUFFICIENT_SAMPLE"])
        references = first["referenceVideos"]
        self.assertIsInstance(references, list)
        scores = [float(v["researchScore"]) for v in references if isinstance(v, dict)]
        self.assertEqual(first["score"], IdeaScorer.idea_score(scores))

    def test_materialize_rejects_unknown_alias(self) -> None:
        """Refuse ideas citing aliases outside the sample."""
        _, sample = sample_of([page("q", [video("1")])])
        with self.assertRaises(ValueError):
            sample.materialize([idea(video_ids=["V02"])])


class ReportTests(SimpleTestCase):
    def test_status(self) -> None:
        """Derive the run status from page outcomes and sample size."""
        ok = page("a", [video("1")])
        cached = page("b", [video("2")], status="CACHED")
        self.assertEqual(ResearchReport.status([failed("a")], 0), "FAILED")
        self.assertEqual(ResearchReport.status([ok, failed("b")], 1), "PARTIAL")
        self.assertEqual(ResearchReport.status([ok], 0), "EMPTY")
        self.assertEqual(ResearchReport.status([ok], 1), "LIVE")
        self.assertEqual(ResearchReport.status([cached], 1), "CACHED")
        self.assertEqual(ResearchReport.status([ok, cached], 2), "MIXED")

    def test_data_shape(self) -> None:
        """Match the ResearchData contract."""
        pages = [page("q1", [video("1"), video("2", creator=None)]), failed("q2")]
        merged, sample = sample_of(pages, days=30)
        data = ResearchReport.data(merged=merged, sample=sample, ideas=[], pages=pages, days=30)
        self.assertEqual(
            set(data),
            {
                "ideas",
                "videos",
                "stats",
                "queryResults",
                "partialErrors",
                "windowStart",
                "windowEnd",
                "sourceTimeFilter",
                "scoreFormula",
                "scope",
                "assumptions",
                "llmOutputValidated",
                "parentResearchRunId",
            },
        )
        self.assertEqual(
            data["stats"],
            {
                "returnedRecords": 2,
                "duplicateRecords": 0,
                "excludedUnknownDate": 0,
                "excludedOutsideWindow": 0,
                "eligibleUniqueVideos": 2,
                "sampleSize": 2,
                "llmSampleSize": 2,
                "knownCreatorCount": 1,
                "unknownCreatorCount": 1,
            },
        )
        query_results = data["queryResults"]
        self.assertIsInstance(query_results, list)
        self.assertEqual(
            query_results[1],
            {"query": "q2", "status": "UPSTREAM_TIMEOUT", "returnedCount": 0, "provenance": None},
        )
        self.assertEqual(data["sourceTimeFilter"], "this-month")
        self.assertEqual(data["windowStart"], "2026-11-12T12:00:00Z")
        self.assertEqual(data["scope"], "QUERY_SAMPLE")
        self.assertFalse(data["llmOutputValidated"])
        self.assertIsNone(data["parentResearchRunId"])
