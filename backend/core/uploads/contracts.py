"""The minimal streaming input needed to validate and store audio."""

from collections.abc import Iterator
from typing import Protocol


class AudioInput(Protocol):
    name: str
    size: int | None

    def chunks(self, chunk_size: int) -> Iterator[bytes]:
        """Yield the actual uploaded bytes without trusting the declared size."""
        ...
