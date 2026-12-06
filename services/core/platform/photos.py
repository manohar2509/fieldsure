"""Portable interface for the private photo store (change request 40).

Core code depends on this protocol only. The Google adapter is in `platform/gcp/photos.py`;
the in-memory fake below is for tests and for runs with no bucket configured in a test.
"""
from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Protocol


class PhotoStorageError(Exception):
    """The store could not save, sign or delete an object."""


class PhotoStore(Protocol):
    def put(self, key: str, data: bytes, content_type: str) -> None: ...

    def signed_url(self, key: str, ttl_seconds: int) -> str:
        """A link that works for `ttl_seconds` and then stops. Nothing is public."""

    def delete(self, key: str) -> None:
        """Remove the object. Missing is not an error."""


class InMemoryPhotoStore:
    """Test double. A signed link carries its expiry so tests can read it back."""

    def __init__(self) -> None:
        self.objects: dict[str, tuple[bytes, str]] = {}
        self.fail_put = False

    def put(self, key: str, data: bytes, content_type: str) -> None:
        if self.fail_put:
            raise PhotoStorageError("store unavailable")
        self.objects[key] = (data, content_type)

    def signed_url(self, key: str, ttl_seconds: int) -> str:
        if key not in self.objects:
            raise PhotoStorageError("no such object")
        until = int((datetime.now(UTC) + timedelta(seconds=ttl_seconds)).timestamp())
        return f"memory://private/{key}?expires={until}"

    def delete(self, key: str) -> None:
        self.objects.pop(key, None)
