"""Marketing isolation, model costs, source provenance and public listening pages."""

import base64
import io
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

from django.contrib.auth.models import User
from django.http import HttpResponse
from django.test import Client, SimpleTestCase, TestCase
from django.urls import reverse
from django.utils import timezone

from backend.core.briefs.models import BriefRevision
from backend.core.browser.models import PageCapture
from backend.core.browser.results import SearchResults
from backend.core.browser.runtime import BrowserSession
from backend.core.common.operations import operation
from backend.core.common.types import JsonObject
from backend.core.errors import DomainError
from backend.core.integrations.claude import ClaudeClient
from backend.core.integrations.ollama import GenerationResult, OllamaClient
from backend.core.jobs.models import Job
from backend.core.marketing.contracts import Strategy
from backend.core.marketing.models import (
    ListeningDestination,
    MarketingPlan,
    MarketingResult,
    MarketingTrend,
    Placement,
)
from backend.core.projects.models import Project
from backend.core.tests.test_provider_gateway import BALANCE, KEYWORDS, Provider, Vendor, balance
from backend.core.tests.test_scrapecreators import KEY_A

FEED = "/v1/tiktok/get-trending-feed"


def strategy() -> Strategy:
    """Supply isolated generated copy without invoking a real model."""
    return Strategy.model_validate(
        {
            **{name: "Invite dancers to film a sunset session." for name in Strategy.model_fields},
            "paid": "Test a sponsored clip with the same dance step.",
            "audiences": [
                {
                    "listeners": label,
                    "motivation": "A late shift",
                    "channel": "TikTok",
                    "hook": f"{label}, step into the light",
                }
                for label in ("Night dancers", "Early commuters")
            ],
        }
    )


