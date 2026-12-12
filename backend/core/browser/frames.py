"""Bounded ephemeral frame storage, independent of durable task transport."""

import json
from uuid import UUID

from django.conf import settings
from redis.asyncio import Redis

from backend.core.common.types import JsonObject


class FrameStore:
    """Store only the latest session frame with a short expiry in disposable Redis."""

    def __init__(self) -> None:
        """Construct an event-loop-owned connection pool with bounded I/O."""
        self.client = Redis.from_url(
            settings.BROWSER_STREAM_REDIS_URL,
            socket_timeout=2,
            socket_connect_timeout=2,
            max_connections=4,
        )

    async def put(self, job_id: UUID, epoch: int, data: bytes, metadata: JsonObject) -> None:
        """Publish one atomic, bounded frame and its metadata for the active epoch."""
        if len(data) > 1024 * 1024:
            return
        key = f"browser:{job_id}:{epoch}"
        async with self.client.pipeline(transaction=True) as pipe:
            pipe.set(key + ":frame", data, ex=settings.BROWSER_SESSION_SECONDS + 5)
            pipe.set(key + ":meta", json.dumps(metadata), ex=settings.BROWSER_SESSION_SECONDS + 5)
            await pipe.execute()

    async def read(self, job_id: UUID, epoch: int) -> tuple[bytes, JsonObject] | None:
        """Read a coherent frame pair, or no frame when capture has not produced one."""
        key = f"browser:{job_id}:{epoch}"
        async with self.client.pipeline(transaction=True) as pipe:
            pipe.get(key + ":frame")
            pipe.get(key + ":meta")
            frame, metadata = await pipe.execute()
        if frame is None or metadata is None:
            return None
        return frame, json.loads(metadata)

    async def close(self) -> None:
        """Release this event loop's Redis connections."""
        await self.client.aclose()
