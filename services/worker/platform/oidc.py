"""Checking who called a task route. The Google implementation is in `platform/gcp/oidc.py`."""
from __future__ import annotations

from abc import ABC, abstractmethod


class InvalidIdToken(Exception):
    """The token is not valid, or it is not from the caller we trust."""


class OidcVerifier(ABC):
    @abstractmethod
    def verify(self, token: str) -> str:
        """Return the caller's email, or raise InvalidIdToken."""


class FakeOidcVerifier(OidcVerifier):
    """For tests: `tokens` maps an accepted token to the caller it stands for."""

    def __init__(self, tokens: dict[str, str]) -> None:
        self._tokens = tokens

    def verify(self, token: str) -> str:
        try:
            return self._tokens[token]
        except KeyError:
            raise InvalidIdToken("unknown token") from None
