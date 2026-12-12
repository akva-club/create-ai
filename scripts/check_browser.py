"""Verify real HTTP, WebSockets, Redis, and Chromium using an isolated PostgreSQL database."""

from __future__ import annotations

import contextlib
import json
import os
import signal
import subprocess
import sys
import tempfile
import time
from collections.abc import Iterator
from http.client import HTTPConnection
from http.cookiejar import Cookie
from pathlib import Path
from typing import TYPE_CHECKING
from urllib.error import URLError
from urllib.parse import urlsplit
from uuid import uuid4

import django
from django.conf import settings
from django.db import connection, connections
from django.test import Client
from django.test.runner import DiscoverRunner
from websockets.exceptions import ConnectionClosed, InvalidStatus
from websockets.sync.client import connect

from scripts.http_client import HttpClient

if TYPE_CHECKING:
    from django.contrib.auth.models import User


def account_client(user: User, address: str) -> tuple[HttpClient, str]:
    """Use a persisted isolated session fixture over HTTP; this does not verify OAuth."""
    fixture = Client()
    fixture.force_login(user)
    key = fixture.cookies["sessionid"].value
    client = HttpClient(address, timeout_seconds=3)
    client.cookies.set_cookie(
        Cookie(
            version=0,
            name="sessionid",
            value=key,
            port=None,
            port_specified=False,
            domain="127.0.0.1",
            domain_specified=False,
            domain_initial_dot=False,
            path="/",
            path_specified=True,
            secure=False,
            expires=None,
            discard=True,
            comment=None,
            comment_url=None,
            rest={"HttpOnly": None},
        )
    )
    client.request("/api/session/")
    return client, key


