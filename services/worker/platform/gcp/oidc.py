"""Google ID token check for Cloud Tasks and Cloud Scheduler calls.

Cloud Tasks signs each call as the `fieldsure-tasks-invoker` service account, with the worker's
URL as the audience. A token is accepted only if Google signed it, it was issued for this audience
and its email is the invoker's.
"""
from __future__ import annotations

from google.auth.transport import requests as google_requests
from google.oauth2 import id_token

from services.worker.platform.oidc import InvalidIdToken, OidcVerifier


class GoogleOidcVerifier(OidcVerifier):
    def __init__(self, audience: str, invoker_email: str) -> None:
        self._audience = audience
        self._invoker_email = invoker_email

    def verify(self, token: str) -> str:
        try:
            claims = id_token.verify_oauth2_token(
                token, google_requests.Request(), audience=self._audience)
        except ValueError as err:
            raise InvalidIdToken(str(err)) from err
        email = claims.get("email")
        if not claims.get("email_verified") or email != self._invoker_email:
            raise InvalidIdToken("token is not from the Cloud Tasks invoker")
        return str(email)
