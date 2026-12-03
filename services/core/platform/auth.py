"""Identity verification interface; cloud-specific providers sit in platform/gcp/."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class VerifiedIdentity:
    provider: str
    subject: str
    email: str
    email_verified: bool
    name: str | None = None


class IdentityVerifier(Protocol):
    def verify_id_token(self, token: str) -> VerifiedIdentity:
        """Verify an external ID token and return normalized identity claims.

        Raises ValueError when the token is invalid, expired, or unverified.
        """
        ...