class MarketingTests(TestCase):
    """Use a real test database and controlled browser capture fixtures."""

    def setUp(self) -> None:
        """Create an isolated release with private input that must stay out of public pages."""
        self.owner = User.objects.create_user(username="marketing-owner")
        self.other = User.objects.create_user(username="other-owner")
        self.project = Project.objects.create(
            owner=self.owner,
            title="Night <Light>",
            artist="North",
            source_url="https://open.spotify.com/track/abc",
        )
        self.brief = BriefRevision.objects.create(
            project=self.project,
            version=1,
            data={
                "genre": "house",
                "keywords": ["dance"],
                "languages": ["English"],
                "targetCountries": ["GB"],
                "targetRegion": "",
                "freeText": "Private direction https://private.example.org owner@example.org "
                + "x" * 6000,
                "budgetMinor": 1000,
                "reserveBps": 100,
                "startDate": "2026-01-01",
            },
        )
        self.url = reverse("marketing", args=[self.project.pk, self.brief.pk])
        self.client.force_login(self.owner)

    def send(self, payload: JsonObject) -> HttpResponse:
        """Call a marketing action through the session HTTP boundary."""
        return self.client.post(self.url, data=payload, content_type="application/json")

    def test_owned_read_and_no_implicit_work(self) -> None:
        """Opening or reading a workspace never starts generation or Chromium."""
        with patch("backend.core.marketing.views.copy_generator") as provider:
            self.assertIsNone(self.client.get(self.url).json()["plan"])
            self.assertFalse(Job.objects.exists())
            self.client.force_login(self.other)
            self.assertEqual(self.client.get(self.url).status_code, 400)
            self.assertEqual(self.send({"action": "generate"}).status_code, 400)
            self.assertEqual(Client().get(self.url).status_code, 401)
            csrf = Client(enforce_csrf_checks=True)
            csrf.force_login(self.owner)
            self.assertEqual(
                csrf.post(self.url, {}, content_type="application/json").status_code, 403
            )
            provider.assert_not_called()

    def test_topic_and_feed_keep_distinct_cached_evidence(self) -> None:
        """Check exact requests, window, privacy, deduplication and costs with a stub network."""
        now = int(timezone.now().timestamp())
        post = {
            "aweme_id": "91",
            "create_time": now - 60,
            "desc": "#dance",
            "video": {"cover": {"url_list": ["https://cdn.example.org/post.jpg"]}},
            "author": {"unique_id": "music", "nickname": "private"},
            "statistics": {"digg_count": 0, "play_count": 9007199254740993},
        }
        old = {**post, "aweme_id": "92", "create_time": now - 8 * 86400, "video": {}}
        undated = {**post, "aweme_id": "93", "create_time": None}
        paid = {"success": True, "credits_charged": 1}
        keywords = {
            **paid,
            "search_item_list": [{"aweme_info": v} for v in (post, post, old, undated)],
        }
        feed = {**paid, "aweme_list": [old, post, post]}
        provider = Provider.build(
            Vendor({KEY_A: {BALANCE: balance(40), KEYWORDS: (200, keywords), FEED: (200, feed)}}),
            (KEY_A,),
        )
        provider.account.refresh()
        topic = {"action": "trends", "search": {"source": "topic", "topic": "dance", "days": 7}}
        regional = {"action": "trends", "search": {"source": "feed", "region": "gb"}}
        with (
            patch("backend.core.marketing.views.provider_gateway", return_value=provider.gateway),
            patch("backend.core.marketing.views.copy_generator") as generator,
        ):
            result = self.send(topic).json()["trends"][0]
            self.assertEqual(result["creditsCharged"], 1)
            self.assertFalse(result["cached"])
            self.assertEqual(len(result["videos"]), 1)
            video = result["videos"][0]
            self.assertEqual(video["likes"], "0")
            self.assertEqual(video["views"], "9007199254740993")
            self.assertEqual(video["url"], "https://www.tiktok.com/@music/video/91")
            self.assertEqual(video["coverUrl"], "https://cdn.example.org/post.jpg")
            self.assertNotIn("private", json.dumps(result))
            self.assertEqual(
                parse_qs(urlsplit(provider.client.opener.requests[-1].full_url).query),
                {"query": ["dance"], "date_posted": ["this-week"], "sort_by": ["most-liked"]},
            )
            samples = self.send(regional).json()["trends"]
            self.assertEqual(samples[1], result)
            self.assertEqual([v["providerVideoId"] for v in samples[0]["videos"]], ["92", "91"])
            self.assertIsNone(samples[0]["videos"][0]["coverUrl"])
            self.assertEqual(samples[0]["videos"][1]["coverUrl"], video["coverUrl"])
            self.assertEqual(
                urlsplit(provider.client.opener.requests[-1].full_url).query, "region=GB"
            )
            for action in (topic, regional):
                samples = self.send(action).json()["trends"]
                self.assertEqual(len(samples), 2)
                self.assertTrue(samples[0]["cached"])
                self.assertEqual(samples[0]["creditsCharged"], 0)
            self.assertEqual(self.client.get(self.url).json()["trends"], samples)
            generator.assert_not_called()
        self.assertEqual(provider.vendor.log, [(KEY_A, p) for p in (BALANCE, KEYWORDS, FEED)])

    def test_bad_cache_does_not_replace_a_sample_or_break_marketing(self) -> None:
        """Reject a broken cache hit and isolate an already damaged page from reads and writes."""
        post = {
            "aweme_id": "71",
            "desc": "City reflections",
            "create_time": int(timezone.now().timestamp()),
        }
        paid = {"success": True, "credits_charged": 1}
        vendor = Vendor(
            {
                KEY_A: {
                    BALANCE: balance(40),
                    KEYWORDS: (200, {**paid, "search_item_list": [{"aweme_info": post}]}),
                    FEED: (200, {**paid, "aweme_list": [post]}),
                }
            }
        )
        provider = Provider.build(vendor, (KEY_A,))
        provider.account.refresh()
        topic = {"action": "trends", "search": {"source": "topic", "topic": "lights", "days": 7}}
        feed = {"action": "trends", "search": {"source": "feed", "region": "GB"}}
        with patch("backend.core.marketing.views.provider_gateway", return_value=provider.gateway):
            self.assertEqual(self.send(topic).status_code, 200)
            first = self.send(feed).json()["trends"][0]
            broken = MarketingTrend.objects.get(search__source="feed").snapshot
            del broken.data["videos"][0]["likes"]
            broken.save(update_fields=["data"])
            other = self.send({**feed, "search": {"source": "feed", "region": "US"}}).json()
            self.assertNotEqual(first["id"], other["trends"][0]["id"])
            calls = list(vendor.log)
            rejected = self.send(feed)
            self.assertEqual(
                (rejected.status_code, rejected.json()["code"]), (409, "INVALID_TREND")
            )
            self.assertEqual(vendor.log, calls)
            broken.provenance = []
            broken.save(update_fields=["provenance"])
            self.assertEqual(self.send(feed).json()["code"], "INVALID_TREND")
            self.assertEqual(MarketingTrend.objects.count(), 3)
            self.assertEqual(self.client.get(self.url).json(), other)

            current = MarketingTrend.objects.get(search__region="US").snapshot
            current.data = []
            current.save(update_fields=["data"])
            partial = self.client.get(self.url).json()
            self.assertTrue(partial["trendWarning"])
            self.assertEqual(partial["trends"], [other["trends"][1]])
            with patch("backend.core.marketing.views.copy_generator") as generator:
                generator.return_value.generate.return_value = GenerationResult(
                    strategy(), "local", 12
                )
                saved = self.send({"action": "generate"}).json()
                self.assertTrue(saved["trendWarning"])
                self.assertIsNotNone(saved["plan"])
            self.assertEqual(vendor.log, calls)

    def test_plan_refresh_uses_new_redacted_examples_only_on_request(self) -> None:
        """Keep good copy until replacement passes validation and skip duplicate model requests."""
        captions = [
            "Night bus cut #neon @private_handle https://private.example.org",
            "Late train shots name@example.org +44 7123456789",
            "Window lights " + "x" * 800,
            "Unselected caption",
        ]
        rows = [{"aweme_id": str(900 + i), "desc": caption} for i, caption in enumerate(captions)]
        feed = {"success": True, "credits_charged": 1, "aweme_list": rows}
        provider = Provider.build(
            Vendor({KEY_A: {BALANCE: balance(40), FEED: (200, feed)}}), (KEY_A,)
        )
        provider.account.refresh()
        action = {"action": "trends", "search": {"source": "feed", "region": "GB"}}
        create = {"action": "generate"}
        with (
            patch("backend.core.marketing.views.provider_gateway", return_value=provider.gateway),
            patch("backend.core.marketing.views.copy_generator") as generator,
        ):
            model = generator.return_value.generate
            model.return_value = GenerationResult(strategy(), "local", 12)
            original = self.send(create).json()["plan"]
            self.assertNotIn("tiktok_examples", model.call_args.args[0])
            self.assertFalse(original["canUpdateFromTrends"])
            self.assertTrue(self.send(action).json()["plan"]["canUpdateFromTrends"])
            model.assert_called_once()
            copied = strategy().model_copy(update={"caption": "Night bus cut #neon"})
            model.return_value = GenerationResult(copied, "local", 12)
            self.assertEqual(self.send(create).json()["code"], "LLM_UNAVAILABLE")
            self.assertEqual(
                self.client.get(self.url).json()["plan"]["strategy"], original["strategy"]
            )

            updated = strategy().model_copy(update={"caption": "Follow this sound across town."})
            model.return_value = GenerationResult(updated, "local", 12)
            saved = self.send(create).json()["plan"]
            self.assertFalse(saved["canUpdateFromTrends"])
            self.assertEqual(saved["strategy"]["caption"], updated.caption)
            examples = model.call_args.args[0]["tiktok_examples"]["captions"]
            self.assertEqual(len(examples), 3)
            self.assertIn("Night bus cut #neon", examples[0])
            self.assertLessEqual(len(examples[2].encode()), 160)
            for excluded in ("private", "example.org", "7123456789", "Unselected", "900"):
                self.assertNotIn(excluded, json.dumps(examples))
            self.assertTrue(self.send(action).json()["trends"][0]["cached"])
            self.assertEqual(self.send(create).json()["plan"], saved)
            self.assertEqual(model.call_count, 3)
            self.assertEqual(MarketingPlan.objects.count(), 1)

    def test_trend_access_validation_and_lock(self) -> None:
        """Never attempt a paid request from a read, invalid action, stale brief or another user."""
        action = {"action": "trends", "search": {"source": "feed", "region": "US"}}
        with patch("backend.core.marketing.views.provider_gateway") as gateway:
            self.assertEqual(self.client.get(self.url).json()["trends"], [])
            for invalid in (
                {"source": "topic", "topic": " ", "days": 7},
                {"source": "topic", "topic": "a" * 181, "days": 7},
                {"source": "topic", "topic": "a\x00b", "days": 7},
                {"source": "topic", "topic": "dance", "days": 14},
                {"source": "feed", "region": "ZZ"},
                {"source": "feed", "region": "GB", "topic": "dance"},
            ):
                self.assertEqual(self.send({**action, "search": invalid}).status_code, 400)
            with operation(self.project):
                self.assertEqual(self.send(action).status_code, 409)
            self.client.force_login(self.other)
            self.assertEqual(self.send(action).status_code, 400)
            self.client.force_login(self.owner)
            BriefRevision.objects.create(project=self.project, version=2, data=self.brief.data)
            self.assertEqual(self.send(action).status_code, 409)
            gateway.assert_not_called()

    def test_trend_request_interrupted_by_brief_revision(self) -> None:
        """Never associate an in-flight response with a superseded brief or its successor."""

        def revise(*args: object, **kwargs: object) -> Mock:
            """Record a newer brief while the feed request is outstanding."""
            BriefRevision.objects.create(project=self.project, version=2, data=self.brief.data)
            return Mock()

        with patch("backend.core.marketing.views.provider_gateway") as gateway:
            gateway.return_value.trending_feed.side_effect = revise
            action = {"action": "trends", "search": {"source": "feed", "region": "US"}}
            self.assertEqual(self.send(action).json()["code"], "STALE_BRIEF")
            gateway.return_value.trending_feed.assert_called_once()
            self.assertFalse(MarketingTrend.objects.exists())

    def test_trend_failures_and_empty_results(self) -> None:
        """Distinguish a valid empty feed from quota failure and charged schema drift."""
        action = {"action": "trends", "search": {"source": "feed", "region": "NL"}}
        routes = {BALANCE: balance(40), FEED: (200, {"success": True, "credits_charged": 1})}
        provider = Provider.build(Vendor({KEY_A: routes}), (KEY_A,))
        with patch("backend.core.marketing.views.provider_gateway", return_value=provider.gateway):
            self.assertEqual(self.send(action).json()["code"], "QUOTA_EXCEEDED")
            provider.account.refresh()
            self.assertEqual(self.send(action).json()["code"], "SCHEMA_CHANGED")
            self.assertFalse(MarketingTrend.objects.exists())
            routes[FEED] = 200, {"success": True, "credits_charged": 1, "aweme_list": []}
            self.assertEqual(self.send(action).json()["trends"][0]["videos"], [])
            latest = BriefRevision.objects.create(
                project=self.project, version=2, data=self.brief.data
            )
            url = reverse("marketing", args=[self.project.pk, latest.pk])
            self.assertEqual(self.client.get(url).json()["trends"], [])

    def test_one_generation_bounded_cached_and_versioned(self) -> None:
        """Enforce input, response and timeout budgets with no duplicate generation."""
        with patch("backend.core.marketing.views.copy_generator") as provider:
            provider.return_value.generate.return_value = GenerationResult(strategy(), "local", 12)
            action = {"action": "generate"}
            with operation(self.project):
                self.assertEqual(self.send(action).status_code, 409)
            provider.assert_not_called()
            self.assertEqual(self.send(action).status_code, 200)
            result = self.send(action).json()["plan"]
            self.assertEqual(result["strategy"]["audiences"][0]["listeners"], "Night dancers")
            provider.assert_called_once()
            provider.return_value.generate.assert_called_once()
            call = provider.return_value.generate.call_args
            context = json.dumps(call.args[0])
            self.assertLess(len(context), 2600)
            self.assertNotIn("example.org", context)
            self.assertEqual(call.kwargs["max_tokens"], 850)
            self.assertEqual(call.kwargs["timeout_seconds"], 60)
            latest = BriefRevision.objects.create(
                project=self.project, version=2, data=self.brief.data
            )
            self.assertEqual(self.send(action).status_code, 409)
            self.assertIsNone(
                self.client.get(reverse("marketing", args=[self.project.pk, latest.pk])).json()[
                    "plan"
                ]
            )
            self.assertEqual(MarketingPlan.objects.count(), 1)

    def test_reject_unsafe_copy_and_superseded_work(self) -> None:
        """Failed validation and concurrent revisions leave no reusable success."""
        with patch("backend.core.marketing.views.copy_generator") as provider:
            bad = strategy()
            bad.pitch = "Guaranteed 100 streams for $10"
            provider.return_value.generate.return_value = GenerationResult(bad, "local", 12)
            self.assertEqual(self.send({"action": "generate"}).status_code, 503)

            def revise(*args: object, **kwargs: object) -> GenerationResult[Strategy]:
                """Change the latest revision while the fake model is busy."""
                BriefRevision.objects.create(project=self.project, version=2, data=self.brief.data)
                return GenerationResult(strategy(), "local", 12)

            provider.return_value.generate.side_effect = revise
            self.assertEqual(self.send({"action": "generate"}).status_code, 409)
            self.assertFalse(MarketingPlan.objects.exists())

    def test_discovery_and_placements(self) -> None:
        """Bind retries to the request, exclude snippets and use only inspected page signals."""
        search = {
            "action": "discover",
            "key": str(uuid4()),
            "channel": "Press",
            "automatic": True,
            "target": "house music press",
        }
        self.assertEqual(self.send(search).status_code, 200)
        result = self.send(search).json()
        self.assertEqual(len(result["searches"]), 1)
        self.assertEqual(result["searches"][0]["requestKey"], search["key"])
        self.assertEqual(result["searches"][0]["code"], "")
        self.assertEqual(
            result["searches"][0]["url"],
            "https://www.bing.com/search?q=house%20music%20press&setlang=en",
        )
        self.assertEqual(result["searches"][0]["captureIds"], [])
        self.assertEqual(self.send({**search, "channel": "Brand"}).status_code, 409)
        job = Job.objects.get()
        self.assertTrue(job.input["automatic"])
        self.assertEqual(self.client.get(self.url, {"watch": job.pk}).json(), {"status": "QUEUED"})
        self.assertEqual(self.client.get(self.url, {"watch": uuid4()}).status_code, 400)
        captures = [
            PageCapture.objects.create(
                job=job,
                url=url,
                title="Music",
                byte_size=80,
                content_hash="a" * 64,
                artifact_path="unused",
                text="House and dance submissions cost €15. music@example.org",
            )
            for url in ("https://www.bing.com/search?q=dance", "https://music.example.org/submit")
        ]
        workspace = self.client.get(self.url).json()
        rows = workspace["opportunities"]
        self.assertEqual(workspace["searches"][0]["captureIds"], [str(captures[1].pk)])
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["score"], 4)
        self.assertEqual(rows[0]["contact"], "music@example.org")
        self.assertIn("€15", rows[0]["priceExcerpt"])
        edit = {
            "action": "placement",
            "stage": "Ready",
            "costMinor": None,
            "notes": "Review the terms",
            "pitch": "A dance track for the night.",
        }
        for pk in (captures[0].pk, uuid4()):
            self.assertEqual(self.send({**edit, "captureId": str(pk)}).status_code, 400)
        edit["captureId"] = str(captures[1].pk)
        self.assertIsNone(self.send(edit).json()["opportunities"][0]["placement"]["costMinor"])
        self.assertEqual(self.send({**edit, "costMinor": 0}).status_code, 200)
        self.assertEqual(Placement.objects.get().cost_minor, 0)
        second = self.send({**search, "key": str(uuid4()), "target": "other press"}).json()
        self.assertEqual(second["searches"][0]["captureIds"], [])
        self.assertEqual(second["searches"][1]["captureIds"], [edit["captureId"]])
        retried = self.send(search).json()["searches"]
        self.assertEqual(retried[1]["requestKey"], search["key"])
        self.assertEqual(retried[1]["jobId"], str(job.pk))
        PageCapture.objects.create(
            job_id=second["searches"][0]["jobId"],
            url=captures[1].url,
            title="Music",
            text="Updated submissions",
            byte_size=80,
            content_hash="b" * 64,
            artifact_path="unused",
        )
        repeated = self.client.get(self.url).json()
        self.assertEqual(len(repeated["opportunities"]), 1)
        for row in repeated["searches"]:
            self.assertEqual(row["captureIds"], [edit["captureId"]])
        new = BriefRevision.objects.create(project=self.project, version=2, data=self.brief.data)
        self.url = reverse("marketing", args=[self.project.pk, new.pk])
        self.assertEqual(self.send(edit).status_code, 400)
        self.assertEqual(self.client.get(self.url).json()["opportunities"], [])

    def test_compare_only_original_artist_and_trend_pages(self) -> None:
        """Attach evidence excerpts to observed tactics without claiming release success."""
        self.send(
            {
                "action": "discover",
                "key": str(uuid4()),
                "channel": "Similar artists",
                "automatic": True,
                "target": "house music case studies",
            }
        )
        PageCapture.objects.create(
            job=Job.objects.get(),
            url="https://music.example.org/interview",
            title="Artist interview",
            text="North tried a live session and a remix.",
            byte_size=80,
            content_hash="b" * 64,
            artifact_path="unused",
        )
        item = self.client.get(self.url).json()["opportunities"][0]
        self.assertEqual(item["releaseMatches"], ["north"])
        self.assertEqual([cue["label"] for cue in item["tactics"]], ["Remix", "Live session"])
        self.assertIn("North tried", item["tactics"][0]["excerpt"])

    def test_daily_results_upsert(self) -> None:
        """Reconcile the same channel and date while preserving unknown measurements."""
        result = {
            "action": "result",
            "channel": "Radio",
            "day": "2026-02-01",
            "spendMinor": 0,
            "clicks": None,
            "listeners": None,
            "shares": None,
            "mentions": None,
            "soundUses": None,
            "playlistAdds": None,
            "impressions": None,
            "reactions": None,
        }
        self.assertEqual(self.send(result).status_code, 400)
        self.assertEqual(self.send({**result, "clicks": 0}).json()["results"][0]["clicks"], 0)
        self.assertEqual(self.send({**result, "clicks": 5}).status_code, 200)
        self.assertEqual(self.send({**result, "clicks": -1}).status_code, 400)
        self.assertIsNone(MarketingResult.objects.get().listeners)
        self.assertEqual(MarketingResult.objects.get().clicks, 5)

    def test_public_page_is_revocable_and_tracks_only_stored_services(self) -> None:
        """Keep private text out of public pages and reject unsupported redirect targets."""
        payload = {
            "action": "publish",
            "channel": "Private source",
            "key": str(uuid4()),
            "urls": [self.project.source_url],
        }
        self.assertEqual(
            self.send({**payload, "urls": ["https://invalid.example/"]}).status_code, 400
        )
        self.assertEqual(self.send(payload).status_code, 200)
        link = self.send(payload).json()["links"][0]
        dest = ListeningDestination.objects.get()
        click = reverse("marketing-click", args=[link["id"], dest.pk])
        anonymous = Client()
        page = anonymous.get(link["path"])
        self.assertContains(page, "Night &lt;Light&gt;")
        self.assertNotContains(page, "Private")
        self.assertEqual(
            anonymous.get(click + "?url=https://invalid.example/")["Location"],
            self.project.source_url,
        )
        dest.refresh_from_db()
        self.assertEqual(dest.clicks, 1)
        self.assertEqual(self.send({"action": "disable", "pageId": link["id"]}).status_code, 200)
        self.assertEqual(anonymous.get(link["path"]).status_code, 404)
        self.assertEqual(anonymous.get(click).status_code, 404)