def wait_state(client: HttpClient, identifier: str, expected: str, timeout: float = 35) -> dict:
    """Poll actual HTTP state with a deadline, failing explicitly on a terminal error."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        result = client.request(f"/api/browser/{identifier}/")
        if result.body.get("status") == expected:
            return result.body
        if result.body.get("status") in {"FAILED", "EXPIRED"}:
            raise RuntimeError(
                f"Browser failed: {result.body.get('code')}: {result.body.get('message')}"
            )
        time.sleep(0.2)
    raise TimeoutError(f"Browser did not reach {expected}.")


def command(client: HttpClient, identifier: str, epoch: int, action: str, target: str = "") -> None:
    """Submit an actual CSRF-protected lifecycle command and require successful acknowledgement."""
    result = client.request(
        f"/api/browser/{identifier}/",
        method="POST",
        payload={
            "epoch": epoch,
            "action": action,
            "key": str(uuid4()),
            "target": target,
        },
    )
    if result.status != 200:
        raise RuntimeError(f"Browser command failed: {result.body}")


@contextlib.contextmanager
def processes(environment: dict[str, str], queue: str, log: Path) -> Iterator[int]:
    """Own real ASGI, dispatcher, and worker subprocesses with bounded group cleanup."""
    commands = [
        [
            sys.executable,
            "-m",
            "uvicorn",
            "backend.asgi:application",
            "--host",
            "127.0.0.1",
            "--port",
            "8001",
            "--no-access-log",
        ],
        [sys.executable, "manage.py", "run_dispatcher"],
        [
            sys.executable,
            "-m",
            "celery",
            "-A",
            "backend.queue:app",
            "worker",
            "-Q",
            queue,
            "--concurrency",
            "1",
            "--without-gossip",
            "--without-mingle",
            "--loglevel",
            "INFO",
        ],
    ]
    children: list[subprocess.Popen[bytes]] = []
    with log.open("wb") as stream:
        try:
            for arguments in commands:
                children.append(
                    subprocess.Popen(
                        arguments,
                        env=environment,
                        stdout=stream,
                        stderr=stream,
                        start_new_session=True,
                    )
                )
            yield children[2].pid
        finally:
            for child in children:
                if child.poll() is None:
                    os.killpg(child.pid, signal.SIGTERM)
            for child in children:
                try:
                    child.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    os.killpg(child.pid, signal.SIGKILL)
                    child.wait(timeout=5)


def verify(worker_pid: int) -> None:
    """Exercise real page capture, guidance, cancellation, ownership, and stream revocation."""
    from django.contrib.auth.models import User

    address = "http://127.0.0.1:8001"
    public = HttpClient(address, timeout_seconds=1)
    ready = False
    for _ in range(50):
        try:
            ready = public.request("/api/health/").status == 200
        except (URLError, TimeoutError):
            pass
        if ready:
            break
        time.sleep(0.2)
    if not ready:
        raise RuntimeError("The isolated ASGI server did not start.")
    owner, owner_key = account_client(
        User.objects.create_user(username="browser-check-owner", password=None), address
    )
    other, other_key = account_client(
        User.objects.create_user(username="browser-check-other", password=None), address
    )
    public.request("/api/session/")
    payload = {"target": "https://example.com", "key": str(uuid4())}
    assert public.request("/api/browser/", method="POST", payload=payload).status == 401
    assert owner.request("/api/browser/", method="POST", payload=payload, csrf=False).status == 403
    created = owner.request("/api/browser/", method="POST", payload=payload)
    assert created.status == 202, created.body
    identifier = str(created.body["id"])
    assert owner.request("/api/browser/", method="POST", payload=payload).body["id"] == identifier
    assert other.request(f"/api/browser/{identifier}/").status == 404
    url = f"ws://127.0.0.1:8001/api/browser/{identifier}/stream/"
    for key, origin in [
        (other_key, "http://127.0.0.1:8000"),
        (owner_key, "https://untrusted.example"),
    ]:
        try:
            with connect(
                url,
                additional_headers={"Cookie": f"sessionid={key}"},
                origin=origin,
                open_timeout=3,
            ):
                raise AssertionError("An unauthorized WebSocket was accepted.")
        except InvalidStatus:
            pass
    with connect(
        url,
        additional_headers={"Cookie": f"sessionid={owner_key}"},
        origin="http://127.0.0.1:8000",
        open_timeout=3,
    ) as socket:
        frame_received = False
        positions: set[tuple[float, float]] = set()
        deadline = time.monotonic() + 35
        while time.monotonic() < deadline:
            message = socket.recv(timeout=5)
            if isinstance(message, bytes):
                assert message.startswith(b"\xff\xd8"), "Chromium did not produce a JPEG frame."
                frame_received = True
            else:
                data = json.loads(message)
                if data.get("type") == "state" and data["job"]["status"] == "FAILED":
                    raise RuntimeError(f"Real browser failed: {data['job']['code']}")
                if data.get("kind") == "pointer":
                    positions.add((data["data"]["x"], data["data"]["y"]))
            if frame_received and len(positions) >= 2:
                break
        assert frame_received, "No real Chromium frame arrived."
        assert len(positions) >= 2, "The agent did not move to the page content."
        state = wait_state(owner, identifier, "WAITING_FOR_USER")
        assert state["captures"] and state["captures"][0]["title"] == "Example Domain"
        assert state["captures"][0]["text"], "The source returned no extractable text."
        epoch = int(state["epoch"])
        child_ids = Path(f"/proc/{worker_pid}/task/{worker_pid}/children").read_text().split()
        assert len(child_ids) == 1, "Expected one isolated prefork worker process."
        os.kill(int(child_ids[0]), signal.SIGKILL)
        deadline = time.monotonic() + 40
        while time.monotonic() < deadline:
            state = owner.request(f"/api/browser/{identifier}/").body
            if int(state["epoch"]) > epoch and state["status"] == "WAITING_FOR_USER":
                break
            time.sleep(0.3)
        assert int(state["epoch"]) > epoch and state["status"] == "WAITING_FOR_USER", (
            "Worker loss did not recover the accepted operation."
        )
        epoch = int(state["epoch"])
        capture_count = len(state["captures"])
        command(owner, identifier, epoch, "pause")
        wait_state(owner, identifier, "PAUSED")
        command(owner, identifier, epoch, "guide", "https://www.python.org")
        time.sleep(0.7)
        assert len(owner.request(f"/api/browser/{identifier}/").body["captures"]) == capture_count
        command(owner, identifier, epoch, "resume")
        deadline = time.monotonic() + 35
        while time.monotonic() < deadline:
            state = owner.request(f"/api/browser/{identifier}/").body
            if len(state.get("captures", [])) > capture_count:
                break
            if state["status"] == "FAILED":
                raise RuntimeError(str(state))
            time.sleep(0.2)
        assert len(state["captures"]) == capture_count + 1, (
            "Guidance did not capture the next actual source."
        )
        command(owner, identifier, epoch, "finish")
        wait_state(owner, identifier, "SUCCEEDED")
    search = owner.request(
        "/api/browser/",
        method="POST",
        payload={"target": "TikTok creator content strategy", "key": str(uuid4())},
    )
    search_id = str(search.body["id"])
    state = wait_state(owner, search_id, "WAITING_FOR_USER")
    assert state["captures"], "Search did not persist actual evidence."
    url = f"ws://127.0.0.1:8001/api/browser/{search_id}/stream/"
    with connect(
        url,
        additional_headers={"Cookie": f"sessionid={owner_key}"},
        origin="http://127.0.0.1:8000",
        open_timeout=3,
    ) as socket:
        owner.request("/api/session/", method="DELETE")
        try:
            for _ in range(30):
                socket.recv(timeout=2)
        except ConnectionClosed as closed:
            assert closed.rcvd is not None and closed.rcvd.code == 4403
        else:
            raise AssertionError("A logged-out browser viewer was not revoked.")
    owner, _ = account_client(User.objects.get(username="browser-check-owner"), address)
    started = time.monotonic()
    command(owner, search_id, int(state["epoch"]), "cancel")
    wait_state(owner, search_id, "CANCELLED", timeout=6)
    assert time.monotonic() - started < 5, "Cancellation exceeded the cleanup target."
    proxy = HTTPConnection("egress", 8080, timeout=3)
    proxy.request("CONNECT", "169.254.169.254:443")
    assert proxy.getresponse().status == 403
    proxy.close()
    print(
        "Real browser acceptance passed: HTTP/CSRF, ownership, search, capture, JPEGs, pointer, "
        "guidance, pause/resume, cancel, origin checks, and egress rejection."
    )


def main() -> None:
    """Create and destroy an isolated database and artifacts; never write into live accounts."""
    runner = DiscoverRunner(verbosity=0, interactive=False)
    settings.DATABASES["default"].setdefault("TEST", {})["NAME"] = (
        "browser_check_" + uuid4().hex[:12]
    )
    previous = runner.setup_databases()
    try:
        with tempfile.TemporaryDirectory(prefix="browser-check-") as temporary:
            queue = "browser-check-" + uuid4().hex[:12]
            environment = dict(os.environ)
            environment["DATABASE_URL"] = (
                urlsplit(os.environ["DATABASE_URL"])
                ._replace(path="/" + connection.settings_dict["NAME"])
                .geturl()
            )
            environment["BROWSER_QUEUE"] = queue
            environment["BROWSER_ARTIFACT_ROOT"] = temporary + "/captures"
            log = Path(temporary) / "services.log"
            try:
                with processes(environment, queue, log) as worker_pid:
                    verify(worker_pid)
            except (AssertionError, RuntimeError, TimeoutError):
                print(log.read_text()[-12000:], file=sys.stderr)
                raise
    finally:
        connections.close_all()
        runner.teardown_databases(previous)


if __name__ == "__main__":
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "backend.settings")
    django.setup()
    main()
