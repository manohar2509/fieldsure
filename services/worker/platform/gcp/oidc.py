"""Google ID token check for Cloud Tasks, Cloud Scheduler and the Core stock refresh caller.

Calls use the worker's URL as the audience. A token is accepted only if Google signed it, it was
issued for this audience, and its email is on the worker caller allow-list.
"""
from __future__ import annotations

from collections.abc import Iterable

from google.auth.transport import requests as google_requests
from google.oauth2 import id_token

from services.worker.platform.oidc import InvalidIdToken, OidcVerifier


class GoogleOidcVerifier(OidcVerifier):
    def __init__(self, audience: str, invoker_email: str | Iterable[str]) -> None:
        self._audience = audience
        self._invoker_emails = (
            {invoker_email} if isinstance(invoker_email, str) else set(invoker_email)
        )

    def verify(self, token: str) -> str:
        try:
            claims = id_token.verify_oauth2_token(
                token, google_requests.Request(), audience=self._audience)
        except ValueError as err:
            raise InvalidIdToken(str(err)) from err
        email = claims.get("email")
        if not claims.get("email_verified") or email not in self._invoker_emails:
            raise InvalidIdToken("token is not from an approved worker caller")
        return str(email)
