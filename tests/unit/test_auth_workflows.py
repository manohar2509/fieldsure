"""Unit tests for auth workflow helpers (no database required)."""
from __future__ import annotations

from fastapi.testclient import TestClient

from services.core.app.main import create_app
from services.core.workflows.auth import bootstrap_ops_emails, demo_login_enabled, normalize_email


def test_normalize_email_lowercases_and_trims():
    assert normalize_email("  ChunduriManohar2509@GMAIL.COM ") == "chundurimanohar2509@gmail.com"


def test_bootstrap_ops_emails_parses_comma_list(monkeypatch):
    monkeypatch.setenv("BOOTSTRAP_OPS_EMAILS", "a@b.com, C@D.com ")
    assert bootstrap_ops_emails() == {"a@b.com", "c@d.com"}


def test_auth_config_reflects_env(monkeypatch):
    monkeypatch.delenv("GOOGLE_OAUTH_CLIENT_ID", raising=False)
    monkeypatch.setenv("DEMO_LOGIN_ENABLED", "true")
    assert demo_login_enabled() is True

    client = TestClient(create_app())
    res = client.get("/v1/auth/config")
    assert res.status_code == 200
    assert res.json() == {"google_client_id": None, "demo_login_enabled": True}
