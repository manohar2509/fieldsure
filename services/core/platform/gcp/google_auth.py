"""Google Sign-In ID token verification using google-auth."""
from __future__ import annotations

from google.auth.transport import requests as google_requests
from google.oauth2 import id_token

from services.core.domain.vocab import AuthProvider
from services.core.platform.auth import VerifiedIdentity


class GoogleIdTokenVerifier:
    """Verifies Google Identity Services ID tokens against an OAuth client ID."""

    def __init__(self, client_id: str) -> None:
        if not client_id:
            raise ValueError("GOOGLE_OAUTH_CLIENT_ID must not be empty")
        self._client_id = client_id
        self._request = google_requests.Request()

    def verify_id_token(self, token: str) -> VerifiedIdentity:
        try:
            claims = id_token.verify_oauth2_token(token, self._request, self._client_id)
        except Exception as exc:  # google-auth raises ValueError / GoogleAuthError subclasses
            raise ValueError("Invalid Google ID token") from exc

        issuer = claims.get("iss")
        if issuer not in ("accounts.google.com", "https://accounts.google.com"):
            raise ValueError("Invalid Google token issuer")

        email = str(claims.get("email") or "").strip().lower()
        subject = str(claims.get("sub") or "").strip()
        email_verified = bool(claims.get("email_verified"))
        if not email or not subject or not email_verified:
            raise ValueError("Google account email must be verified")

        name = claims.get("name")
        return VerifiedIdentity(
            provider=AuthProvider.GOOGLE.value,
            subject=subject,
            email=email,
            email_verified=True,
            name=str(name).strip() if name else None,
        )
