"""Google Cloud Storage adapter for the private photo store (change request 40).

The bucket is private, with uniform bucket-level access. Reads are only ever by short-lived
V4 signed links, signed through the Cloud Run service account (no key file).
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import timedelta

from services.core.platform.photos import PhotoStorageError


@dataclass(frozen=True)
class GcsPhotoStore:
    bucket_name: str

    def _bucket(self):
        from google.cloud import storage

        return storage.Client().bucket(self.bucket_name)

    def put(self, key: str, data: bytes, content_type: str) -> None:
        try:
            self._bucket().blob(key).upload_from_string(data, content_type=content_type)
        except Exception as exc:
            raise PhotoStorageError("The photo could not be stored") from exc

    def signed_url(self, key: str, ttl_seconds: int) -> str:
        import google.auth
        from google.auth.transport.requests import Request

        try:
            credentials, _ = google.auth.default()
            credentials.refresh(Request())
            return self._bucket().blob(key).generate_signed_url(
                version="v4", expiration=timedelta(seconds=ttl_seconds), method="GET",
                service_account_email=getattr(credentials, "service_account_email", None),
                access_token=credentials.token)
        except Exception as exc:
            raise PhotoStorageError("The photo link could not be made") from exc

    def delete(self, key: str) -> None:
        try:
            self._bucket().blob(key).delete()
        except Exception as exc:
            if type(exc).__name__ == "NotFound":
                return
            raise PhotoStorageError("The photo could not be deleted") from exc


def make_photo_store() -> GcsPhotoStore | None:
    bucket = os.environ.get("REPORT_PHOTO_BUCKET", "").strip()
    return GcsPhotoStore(bucket) if bucket else None
