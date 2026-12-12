"""Authenticated replayable progress and bounded latest-frame WebSocket delivery."""

import asyncio
import contextlib
import json
from uuid import UUID

from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncWebsocketConsumer
from django.contrib.auth import get_user
from django.contrib.sessions.backends.db import SessionStore
from django.db import DatabaseError, transaction
from django.http import HttpRequest
from redis.exceptions import RedisError

from backend.core.browser.frames import FrameStore
from backend.core.browser.serialization import present
from backend.core.common.types import JsonObject
from backend.core.errors import DomainError
from backend.core.jobs import services


class BrowserConsumer(AsyncWebsocketConsumer):
    """Stream only an owned session, rechecking persisted login and replaying ordered events."""

    async def connect(self) -> None:
        """Authenticate before accepting; do not reveal another account's operation state."""
        self.job_id = UUID(str(self.scope["url_route"]["kwargs"]["job_id"]))
        self.sequence = 0
        self.frame_id: tuple[int, int] = (0, 0)
        self.frames: FrameStore | None = None
        self.pump_task: asyncio.Task[None] | None = None
        try:
            await database_sync_to_async(services.owned)(self.scope["user"], self.job_id)
        except DomainError:
            await self.close(code=4403)
            return
        self.frames = FrameStore()
        await self.accept()
        self.pump_task = asyncio.create_task(self.pump())

    def snapshot(self) -> tuple[JsonObject, list[JsonObject]]:
        """Revalidate the database session and read a consistent owned state/event window."""
        request = HttpRequest()
        request.session = SessionStore(session_key=self.scope["session"].session_key)
        actor = get_user(request)
        with transaction.atomic():
            job = services.owned(actor, self.job_id, lock=True)
            events: list[JsonObject] = [
                {
                    "type": "event",
                    "sequence": row.sequence,
                    "kind": row.kind,
                    "data": row.data,
                    "createdAt": row.created_at.isoformat(),
                }
                for row in job.events.filter(sequence__gt=self.sequence)[:100]
            ]
            return present(job) if events else {"status": job.status, "epoch": job.epoch}, events

    async def send_json(self, payload: JsonObject) -> None:
        """Serialize an allowlisted server message without accepting executable client content."""
        await self.send(text_data=json.dumps(payload))

    async def pump(self) -> None:
        """Deliver durable events in order and drop obsolete frames for a slow viewer."""
        try:
            while True:
                state, events = await database_sync_to_async(self.snapshot)()
                for payload in events:
                    await self.send_json(payload)
                    self.sequence = int(str(payload["sequence"]))
                if events:
                    await self.send_json({"type": "state", "job": state})
                epoch = int(str(state["epoch"]))
                frame = await self.frames.read(self.job_id, epoch) if self.frames else None
                if frame is not None:
                    raw, metadata = frame
                    marker = (epoch, int(str(metadata["id"])))
                    if marker != self.frame_id:
                        await self.send_json({"type": "frame", **metadata})
                        await self.send(bytes_data=raw)
                        self.frame_id = marker
                if state["status"] in services.TERMINAL:
                    await self.close(code=1000)
                    return
                await asyncio.sleep(0.25)
        except DomainError:
            await self.close(code=4403)
        except (RedisError, DatabaseError):
            await self.send_json(
                {
                    "type": "error",
                    "code": "STREAM_UNAVAILABLE",
                    "message": "The browser stream is unavailable. Reconnect to resume.",
                }
            )
            await self.close(code=1011)

    async def disconnect(self, close_code: int) -> None:
        """Release stream resources without cancelling the durable research operation."""
        if self.pump_task is not None:
            self.pump_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self.pump_task
        if self.frames is not None:
            await self.frames.close()
