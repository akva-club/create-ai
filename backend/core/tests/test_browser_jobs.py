"""Isolated concurrency and access invariants; no live provider success is implied."""

import asyncio
import pickle
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

from django.contrib.auth.models import AnonymousUser, User
from django.db import connections
from django.test import SimpleTestCase, TransactionTestCase, override_settings
from django.utils import timezone
from playwright.async_api import TimeoutError as PlaywrightTimeoutError

from backend.core.browser.contracts import (
    BrowserControl,
    BrowserRequest,
    google_search,
    navigation_url,
)
from backend.core.browser.results import SearchResults
from backend.core.browser.runtime import BrowserSession
from backend.core.browser.state import SessionState
from backend.core.errors import DomainError
from backend.core.jobs.dispatch import recover, reserve_publication
from backend.core.jobs.models import Job, JobCommand, Outbox
from backend.core.jobs.services import claim, control, finish, owned, submit


class BrowserJobTests(TransactionTestCase):
    """Exercise real PostgreSQL transactions without browser or model substitutes."""

    def setUp(self) -> None:
        """Create isolated passwordless account fixtures for access-control checks."""
        self.owner = User.objects.create_user(username="browser-owner", password=None)
        self.other = User.objects.create_user(username="browser-other", password=None)
        self.request = BrowserRequest(target="https://example.com", key=uuid4())

    def test_domain_errors_preserve_codes_across_worker_serialization(self) -> None:
        """Keep typed public failures intact when Celery serializes a worker exception."""
        restored = pickle.loads(
            pickle.dumps(DomainError("SOURCE_UNAVAILABLE", "Source unavailable."))
        )
        self.assertEqual(restored.code, "SOURCE_UNAVAILABLE")
        self.assertEqual(str(restored), "Source unavailable.")

    def test_concurrent_submission_has_one_job_and_outbox(self) -> None:
        """Competing client retries must reserve capacity and persist work exactly once."""

        def send(_: int) -> str:
            """Submit on an independent database connection and release its resources."""
            try:
                return str(submit(self.owner, self.request).id)
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(send, range(2)))
        self.assertEqual(len(set(results)), 1)
        self.assertEqual(Job.objects.count(), 1)
        self.assertEqual(Outbox.objects.count(), 1)
        self.assertEqual(Job.objects.get().events.count(), 1)

    def test_conflicting_submission_and_ownership(self) -> None:
        """A reused key cannot change work and another account cannot read its state."""
        job = submit(self.owner, self.request)
        with self.assertRaisesMessage(DomainError, "different request"):
            submit(self.owner, BrowserRequest(target="another query", key=self.request.key))
        with self.assertRaisesMessage(DomainError, "not found"):
            owned(self.other, job.id)
        with self.assertRaises(DomainError) as missing_session:
            submit(AnonymousUser(), self.request)
        self.assertEqual(missing_session.exception.code, "AUTH_REQUIRED")

    def test_cancel_before_delivery_prevents_execution(self) -> None:
        """Cancelling queued work must survive delayed or duplicate broker delivery."""
        job = submit(self.owner, self.request)
        result = control(self.owner, job.id, BrowserControl(action="cancel", epoch=0, key=uuid4()))
        self.assertEqual(result.status, Job.Status.CANCELLED)
        self.assertIsNone(claim(job.id))
        self.assertIsNone(reserve_publication())

    def test_control_replay_cannot_reapply_old_pause(self) -> None:
        """Replaying a previously acknowledged command cannot undo a later command."""
        job = submit(self.owner, self.request)
        epoch = claim(job.id)
        pause = BrowserControl(action="pause", epoch=epoch, key=uuid4())
        control(self.owner, job.id, pause)
        control(self.owner, job.id, BrowserControl(action="resume", epoch=epoch, key=uuid4()))
        replayed = control(self.owner, job.id, pause)
        self.assertEqual(replayed.control, "resume")
        self.assertEqual(JobCommand.objects.count(), 2)

    def test_recovery_fences_late_worker_and_preserves_job(self) -> None:
        """An expired owner cannot commit a result after the same durable job is recovered."""
        job = submit(self.owner, self.request)
        epoch = claim(job.id)
        self.assertIsNotNone(epoch)
        Job.objects.filter(pk=job.id).update(lease_until=timezone.now() - timedelta(seconds=1))
        recover()
        finish(job.id, epoch, Job.Status.SUCCEEDED)
        job.refresh_from_db()
        self.assertEqual(job.status, Job.Status.QUEUED)
        self.assertGreater(job.epoch, epoch)
        SessionState(job.id, epoch).capture(
            "https://example.com", "Late", "Late", "a" * 64, "late.html", 4
        )
        self.assertFalse(job.captures.exists())
        with self.assertRaisesMessage(DomainError, "Refresh"):
            control(self.owner, job.id, BrowserControl(action="pause", epoch=epoch, key=uuid4()))

    @override_settings(BROWSER_MAX_RUNNING=1)
    def test_duplicate_delivery_and_global_capacity(self) -> None:
        """Only one epoch can run, and the second account waits for configured capacity."""
        first = submit(self.owner, self.request)
        second = submit(self.other, BrowserRequest(target="second query", key=uuid4()))
        self.assertEqual(claim(first.id), 1)
        self.assertIsNone(claim(first.id))
        self.assertIsNone(claim(second.id))
        finish(first.id, 1, Job.Status.CANCELLED)
        self.assertEqual(claim(second.id), 1)

    def test_one_account_cannot_occupy_multiple_browser_slots(self) -> None:
        """Keep another slot available for other users while one account has queued references."""
        first = submit(self.owner, self.request)
        second = submit(self.owner, BrowserRequest(target="second reference", key=uuid4()))
        self.assertEqual(claim(first.id), 1)
        self.assertIsNone(claim(second.id))

    def test_guidance_is_applied_once_and_in_order(self) -> None:
        """Separate durable receipt from application without replaying an applied reference."""
        job = submit(self.owner, self.request)
        epoch = claim(job.id)
        key = uuid4()
        command = BrowserControl(
            action="guide", epoch=epoch, key=key, target="https://www.python.org"
        )
        control(self.owner, job.id, command)
        control(self.owner, job.id, command)
        state = SessionState(job.id, epoch)
        self.assertEqual(state.next_guidance(), (key, command.target))
        state.applied(key)
        state.completed(key)
        self.assertIsNone(state.next_guidance())
        self.assertEqual(job.commands.count(), 1)

    def test_expired_lease_prevents_all_worker_writes_before_reconciliation(self) -> None:
        """Reject stale worker writes even before the dispatcher increments the execution epoch."""
        job = submit(self.owner, self.request)
        epoch = claim(job.id)
        self.assertIsNotNone(epoch)
        state = SessionState(job.id, epoch)
        key = uuid4()
        control(
            self.owner,
            job.id,
            BrowserControl(
                action="guide",
                epoch=epoch,
                key=key,
                target="https://www.python.org",
            ),
        )
        sequence = Job.objects.get(pk=job.id).event_sequence
        Job.objects.filter(pk=job.id).update(lease_until=timezone.now() - timedelta(seconds=1))
        state.status(Job.Status.PAUSED)
        state.emit("pointer", {"x": 1})
        state.applied(key)
        state.completed(key)
        state.capture("https://example.com", "Late", "Late", "a" * 64, "late.html", 4)
        with self.assertRaisesMessage(DomainError, "no longer owns"):
            state.begin_navigation("https://example.com")
        finish(job.id, epoch, Job.Status.SUCCEEDED)
        job.refresh_from_db()
        command = job.commands.get(key=key)
        self.assertEqual(job.status, Job.Status.RUNNING)
        self.assertEqual(job.event_sequence, sequence)
        self.assertIsNone(command.applied_at)
        self.assertIsNone(command.completed_at)
        self.assertFalse(job.captures.exists())
        self.assertEqual(job.navigation_count, 0)
        recover()
        job.refresh_from_db()
        self.assertEqual(job.status, Job.Status.QUEUED)

    def test_deadline_prevents_success_and_capture_with_a_valid_lease(self) -> None:
        """Expire the original operation instead of accepting work after its total time budget."""
        job = submit(self.owner, self.request)
        epoch = claim(job.id)
        self.assertIsNotNone(epoch)
        Job.objects.filter(pk=job.id).update(deadline=timezone.now() - timedelta(seconds=1))
        SessionState(job.id, epoch).capture(
            "https://example.com",
            "Late",
            "Late",
            "a" * 64,
            "late.html",
            4,
        )
        finish(job.id, epoch, Job.Status.SUCCEEDED)
        job.refresh_from_db()
        self.assertEqual(job.status, Job.Status.EXPIRED)
        self.assertFalse(job.captures.exists())

    def test_navigation_rejects_private_and_non_https_destinations(self) -> None:
        """Reject dangerous explicit destinations before they consume a browser slot."""
        for target in [
            "https://127.0.0.1",
            "https://[::1]",
            "https://169.254.169.254/",
            "https://localhost",
            "http://example.com",
            "https://example.com:5432",
            "https://user:pass@example.com",
        ]:
            with self.subTest(target=target), self.assertRaises(DomainError):
                navigation_url(target)
        self.assertTrue(
            navigation_url("creator research").startswith("https://www.bing.com/search?")
        )


