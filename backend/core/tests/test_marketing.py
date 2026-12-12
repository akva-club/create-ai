"""Marketing isolation, model costs, source provenance and public listening pages."""

import base64
import io
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch
from uuid import uuid4

from django.contrib.auth.models import User
from django.http import HttpResponse
from django.test import Client, SimpleTestCase, TestCase
from django.urls import reverse

from backend.core.briefs.models import BriefRevision
from backend.core.browser.models import PageCapture
from backend.core.browser.results import destinations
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
    Placement,
)
from backend.core.projects.models import Project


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
        rows = self.client.get(self.url).json()["opportunities"]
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
        """Both clients must forward the reduced marketing cap to their provider."""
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
            self.assertEqual(parse.call_args.kwargs["max_tokens"], 850)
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
            destinations(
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
            ),
            [url],
        )
        self.assertEqual(
            len(destinations([{"url": f"https://example.org/{i}"} for i in range(5)])), 3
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
