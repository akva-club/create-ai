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

from backend.core.browser.contracts import BrowserControl, BrowserRequest, navigation_url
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
        with self.assertRaisesMessage(DomainError, "Sign in"):
            submit(AnonymousUser(), self.request)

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

    async def test_hidden_results_cannot_be_captured_as_search_evidence(self) -> None:
        """Give the search page time to render before reading its links or saving HTML."""
        session = BrowserSession(uuid4(), 1)
        session.state.status = Mock()
        session.state.begin_navigation = Mock()
        session.capture = AsyncMock()
        page = AsyncMock()
        page.goto.return_value.status = 200
        links = Mock()
        page.locator = Mock(return_value=links)
        links.first.wait_for = AsyncMock(side_effect=PlaywrightTimeoutError("Results hidden"))
        with self.assertRaises(DomainError) as failure:
            await session.navigate(page, "Music research")
        self.assertEqual(failure.exception.code, "SEARCH_BLOCKED")
        session.capture.assert_not_called()
        links.evaluate_all.assert_not_called()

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
