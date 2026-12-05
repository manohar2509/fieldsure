"""GoogleOidcVerifier with the Google signature check replaced. No network."""
import pytest

from services.worker.platform.gcp import oidc
from services.worker.platform.gcp.oidc import GoogleOidcVerifier
from services.worker.platform.oidc import InvalidIdToken

INVOKER = "fieldsure-tasks-invoker@vaani-field-copilot-2026.iam.gserviceaccount.com"


def verifier_returning(monkeypatch, claims=None, error=None):
    seen = {}

    def fake_verify(token, request, audience=None):
        seen["audience"] = audience
        if error:
            raise error
        return claims

    monkeypatch.setattr(oidc.id_token, "verify_oauth2_token", fake_verify)
    return GoogleOidcVerifier("https://worker.test", INVOKER), seen


def test_the_invoker_is_accepted_for_our_audience(monkeypatch):
    v, seen = verifier_returning(monkeypatch, {"email": INVOKER, "email_verified": True})
    assert v.verify("t") == INVOKER
    assert seen["audience"] == "https://worker.test"


def test_the_core_service_account_can_call_the_stock_refresh_route(monkeypatch):
    core = "fieldsure-core@vaani-field-copilot-2026.iam.gserviceaccount.com"
    v, seen = verifier_returning(monkeypatch, {"email": core, "email_verified": True})
    v = GoogleOidcVerifier("https://worker.test", (INVOKER, core))
    assert v.verify("t") == core
    assert seen["audience"] == "https://worker.test"


@pytest.mark.parametrize("claims", [
    {"email": "someone-else@example.com", "email_verified": True},
    {"email": INVOKER, "email_verified": False},
    {"email": INVOKER},
    {},
])
def test_any_other_caller_is_refused(monkeypatch, claims):
    v, _ = verifier_returning(monkeypatch, claims)
    with pytest.raises(InvalidIdToken):
        v.verify("t")


def test_a_token_google_rejects_is_refused(monkeypatch):
    v, _ = verifier_returning(monkeypatch, error=ValueError("Wrong audience"))
    with pytest.raises(InvalidIdToken, match="Wrong audience"):
        v.verify("t")
