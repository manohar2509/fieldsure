import pytest
from fastapi.testclient import TestClient

from services.worker.deps import get_verifier
from services.worker.main import create_app
from services.worker.platform.oidc import FakeOidcVerifier

INVOKER = "fieldsure-tasks-invoker@vaani-field-copilot-2026.iam.gserviceaccount.com"
TASK_ROUTES = ["/tasks/sync", "/tasks/report", "/tasks/reconcile"]


@pytest.fixture()
def app(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("TASKS_OIDC_AUDIENCE", raising=False)
    monkeypatch.delenv("TASKS_INVOKER_EMAIL", raising=False)
    return create_app()


@pytest.fixture()
def client(app):
    app.dependency_overrides[get_verifier] = lambda: FakeOidcVerifier({"good": INVOKER})
    with TestClient(app) as c:
        yield c


def test_healthz_needs_no_token(app):
    with TestClient(app) as c:
        assert c.get("/healthz").json() == {"ok": True, "service": "worker"}


@pytest.mark.parametrize("path", TASK_ROUTES)
def test_a_task_route_without_a_token_is_refused(client, path):
    assert client.post(path).status_code == 401


@pytest.mark.parametrize("path", TASK_ROUTES)
def test_a_task_route_with_the_wrong_token_is_refused(client, path):
    assert client.post(path, headers={"Authorization": "Bearer other"}).status_code == 401
    assert client.post(path, headers={"Authorization": "Basic good"}).status_code == 401


@pytest.mark.parametrize("path", TASK_ROUTES)
def test_a_task_route_with_the_invoker_token_reaches_the_route(client, path):
    response = client.post(path, headers={"Authorization": "Bearer good"})
    assert response.status_code == (503 if path == "/tasks/sync" else 501)


def test_task_routes_say_so_when_authentication_is_not_configured(app):
    with TestClient(app) as c:
        assert c.post("/tasks/sync", headers={"Authorization": "Bearer good"}).status_code == 503


def test_configured_environment_builds_the_google_verifier(app, monkeypatch):
    monkeypatch.setenv("TASKS_OIDC_AUDIENCE", "https://worker.test")
    monkeypatch.setenv("TASKS_INVOKER_EMAIL", INVOKER)
    with TestClient(app) as c:
        assert type(app.state.verifier).__name__ == "GoogleOidcVerifier"
        assert c.post("/tasks/sync", headers={"Authorization": "Bearer junk"}).status_code == 401
