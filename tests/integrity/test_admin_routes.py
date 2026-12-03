"""Real PostgreSQL tests for POST /v1/admin/reset and POST /v1/admin/stress/{name}."""

import pytest
from fastapi.testclient import TestClient

from services.core.app.auth import issue_token
from services.core.app.main import create_app

pytestmark = pytest.mark.integrity


def test_admin_reset_and_stress_routes(engine, db_url, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", db_url)
    monkeypatch.setenv("JWT_SIGNING_KEY", "dev-only-change-me-dev-only-change-me")
    with TestClient(create_app()) as client:
        tech_headers = {"Authorization": f"Bearer {issue_token('T-17', 'technician')}"}
        ops_headers = {"Authorization": f"Bearer {issue_token('O-01', 'ops')}"}

        assert client.post("/v1/admin/reset", headers=tech_headers).status_code == 403
        assert client.post("/v1/admin/stress/stale_approval", headers=tech_headers).status_code == 403

        reset = client.post("/v1/admin/reset", headers=ops_headers)
        assert reset.status_code == 200 and reset.json()["reset"] is True

        for scenario in ("stale_approval", "duplicate_retry", "last_unit_race", "fake_approval_claim"):
            res = client.post(f"/v1/admin/stress/{scenario}", headers=ops_headers)
            assert res.status_code == 200
            assert res.json()["blocked"] is True

        assert client.post("/v1/admin/stress/unknown_case", headers=ops_headers).status_code == 404
