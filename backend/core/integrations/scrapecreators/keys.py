"""Ordered provider API keys and their rotation state."""

import hashlib
import threading
from collections.abc import Iterable
from dataclasses import dataclass, field

from backend.core.errors import DomainError
from backend.core.integrations.scrapecreators.errors import (
    PROVIDER_NOT_CONFIGURED,
    QUOTA_EXCEEDED,
)


@dataclass(frozen=True)
class ApiKey:
    """Provider key. Only ``key_id`` (a fingerprint) may be stored or logged."""

    secret: str = field(repr=False)

    @property
    def key_id(self) -> str:
        """Return a stable 12-character fingerprint of the key."""
        return hashlib.sha256(self.secret.encode()).hexdigest()[:12]


class KeyPool:
    """Ordered provider keys; a key leaves rotation once it is out of credits or rejected.

    Retirement lasts for the process lifetime and is shared by every thread.
    """

    def __init__(self, secrets: Iterable[str]) -> None:
        """Keep unique non-blank keys in order; raise PROVIDER_NOT_CONFIGURED when none remain."""
        keys: dict[str, ApiKey] = {}
        for secret in secrets:
            if secret.strip():
                keys.setdefault(secret.strip(), ApiKey(secret.strip()))
        if not keys:
            raise DomainError(PROVIDER_NOT_CONFIGURED, "No ScrapeCreators API key is configured.")
        self._keys = tuple(keys.values())
        self._retired: dict[str, str] = {}
        self._lock = threading.Lock()

    @property
    def key_ids(self) -> tuple[str, ...]:
        """Return the fingerprints of all keys in rotation order."""
        return tuple(key.key_id for key in self._keys)

    def key(self, key_id: str) -> ApiKey:
        """Return the key with this fingerprint; raise ValueError when it is unknown."""
        for key in self._keys:
            if key.key_id == key_id:
                return key
        raise ValueError(f"unknown provider key id {key_id!r}")

    def active(self) -> tuple[ApiKey, ...]:
        """Return the keys still in rotation, in order."""
        with self._lock:
            return tuple(key for key in self._keys if key.key_id not in self._retired)

    def retire(self, key_id: str, code: str = QUOTA_EXCEEDED) -> None:
        """Take a key out of rotation, remembering the first reason."""
        with self._lock:
            self._retired.setdefault(key_id, code)

    def retired(self) -> dict[str, str]:
        """Return retired key fingerprints mapped to the reason code."""
        with self._lock:
            return dict(self._retired)

    def exhausted_code(self) -> str:
        """Return QUOTA_EXCEEDED if any key ran out of credits, else PROVIDER_NOT_CONFIGURED."""
        return (
            QUOTA_EXCEEDED if QUOTA_EXCEEDED in self.retired().values() else PROVIDER_NOT_CONFIGURED
        )