class ModelBudgetTests(SimpleTestCase):
    """Check both structured generation transports without invoking inference."""

    def test_per_request_token_cap(self) -> None:
        """Check the marketing request budget including Claude’s adaptive thinking reserve."""
        claude = ClaudeClient("test-key", "test-model")
        ollama = OllamaClient("https://example.org", "test-model")
        copy = strategy()
        envelope = {
            "done": True,
            "model": ollama.model,
            "message": {"content": copy.model_dump_json(by_alias=True)},
        }
        with patch.object(
            ollama.opener, "open", return_value=io.BytesIO(json.dumps(envelope).encode())
        ) as transport:
            result = ollama.generate(
                {}, Strategy, task="marketing", timeout_seconds=60, max_tokens=850
            )
            self.assertEqual(copy, result.copy)
            self.assertEqual(
                json.loads(transport.call_args.args[0].data)["options"]["num_predict"], 850
            )
            transport.assert_called_once()
        message = SimpleNamespace(stop_reason="end_turn", parsed_output=copy)
        with patch.object(claude.client.messages, "parse", return_value=message) as parse:
            claude.generate({}, Strategy, task="marketing", timeout_seconds=60, max_tokens=850)
            self.assertEqual(
                parse.call_args.kwargs["max_tokens"], 850 + ClaudeClient.THINKING_TOKENS
            )
            parse.assert_called_once()
        for client in (claude, ollama):
            with self.assertRaisesMessage(DomainError, "Invalid generation token limit"):
                client.generate({}, Strategy, task="marketing", timeout_seconds=60, max_tokens=0)


