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
from playwright.async_api import Browser, CDPSession, Error, Locator, Page, Route, async_playwright
from playwright.async_api import TimeoutError as PlaywrightTimeoutError
from pydantic import JsonValue

from backend.core.browser.contracts import BING_SEARCH, GOOGLE_SEARCH, navigation_url
from backend.core.browser.frames import FrameStore
from backend.core.browser.pages import SEARCH_BARRIER, check_page, check_response, wikipedia_article
from backend.core.browser.results import SearchResults
from backend.core.browser.state import SessionState
from backend.core.common.types import JsonObject
from backend.core.errors import DomainError
from backend.core.jobs.models import Job
from backend.core.jobs.services import finish

VIEWPORT_WIDTH, VIEWPORT_HEIGHT = 1280, 800
PAGE_ERRORS = {"SOURCE_BLOCKED", "SOURCE_UNAVAILABLE", "PAGE_TOO_LARGE", "UNSAFE_URL"}
SEARCH_ERRORS = {"SEARCH_BLOCKED", "SEARCH_NO_RESULTS", "SEARCH_UNAVAILABLE"}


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
            # Keep the trailing frame when a page finishes painting within one interval.
            await asyncio.sleep(max(0, last_sent + 0.2 - time.monotonic()))
            for _ in range(self.frame_queue.qsize()):
                await cdp.send("Page.screencastFrameAck", {"sessionId": payload["sessionId"]})
                payload = self.frame_queue.get_nowait()
            await cdp.send("Page.screencastFrameAck", {"sessionId": payload["sessionId"]})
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
                        "width": VIEWPORT_WIDTH,
                        "height": VIEWPORT_HEIGHT,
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

    async def capture(
        self, page: Page, *, video: Locator | None = None, article: Locator | None = None
    ) -> None:
        """Write verified raw HTML atomically, then register bounded text and provenance."""
        url = navigation_url(page.url)
        if video is not None:
            # Some watch layouts move the description out of the visible metadata panel.
            markup, text = await video.evaluate(
                """node => {
                    const preview = node.querySelector('#description-inline-expander')?.innerText
                        ? null : document.head.querySelector('meta[name="description"]')
                    return [(preview?.outerHTML ?? '') + node.outerHTML,
                        [node.innerText, preview?.content].filter(Boolean).join('\\n')]
                }""",
                timeout=5000,
            )
            raw = markup.encode()
            parser = "youtube-metadata-v1"
        elif article is not None:
            markup, text = await article.evaluate_all(
                r"""nodes => {
                    const paragraphs = nodes.slice(0, 80).filter(node => node.innerText.trim())
                    return [paragraphs.map(node => node.outerHTML).join('\n'),
                        paragraphs.map(node => node.innerText).join('\n')]
                }"""
            )
            raw = markup.encode()
            parser = "wikipedia-paragraphs-v1"
        else:
            raw = (await page.content()).encode()
            parser = "page-text-v1"
        if len(raw) > 2 * 1024 * 1024:
            raise DomainError("PAGE_TOO_LARGE", "The captured page exceeds two MiB.")
        title = await page.title()
        if video is None and article is None:
            text = await page.locator("body").inner_text(timeout=5000)
        if not text.strip():
            raise DomainError("SOURCE_UNAVAILABLE", "The page contained no readable text.")
        if page.url != url:
            raise DomainError("SOURCE_UNAVAILABLE", "The page changed during capture.")
        digest = hashlib.sha256(raw).hexdigest()
        relative = f"{self.job_id}/{digest}.html"
        try:
            await asyncio.to_thread(self.write_artifact, relative, raw)
        except OSError as error:
            raise DomainError(
                "CAPTURE_STORAGE_UNAVAILABLE", "The browser could not save the captured page."
            ) from error
        await database_sync_to_async(self.state.capture)(
            url, title, text[:20000], digest, relative, len(raw), parser_version=parser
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

    async def point(self, page: Page, x: float, y: float) -> None:
        """Publish the actual Chromium position even when no new frame is painted."""
        if self.cursor == {"x": x, "y": y}:
            return
        await page.mouse.move(x, y, steps=6)
        self.cursor = {"x": x, "y": y}
        await database_sync_to_async(self.state.emit)("pointer", self.cursor)

    async def point_at(self, page: Page, content: Locator, *, last: bool = False) -> None:
        """Move to a measured heading or passage within the current Chromium viewport."""
        point = await content.evaluate_all(
            """(nodes, last) => {
                const boxes = nodes.slice(0, 40).map(node => node.getBoundingClientRect())
                    .filter(r => r.width && r.height && r.left >= 0 && r.left < innerWidth
                        && r.top >= 0 && r.top < innerHeight)
                const box = boxes.at(last ? -1 : 0)
                return box && [Math.min(box.left + Math.min(box.width * .3, 140), innerWidth - 1),
                    Math.min(box.top + Math.min(box.height * .5, 64), innerHeight - 1)]
            }""",
            last,
        )
        if point:
            await self.point(page, *point)

    async def review(self, page: Page, content: Locator) -> None:
        """Follow real content across a bounded scroll and let the viewer see both positions."""
        await self.point_at(page, content)
        await asyncio.sleep(0.4)
        start, remaining = await page.evaluate(
            "[scrollY, document.documentElement.scrollHeight - innerHeight - scrollY]"
        )
        if remaining > 0:
            await page.mouse.wheel(0, min(420, remaining))
            # The wheel call returns before the compositor applies the scroll.
            await asyncio.sleep(0.25)
            moved = await page.evaluate("scrollY") - start
            if moved:
                await database_sync_to_async(self.state.emit)("scroll", {"deltaY": moved})
        await self.point_at(page, content, last=True)
        await asyncio.sleep(0.45)

    async def search_links(self, page: Page, google: bool) -> JsonValue:
        """Inspect visible result headings only. A challenge page supplies no evidence."""
        selector = (
            ":is(#search, #rso, #main) a[href] h3:visible"
            if google
            else ":is(#b_results, main .b_algo) h2 a[href]:visible, "
            "#b_results .b_algo a[href] h2:visible"
        )
        results = page.locator(selector)
        try:
            await results.or_(page.locator(SEARCH_BARRIER)).first.wait_for(
                state="visible", timeout=12000
            )
        except PlaywrightTimeoutError as error:
            await check_page(page, search=True)
            raise DomainError(
                "SEARCH_UNAVAILABLE", "The search page did not display readable results in time."
            ) from error
        await self.review(page, results)
        await check_page(page, search=True)
        links: JsonValue = await results.evaluate_all(
            """nodes => nodes.slice(0, 10).map(node => {
                const snippet = node.closest('.b_algo')?.querySelector('.b_caption p')
                return {
                    title: node.innerText.trim().slice(0, 200),
                    url: node.closest('a').href,
                    snippet: snippet?.checkVisibility({visibilityProperty: true})
                        ? snippet.innerText.slice(0, 350) : ''
                }
            })"""
        )
        if not links:
            raise DomainError(
                "SEARCH_UNAVAILABLE", "Chromium could not read links on the search page."
            )
        return links

    async def navigate(self, page: Page, target: str) -> list[str] | None:
        """Open a validated target, emit actual actions, and capture available evidence."""
        url = navigation_url(target)
        await database_sync_to_async(self.state.status)(Job.Status.RUNNING)
        await database_sync_to_async(self.state.begin_navigation)(url)
        await self.point(page, VIEWPORT_WIDTH / 3, 64)
        try:
            response = await page.goto(url, wait_until="domcontentloaded", timeout=20000)
        except PlaywrightTimeoutError as error:
            raise DomainError("SOURCE_UNAVAILABLE", "The page took too long to open.") from error
        except Error as error:
            if self.requested_stop or page.is_closed():
                raise
            raise DomainError("SOURCE_UNAVAILABLE", "Chromium could not open this page.") from error
        if response is None:
            raise DomainError("SOURCE_UNAVAILABLE", "The source did not return a page.")
        google = url.startswith(GOOGLE_SEARCH)
        search = google or url.startswith(BING_SEARCH)
        check_response(page.url, response.status, search=search)
        if search:
            links = await self.search_links(page, google)
            request = self.current.input if self.current else {}
            results = SearchResults(
                links,
                request.get("subject", ""),
                query=target if request.get("automatic") and target != url else "",
            )
            destinations = results.destinations()
            if not destinations:
                raise DomainError("SEARCH_NO_RESULTS", "No public result matched the search terms.")
            await self.capture(page)
            await database_sync_to_async(self.state.emit)("search_results", results.event())
            return destinations
        video = article = None
        if wikipedia_article(page.url):
            article = page.locator(
                "#mw-content-text .mw-parser-output > p:visible, "
                "#mw-content-text .mw-parser-output > section > p:visible"
            )
            content = article
        elif page.url.startswith("https://www.youtube.com/watch?"):
            video = page.locator("ytd-watch-metadata, #above-the-fold").first
            content = video.locator("h1:visible, #description:visible")
        else:
            content = page.locator("h1:visible, h2:visible, p:visible")
        if video is not None or article is not None:
            try:
                await content.first.wait_for(timeout=6000)
            except PlaywrightTimeoutError as error:
                await check_page(page, search=False)
                raise DomainError("SOURCE_UNAVAILABLE", "The page content did not load.") from error
        await self.review(page, content)
        await check_page(page, search=False)
        await self.capture(page, video=video, article=article)
        return None

    async def report_failure(self, target: str, error: DomainError) -> None:
        """Expose a skipped page and its public reason without persisting challenge content."""
        await database_sync_to_async(self.state.emit)(
            "source_error",
            {"url": navigation_url(target), "code": error.code, "message": error.message},
        )

    async def inspect_results(self, page: Page, urls: list[str]) -> None:
        """Visit original sources inside the existing sandbox, reporting partial failures."""
        completed = 0
        blocked = 0
        for url in urls:
            if not await self.wait_for_action():
                return
            try:
                await self.navigate(page, url)
                completed += 1
            except DomainError as error:
                if error.code not in PAGE_ERRORS:
                    raise
                blocked += int(error.code == "SOURCE_BLOCKED")
                await self.report_failure(url, error)
            except Error:
                if self.requested_stop:
                    return
                await database_sync_to_async(self.state.emit)(
                    "source_error", {"url": url, "code": "BROWSER_UNAVAILABLE"}
                )
        if urls and blocked == len(urls):
            raise DomainError("SOURCE_BLOCKED", "All selected pages denied access to Chromium.")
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
        if self.current and self.current.input and self.current.input.get("automatic"):
            reference = self.current.input.get("reference")
            try:
                results = await self.navigate(page, target)
            except DomainError as error:
                if not reference or error.code not in SEARCH_ERRORS | PAGE_ERRORS:
                    raise
                await self.report_failure(target, error)
                results = []
            if reference:
                results = list(dict.fromkeys([reference, *(results or [])]))[:3]
            if results is not None:
                await self.inspect_results(page, results)
            if not self.requested_stop:
                self.outcome = Job.Status.SUCCEEDED
            return
        await self.manual_step(page, target)
        while await self.wait_for_action():
            guidance = await database_sync_to_async(self.state.next_guidance)()
            if guidance is not None:
                key, next_target = guidance
                await database_sync_to_async(self.state.applied)(key)
                await self.manual_step(page, next_target)
                await database_sync_to_async(self.state.completed)(key)
            else:
                await database_sync_to_async(self.state.status)(Job.Status.WAITING)
            await asyncio.sleep(0.5)

    async def manual_step(self, page: Page, target: str) -> None:
        """Keep guided research open for another reference after a recoverable page failure."""
        try:
            await self.navigate(page, target)
        except DomainError as error:
            if error.code not in SEARCH_ERRORS | PAGE_ERRORS:
                raise
            await self.report_failure(target, error)
        await database_sync_to_async(self.state.status)(Job.Status.WAITING)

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
                        viewport={"width": VIEWPORT_WIDTH, "height": VIEWPORT_HEIGHT},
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
                        {
                            "format": "jpeg",
                            "quality": 55,
                            "maxWidth": VIEWPORT_WIDTH,
                            "maxHeight": VIEWPORT_HEIGHT,
                        },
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
