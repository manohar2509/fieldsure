import pytest
from fastapi.testclient import TestClient

from services.core.app.auth import issue_token
from services.core.app.main import create_app

KEY = "read-routes-key-0123456789-abcdefghijk"


@pytest.fixture()
def client(monkeypatch):
    monkeypatch.setenv("JWT_SIGNING_KEY", KEY)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    with TestClient(create_app()) as c:
        yield c


@pytest.mark.parametrize("path", ["/v1/jobs", "/v1/jobs/WO-4412", "/v1/drafts/abc"])
def test_read_routes_need_a_token(client, path):
    assert client.get(path).status_code == 401


@pytest.mark.parametrize("path", ["/v1/jobs", "/v1/jobs/WO-4412", "/v1/drafts/abc"])
def test_without_a_database_the_routes_say_so(client, path):
    headers = {"Authorization": f"Bearer {issue_token('T-17', 'technician')}"}
    assert client.get(path, headers=headers).status_code == 503