class BrowserSessionTests(SimpleTestCase):
    """Verify action boundaries with an isolated browser dependency and no live navigation."""

    def test_google_results_keep_only_original_public_destinations(self) -> None:
        """Validate both Google link formats, deduplicating after unwrapping."""
        self.assertEqual(
            SearchResults(
                [
                    {"url": "https://www.google.com/url?q=https%3A%2F%2Fmusic.example%2Fbio"},
                    {"url": "https://music.example/bio"},
                    {"url": "https://www.google.com/url?url=https%3A%2F%2F127.0.0.1%2F"},
                    {"url": "https://www.google.com/url?url=https%3A%2F%2Fartist.example%2F"},
                    {"url": google_search("unrelated")},
                ]
            ).destinations(),
            ["https://music.example/bio", "https://artist.example/"],
        )

    def test_long_query_does_not_spend_visits_on_matches_for_nu_alone(self) -> None:
        """Check later results for music relevance before allocating automatic visits."""
        self.assertEqual(
            SearchResults(
                [
                    {"url": f"https://dictionary.example/nu/{index}", "title": "Nu definition"}
                    for index in range(5)
                ]
                + [
                    {"url": "https://music.example/", "snippet": "Nu metal bands"},
                    {"url": "https://music.example/playlists"},
                ],
                query="Nu metal and alternative metal playlist submissions United States",
            ).destinations(),
            ["https://music.example/", "https://music.example/playlists"],
        )

    def test_viewer_links_exclude_private_redirects_and_search_snippets(self) -> None:
        """Only publish a direct source and its title after validating the destination."""
        results = SearchResults(
            [
                {"url": "https://www.google.com/url?q=https%3A%2F%2F127.0.0.1%2F"},
                {
                    "url": "https://www.google.com/url?q=https%3A%2F%2Fmusic.example%2Fbio",
                    "title": "Biography",
                    "snippet": "Preview text",
                },
                {"url": "https://music.example/bio"},
            ]
        )
        self.assertEqual(
            results.event(),
            {"results": [{"url": "https://music.example/bio", "title": "Biography"}]},
        )

    async def test_google_challenge_reports_activity_without_capturing_it(self) -> None:
        """Show the live pointer before results exist and reject verification pages."""
        session = BrowserSession(uuid4(), 1)
        session.state = Mock()
        session.capture = AsyncMock()
        page = AsyncMock(url="https://www.google.com/sorry/index")
        page.goto.return_value.status = 200
        with self.assertRaises(DomainError) as failure:
            await session.navigate(page, google_search("Music research"))
        self.assertEqual(failure.exception.code, "SEARCH_BLOCKED")
        session.capture.assert_not_awaited()
        session.state.emit.assert_called_once_with("pointer", session.cursor)
        self.assertEqual(
            page.mouse.move.await_args.args, (session.cursor["x"], session.cursor["y"])
        )

    async def test_google_search_points_to_rendered_headings_around_scroll(self) -> None:
        """Positions and scroll events describe actions measured on the page."""
        session = BrowserSession(uuid4(), 1)
        session.state = Mock()
        session.capture = AsyncMock()
        page = AsyncMock(url=google_search("Music research"))
        page.goto.return_value.status = 200
        links = AsyncMock()
        links.or_ = Mock(return_value=links)
        links.count.return_value = 0
        page.locator = Mock(return_value=links)
        links.evaluate_all.side_effect = [
            [230, 120],
            [310, 540],
            [{"title": "Music", "url": "https://music.example/"}],
        ]
        page.evaluate.side_effect = [[0, 420], 400, ["Results", "Music"]]
        self.assertEqual(await session.navigate(page, page.url), ["https://music.example/"])
        self.assertIn("h3:visible", page.locator.call_args_list[0].args[0])
        self.assertEqual(
            [move.args for move in page.mouse.move.await_args_list[1:]], [(230, 120), (310, 540)]
        )
        page.mouse.wheel.assert_awaited_once_with(0, 420)
        session.state.emit.assert_any_call("scroll", {"deltaY": 400})
        session.state.emit.assert_any_call("pointer", {"x": 310, "y": 540})

    async def test_unwritable_storage_does_not_register_a_capture(self) -> None:
        """Report a storage failure with the original cause and no public filesystem details."""
        session = BrowserSession(uuid4(), 1)
        session.state.capture = Mock()
        session.write_artifact = Mock(side_effect=PermissionError("/private/path"))
        page = AsyncMock(url="https://music.example/")
        page.content.return_value = "<body>Music</body>"
        page.locator = Mock(return_value=AsyncMock())
        page.locator.return_value.inner_text.return_value = "Music"
        with self.assertRaises(DomainError) as failure:
            await session.capture(page)
        self.assertEqual(failure.exception.code, "CAPTURE_STORAGE_UNAVAILABLE")
        self.assertIsInstance(failure.exception.__cause__, PermissionError)
        self.assertNotIn("/private/path", failure.exception.message)
        session.state.capture.assert_not_called()

    async def test_video_capture_excludes_the_rest_of_the_watch_page(self) -> None:
        """Only the recording's own metadata may contribute evidence or consume storage."""
        session = BrowserSession(uuid4(), 1)
        session.state = Mock()
        session.write_artifact = Mock()
        page = AsyncMock(url="https://www.youtube.com/watch?v=abcdefghijk")
        page.title.return_value = "An independent mix"
        video = AsyncMock()
        markup = '<meta name="description" content="Music"><section>The recording</section>'
        video.evaluate.return_value = [markup, "The recording\nMusic"]
        await session.capture(page, video=video)
        page.content.assert_not_awaited()
        self.assertEqual(session.write_artifact.call_args.args[1], markup.encode())
        self.assertEqual(session.state.capture.call_args.args[2], "The recording\nMusic")
        self.assertEqual(
            session.state.capture.call_args.kwargs["parser_version"], "youtube-metadata-v1"
        )

    async def test_static_page_keeps_its_last_frame(self) -> None:
        """A quick second paint must still replace an initial blank page in the viewer."""
        session = BrowserSession(uuid4(), 1)
        session.frames = AsyncMock()
        cdp = AsyncMock()
        task = asyncio.create_task(session.stream(cdp))
        try:
            async with asyncio.timeout(2):
                for index, data in enumerate(("YQ==", "Yg=="), start=1):
                    session.queue_frame({"sessionId": index, "data": data})
                    while session.frames.put.await_count < index:
                        await asyncio.sleep(0.01)
            self.assertEqual(session.frames.put.await_args.args[2], b"b")
            self.assertEqual(cdp.send.await_count, 2)
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    async def test_hidden_results_cannot_be_captured_as_search_evidence(self) -> None:
        """Give the search page time to render before reading its links or saving HTML."""
        session = BrowserSession(uuid4(), 1)
        session.state = Mock()
        session.capture = AsyncMock()
        page = AsyncMock(url=navigation_url("Music research"))
        page.goto.return_value.status = 200
        page.evaluate.return_value = ["Music", "Search"]
        links = Mock()
        links.or_.return_value = links
        links.count = AsyncMock(return_value=0)
        page.locator = Mock(return_value=links)
        links.first.wait_for = AsyncMock(side_effect=PlaywrightTimeoutError("Results hidden"))
        with self.assertRaises(DomainError) as failure:
            await session.navigate(page, "Music research")
        self.assertEqual(failure.exception.code, "SEARCH_UNAVAILABLE")
        session.capture.assert_not_called()
        links.evaluate_all.assert_not_called()

    async def test_access_denied_and_empty_results_are_distinct(self) -> None:
        """Neither an access barrier nor a no-match page supplies search evidence."""
        session = BrowserSession(uuid4(), 1)
        session.state = Mock()
        session.review = AsyncMock()
        session.capture = AsyncMock()
        page = AsyncMock(url=navigation_url("Music research"))
        links = AsyncMock()
        links.or_ = Mock(return_value=links)
        page.locator = Mock(return_value=links)
        for status, markers, text, expected in (
            (403, 0, "", "SEARCH_BLOCKED"),
            (429, 0, "", "SEARCH_BLOCKED"),
            (200, 1, "Continue", "SEARCH_BLOCKED"),
            (200, 0, "One last step to finish your search", "SEARCH_BLOCKED"),
            (200, 0, "There are no results for this music", "SEARCH_NO_RESULTS"),
        ):
            with self.subTest(status=status, text=text), self.assertRaises(DomainError) as failure:
                links.count.return_value = markers
                page.goto.return_value.status = status
                page.evaluate.return_value = ["Search", text]
                await session.navigate(page, "Music research")
            self.assertEqual(failure.exception.code, expected)
        session.capture.assert_not_awaited()
        links.evaluate_all.assert_not_awaited()

    async def test_source_challenge_never_becomes_an_opportunity(self) -> None:
        """A third-party verification page can return HTTP 200 without providing evidence."""
        session = BrowserSession(uuid4(), 1)
        session.state = Mock()
        session.review = AsyncMock()
        session.capture = AsyncMock()
        page = AsyncMock(url="https://music.example/")
        page.goto.return_value.status = 200
        page.locator = Mock(return_value=AsyncMock())
        page.locator.return_value.count.return_value = 0
        page.evaluate.return_value = ["Security check", "Please verify you are human to continue"]
        with self.assertRaises(DomainError) as failure:
            await session.navigate(page, page.url)
        self.assertEqual(failure.exception.code, "SOURCE_BLOCKED")
        session.capture.assert_not_awaited()

    async def test_wikipedia_article_uses_paragraphs_and_excludes_large_page_chrome(self) -> None:
        """Only rendered article paragraphs consume the Wikipedia capture budget."""
        session = BrowserSession(uuid4(), 1)
        session.state = Mock()
        session.review = AsyncMock()
        session.write_artifact = Mock()
        page = AsyncMock(url="https://en.wikipedia.org/wiki/Music")
        page.goto.return_value.status = 200
        page.title.return_value = "Music"
        page.evaluate.return_value = ["Music", "Contents"]
        article = AsyncMock()
        page.locator = Mock(return_value=article)
        article.count.return_value = 0
        article.evaluate_all.return_value = ["<p>Music article</p>", "Music article"]
        await session.navigate(page, page.url)
        page.content.assert_not_called()
        self.assertIn("#mw-content-text", page.locator.call_args_list[0].args[0])
        self.assertEqual(session.state.capture.call_args.args[2], "Music article")
        self.assertEqual(
            session.state.capture.call_args.kwargs["parser_version"], "wikipedia-paragraphs-v1"
        )

    async def test_blocked_search_still_inspects_the_independent_artist_reference(self) -> None:
        """A failed search must not discard an explicitly scheduled artist page."""
        session = BrowserSession(uuid4(), 1)
        reference = "https://en.wikipedia.org/wiki/Music"
        session.current = Job(input={"automatic": True, "reference": reference})
        session.state = Mock()
        session.navigate = AsyncMock(side_effect=[DomainError("SEARCH_BLOCKED", "Blocked"), None])
        page = AsyncMock()
        await session.interact(page, google_search("Music"))
        session.navigate.assert_awaited_with(page, reference)
        self.assertEqual(session.outcome, Job.Status.SUCCEEDED)

    async def test_manual_search_accepts_a_direct_link_after_verification(self) -> None:
        """Persist a recoverable failure and checkpoint the next user-supplied reference."""
        session = BrowserSession(uuid4(), 1)
        session.current = Job(input={})
        session.state = Mock()
        key, url = uuid4(), "https://music.example/"
        session.state.next_guidance.return_value = (key, url)
        session.wait_for_action = AsyncMock(side_effect=[True, True, False])
        session.navigate = AsyncMock(side_effect=[DomainError("SEARCH_BLOCKED", "Blocked"), None])
        page = AsyncMock()
        await session.interact(page, "Music")
        session.state.emit.assert_called_once_with(
            "source_error",
            {"url": navigation_url("Music"), "code": "SEARCH_BLOCKED", "message": "Blocked"},
        )
        session.navigate.assert_awaited_with(page, url)
        session.state.completed.assert_called_once_with(key)
        session.state.status.assert_called_with(Job.Status.WAITING)

    async def test_automatic_search_without_reference_reports_a_real_failure(self) -> None:
        """Automatic work must release the worker without pretending the challenge was read."""
        session = BrowserSession(uuid4(), 1)
        session.current = Job(input={"automatic": True})
        session.navigate = AsyncMock(side_effect=DomainError("SEARCH_BLOCKED", "Blocked"))
        with self.assertRaisesMessage(DomainError, "Blocked"):
            await session.interact(AsyncMock(), "Music")
        session.navigate.assert_awaited_once()

    async def test_pause_before_delivery_prevents_initial_navigation(self) -> None:
        """Honor a queued pause before opening the first page, then continue on resume."""
        session = BrowserSession(uuid4(), 1)
        session.current = Job(control="pause")
        session.state.status = Mock()
        session.navigate = AsyncMock(side_effect=lambda *_: session.stopped.set())
        page = AsyncMock()
        task = asyncio.create_task(session.interact(page, "https://example.com"))
        try:
            await asyncio.sleep(0.1)
            session.navigate.assert_not_called()
            session.current.control = "resume"
            await asyncio.wait_for(task, timeout=1.5)
            session.navigate.assert_awaited_once_with(page, "https://example.com")
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