class InspectionTests(SimpleTestCase):
    """Validate automatic inspection separately from real Chromium service checks."""

    def test_direct_and_wrapped_destinations(self) -> None:
        """Exclude non-public destinations and duplicates before the navigation budget."""
        url = "https://music.example.org/"
        wrapped = "https://www.bing.com/ck/a?u=a1" + base64.urlsafe_b64encode(url.encode()).decode()
        self.assertEqual(
            SearchResults(
                [
                    {"url": link}
                    for link in [
                        "https://127.0.0.1/",
                        "http://example.org",
                        wrapped,
                        url,
                        "https://bing.com/search",
                    ]
                ]
            ).destinations(),
            [url],
        )
        self.assertEqual(
            len(
                SearchResults(
                    [{"url": f"https://example.org/{i}"} for i in range(5)]
                ).destinations()
            ),
            3,
        )

    async def test_partial_automatic_inspection(self) -> None:
        """The search closes automatically and reports inaccessible pages without model calls."""
        session = BrowserSession(uuid4(), 1)
        session.current = Job(input={"automatic": True})
        session.state.emit = Mock()
        session.navigate = AsyncMock(
            side_effect=[
                ["https://first.example", "https://second.example"],
                DomainError("SOURCE_UNAVAILABLE", "Unavailable"),
                None,
            ]
        )
        await session.interact(AsyncMock(), "query")
        self.assertEqual(session.outcome, Job.Status.SUCCEEDED)
        self.assertEqual(session.navigate.await_count, 3)
        session.state.emit.assert_called_once()
