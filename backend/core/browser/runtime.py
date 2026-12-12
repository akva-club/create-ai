"""One ephemeral Chromium process per leased, bounded collection session."""

import asyncio
import base64
import hashlib
import os
import time
from pathlib import Path
from uuid import UUID, uuid4

from channels.db import database_sync_to_async
from django.conf import settings
from playwright.async_api import Browser, CDPSession, Error, Page, Route, async_playwright
from playwright.async_api import TimeoutError as PlaywrightTimeoutError
from pydantic import JsonValue

from backend.core.browser.contracts import navigation_url
from backend.core.browser.frames import FrameStore
from backend.core.browser.results import destinations
from backend.core.browser.state import SessionState
from backend.core.common.types import JsonObject
from backend.core.errors import DomainError
from backend.core.jobs.models import Job
from backend.core.jobs.services import finish


class BrowserSession:
    """Coordinate real browser actions, durable guidance, frame streaming, and cleanup."""

    def __init__(self, job_id: UUID, epoch: int) -> None:
        """Bind a fenced session and create no browser, database, or network resource yet."""
        self.job_id, self.epoch = job_id, epoch
        self.state = SessionState(job_id, epoch)
        self.frames: FrameStore | None = None
        self.stopped = asyncio.Event()
        self.current: Job | None = None
        self.outcome = Job.Status.EXPIRED
        self.requested_stop = False
        self.frame_queue: asyncio.Queue[JsonObject] = asyncio.Queue(maxsize=2)
        self.frame_number = 0
        self.cursor = {"x": 0.0, "y": 0.0}

    async def watch(self, browser: Browser) -> None:
        """Renew ownership and close Chromium promptly on cancellation or deadline."""
        while not self.stopped.is_set():
            self.current = await database_sync_to_async(self.state.observe)()
            if self.current is None or self.current.control in {"cancel", "finish"}:
                self.requested_stop = True
                if self.current is not None:
                    self.outcome = (
                        Job.Status.CANCELLED
                        if self.current.control == "cancel"
                        else Job.Status.SUCCEEDED
                    )
                    if (
                        self.outcome == Job.Status.SUCCEEDED
                        and not await database_sync_to_async(self.current.captures.exists)()
                    ):
                        self.outcome = Job.Status.CANCELLED
                self.stopped.set()
                await browser.close()
                return
            await asyncio.sleep(0.5)

    def queue_frame(self, payload: JsonObject) -> None:
        """Keep the newest protocol frame only; obsolete visual frames have no durable meaning."""
        if self.frame_queue.full():
            self.frame_queue.get_nowait()
        self.frame_queue.put_nowait(payload)

    async def stream(self, cdp: CDPSession) -> None:
        """Acknowledge CDP frames and publish at most five bounded frames per second."""
        last_sent = 0.0
        while not self.stopped.is_set():
            payload = await self.frame_queue.get()
            await cdp.send("Page.screencastFrameAck", {"sessionId": payload["sessionId"]})
            if time.monotonic() - last_sent < 0.2:
                continue
            data = payload.get("data")
            if not isinstance(data, str) or len(data) > 1400000:
                continue
            self.frame_number += 1
            if self.frames is not None:
                await self.frames.put(
                    self.job_id,
                    self.epoch,
                    base64.b64decode(data),
                    {
                        "id": self.frame_number,
                        "epoch": self.epoch,
                        "capturedAt": time.time(),
                        "width": 1280,
                        "height": 800,
                        "cursor": self.cursor,
                    },
                )
            last_sent = time.monotonic()

    async def route(self, route: Route) -> None:
        """Allow bounded public HTTPS reads through the mandatory network proxy only."""
        request = route.request
        try:
            navigation_url(request.url)
            allowed = request.url.startswith("https://") and request.method in {"GET", "HEAD"}
        except DomainError:
            allowed = False
        if allowed and request.resource_type not in {"media", "font"}:
            await route.continue_()
        else:
            await route.abort("blockedbyclient")

    async def capture(self, page: Page) -> None:
        """Write verified raw HTML atomically, then register bounded text and provenance."""
        navigation_url(page.url)
        raw = (await page.content()).encode()
        if len(raw) > 2 * 1024 * 1024:
            raise DomainError("PAGE_TOO_LARGE", "The captured page exceeds two MiB.")
        title = await page.title()
        text = (await page.locator("body").inner_text(timeout=5000))[:20000]
        digest = hashlib.sha256(raw).hexdigest()
        relative = f"{self.job_id}/{digest}.html"
        try:
            await asyncio.to_thread(self.write_artifact, relative, raw)
        except OSError as error:
            raise DomainError(
                "CAPTURE_STORAGE_UNAVAILABLE", "The browser could not save the captured page."
            ) from error
        await database_sync_to_async(self.state.capture)(
            page.url, title, text, digest, relative, len(raw)
        )

    def write_artifact(self, relative: str, raw: bytes) -> None:
        """Persist immutable bounded capture bytes without exposing filesystem paths to clients."""
        destination = Path(settings.BROWSER_ARTIFACT_ROOT) / relative
        destination.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        temporary = destination.with_suffix(f".{uuid4()}.tmp")
        try:
            with temporary.open("xb") as stream:
                stream.write(raw)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, destination)
        finally:
            temporary.unlink(missing_ok=True)

    async def navigate(self, page: Page, target: str) -> list[str] | None:
        """Open a validated target, emit actual actions, and capture available evidence."""
        url = navigation_url(target)
        await database_sync_to_async(self.state.status)(Job.Status.RUNNING)
        await database_sync_to_async(self.state.begin_navigation)(url)
        response = await page.goto(url, wait_until="domcontentloaded", timeout=20000)
        if response is None or response.status >= 400:
            raise DomainError("SOURCE_UNAVAILABLE", "The source did not return a successful page.")
        search = url.startswith("https://www.bing.com/search?")
        if search:
            results = page.locator("#b_results h2 a:visible")
            try:
                await results.first.wait_for(state="visible", timeout=6000)
            except PlaywrightTimeoutError as error:
                raise DomainError(
                    "SEARCH_BLOCKED", "The search engine returned no visible results."
                ) from error
        await self.capture(page)
        await page.mouse.move(640, 500)
        self.cursor = {"x": 640.0, "y": 500.0}
        await database_sync_to_async(self.state.emit)("pointer", self.cursor)
        await page.mouse.wheel(0, 420)
        await database_sync_to_async(self.state.emit)("scroll", {"deltaY": 420})
        if search:
            links: JsonValue = await results.evaluate_all(
                "nodes => nodes.slice(0, 5).map(a => "
                "({title: a.textContent.trim().slice(0, 200), url: a.href}))"
            )
            await database_sync_to_async(self.state.emit)("search_results", {"results": links})
            if not links:
                raise DomainError(
                    "SEARCH_BLOCKED", "The search engine returned no extractable results."
                )
            return destinations(
                links, self.current.input.get("subject", "") if self.current else ""
            )
        return None

    async def inspect_results(self, page: Page, urls: list[str]) -> None:
        """Visit original sources inside the existing sandbox, reporting partial failures."""
        completed = 0
        for url in urls:
            if not await self.wait_for_action():
                return
            try:
                await self.navigate(page, url)
                completed += 1
            except DomainError as error:
                if error.code not in {"UNSAFE_URL", "SOURCE_UNAVAILABLE", "PAGE_TOO_LARGE"}:
                    raise
                await database_sync_to_async(self.state.emit)(
                    "source_error", {"url": url, "code": error.code}
                )
            except Error:
                if self.requested_stop:
                    return
                await database_sync_to_async(self.state.emit)(
                    "source_error", {"url": url, "code": "BROWSER_UNAVAILABLE"}
                )
        if not completed:
            raise DomainError("SOURCE_UNAVAILABLE", "No original result could be inspected.")

    async def wait_for_action(self) -> bool:
        """Honor pause before every action and let the lifecycle watcher apply terminal controls."""
        while not self.stopped.is_set():
            if self.current is not None:
                if self.current.control == "pause":
                    await database_sync_to_async(self.state.status)(Job.Status.PAUSED)
                elif self.current.control not in {"cancel", "finish"}:
                    return True
            await asyncio.sleep(0.2)
        return False

    async def interact(self, page: Page, target: str) -> None:
        """Apply guidance at action boundaries; SessionState owns the durable navigation budget."""
        if not await self.wait_for_action():
            return
        reference = (
            self.current.input.get("reference") if self.current and self.current.input else None
        )
        try:
            results = await self.navigate(page, target)
        except DomainError as error:
            if not reference or error.code not in {
                "SEARCH_BLOCKED",
                "PAGE_TOO_LARGE",
                "SOURCE_UNAVAILABLE",
            }:
                raise
            await database_sync_to_async(self.state.emit)(
                "source_error", {"url": navigation_url(target), "code": error.code}
            )
            results = []
        if self.current and self.current.input and self.current.input.get("automatic"):
            if reference:
                results = list(dict.fromkeys([reference, *(results or [])]))[:3]
            if results is not None:
                await self.inspect_results(page, results)
            if not self.requested_stop:
                self.outcome = Job.Status.SUCCEEDED
            return
        await database_sync_to_async(self.state.status)(Job.Status.WAITING)
        while await self.wait_for_action():
            guidance = await database_sync_to_async(self.state.next_guidance)()
            if guidance is not None:
                key, next_target = guidance
                await database_sync_to_async(self.state.applied)(key)
                await self.navigate(page, next_target)
                await database_sync_to_async(self.state.status)(Job.Status.WAITING)
                await database_sync_to_async(self.state.completed)(key)
            else:
                await database_sync_to_async(self.state.status)(Job.Status.WAITING)
            await asyncio.sleep(0.5)

    async def run(self) -> None:
        """Own one browser lifetime, propagate explicit failures, and clean every resource."""
        job = await database_sync_to_async(self.state.observe)()
        if job is None:
            return
        self.current = job
        self.frames = FrameStore()
        tasks: list[asyncio.Task[None]] = []
        try:
            async with async_playwright() as playwright:
                browser = await playwright.chromium.launch(
                    headless=True,
                    chromium_sandbox=True,
                    env={"PATH": os.environ["PATH"], "LANG": "C.UTF-8"},
                    proxy={"server": settings.BROWSER_EGRESS_PROXY},
                    args=[
                        "--proxy-bypass-list=<-loopback>",
                        "--disable-quic",
                        "--force-webrtc-ip-handling-policy=disable_non_proxied_udp",
                    ],
                )
                try:
                    context = await browser.new_context(
                        viewport={"width": 1280, "height": 800},
                        color_scheme="dark",
                        locale="en-US",
                        accept_downloads=False,
                        service_workers="block",
                    )
                    await context.route("**/*", self.route)
                    page = await context.new_page()
                    cdp = await context.new_cdp_session(page)
                    await cdp.send("Emulation.setAutoDarkModeOverride", {"enabled": True})
                    cdp.on("Page.screencastFrame", self.queue_frame)
                    await cdp.send(
                        "Page.startScreencast",
                        {"format": "jpeg", "quality": 55, "maxWidth": 1280, "maxHeight": 800},
                    )
                    tasks = [
                        asyncio.create_task(self.watch(browser)),
                        asyncio.create_task(self.stream(cdp)),
                        asyncio.create_task(self.interact(page, str(job.input["target"]))),
                    ]
                    done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
                    for task in done:
                        task.result()
                finally:
                    self.stopped.set()
                    for task in tasks:
                        task.cancel()
                    await asyncio.gather(*tasks, return_exceptions=True)
                    await browser.close()
        except Error as error:
            if not self.requested_stop:
                raise DomainError(
                    "BROWSER_UNAVAILABLE", "Chromium could not inspect the requested source."
                ) from error
        finally:
            await self.frames.close()
        await database_sync_to_async(finish)(self.job_id, self.epoch, self.outcome)
