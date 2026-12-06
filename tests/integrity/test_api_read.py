"""REST read routes on a real Postgres: jobs, job context and drafts."""
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from services.core.app.auth import issue_token
from services.core.app.main import create_app
from services.core.db import seed
from services.core.db.repo import sessions
from services.core.db.repo.sessions import PgFences
from services.core.domain.contracts import ApplyDraftPatch, DraftLine, ToolContext
from services.core.workflows import tools

pytestmark = pytest.mark.integrity
KEY = "api-read-key-0123456789-abcdefghijklmn"


@pytest.fixture()
def client(db_url, engine, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", db_url)
    monkeypatch.setenv("JWT_SIGNING_KEY", KEY)
    with engine.begin() as c:
        seed.reset(c)
    with TestClient(create_app()) as c:
        yield c


def auth(user, role):
    return {"Authorization": f"Bearer {issue_token(user, role, key=KEY)}"}


TECH, OTHER, MANAGER = auth("T-17", "technician"), auth("T-22", "technician"), auth("M-03", "manager")


@pytest.fixture()
def draft(engine, client):
    """A committed draft on WO-4412: gas 3,000 g, sensor 1 from the depot."""
    with engine.begin() as c:
        sessions.open_session(c, "T-17", "s1")
        r = tools.apply_draft_patch(c, "T-17", "WO-4412", ApplyDraftPatch(
            ctx=ToolContext(session_id="s1", turn_id=0),
            add=[DraftLine(part_id="RF-410A", qty=3000),
                 DraftLine(part_id="PT-01", qty=1, warehouse_id="DEPOT-MADHAPUR")]),
            PgFences(c))
    assert r.ok
    return r


# ---- /v1/jobs ---------------------------------------------------------------

def test_technician_sees_only_assigned_jobs(client):
    r = client.get("/v1/jobs", headers=TECH)
    assert r.status_code == 200
    assert [j["work_order_id"] for j in r.json()] == ["WO-4301", "WO-4412", "WO-4420"]
    assert client.get("/v1/jobs", headers=OTHER).json() == []


def test_manager_sees_every_job(client):
    assert len(client.get("/v1/jobs", headers=MANAGER).json()) == 3


def test_job_list_shows_the_draft_phase(client, draft):
    jobs = {j["work_order_id"]: j for j in client.get("/v1/jobs", headers=TECH).json()}
    assert jobs["WO-4412"]["phase"] == "DRAFTING" and jobs["WO-4412"]["draft_version"] == 1
    assert jobs["WO-4420"]["phase"] == "IDLE" and jobs["WO-4420"]["draft_id"] is None


def test_unknown_user_in_a_valid_token_is_401(client):
    assert client.get("/v1/jobs", headers=auth("X-99", "technician")).status_code == 401


# ---- /v1/jobs/{wo} ----------------------------------------------------------

def test_job_context_with_live_stock(client):
    r = client.get("/v1/jobs/WO-4412", headers=TECH)
    body = r.json()
    assert r.status_code == 200 and body["serial_no"] == "VRF-02" and body["phase"] == "IDLE"
    stock = {(s["warehouse_id"], s["part_id"]): s["available"] for s in body["stock"]}
    assert stock[("V-17", "RF-410A")] == 5000 and stock[("DEPOT-MADHAPUR", "PT-01")] == 1


def test_job_context_checks_assignment_before_refreshing_stock(client):
    class Refresher:
        def __init__(self):
            self.work_orders = []

        def refresh(self, work_order_id):
            self.work_orders.append(work_order_id)
            return False

    refresher = Refresher()
    client.app.state.stock_refresher = refresher

    assert client.get("/v1/jobs/WO-4412", headers=OTHER).status_code == 404
    assert client.get("/v1/jobs/WO-0000", headers=TECH).status_code == 404
    assert refresher.work_orders == []

    assert client.get("/v1/jobs/WO-4412", headers=TECH).status_code == 200
    assert refresher.work_orders == ["WO-4412"]


def test_job_of_someone_else_or_unknown_is_404_with_the_same_body(client):
    other = client.get("/v1/jobs/WO-4412", headers=OTHER)
    unknown = client.get("/v1/jobs/WO-0000", headers=TECH)
    assert other.status_code == unknown.status_code == 404
    assert other.json() == unknown.json()
    assert other.json()["ok"] is False and other.json()["code"] == "NOT_ASSIGNED"


def test_manager_can_read_any_job_context(client):
    assert client.get("/v1/jobs/WO-4412", headers=MANAGER).status_code == 200


# ---- /v1/drafts/{id} --------------------------------------------------------

def test_draft_view_has_priced_lines_total_and_hash(client, draft):
    r = client.get(f"/v1/drafts/{draft.draft_id}", headers=TECH)
    body = r.json()
    assert r.status_code == 200 and body["version"] == 1 and body["phase"] == "DRAFTING"
    assert body["canonical_hash"] == draft.canonical_hash
    assert body["total_paise"] == 3000 * 320  # the covered sensor costs the customer nothing
    lines = {ln["part_id"]: ln for ln in body["lines"]}
    assert lines["RF-410A"]["coverage"] == "excluded" and lines["PT-01"]["amount_paise"] == 0
    assert lines["PT-01"]["warehouse_id"] == "DEPOT-MADHAPUR"
    assert body["findings"] and body["approvals"] == []  # rule results, filled since the flow audit
    assert "validate_draft" in body["allowed_tools"]


def test_draft_view_lists_approvals_and_phase_follows(client, draft, engine):
    with engine.begin() as c:
        c.execute(text("INSERT INTO approvals (draft_id, version, canonical_hash, manager_id,"
                       " decision) VALUES (CAST(:d AS uuid), 1, :h, 'M-03', 'approved')"),
                  {"d": draft.draft_id, "h": draft.canonical_hash})
    body = client.get(f"/v1/drafts/{draft.draft_id}", headers=MANAGER).json()
    assert body["phase"] == "APPROVED"
    assert body["approvals"][0]["manager_id"] == "M-03" and body["approvals"][0]["superseded"] is False


def test_draft_of_another_technician_looks_like_a_missing_draft(client, draft):
    other = client.get(f"/v1/drafts/{draft.draft_id}", headers=OTHER)
    missing = client.get("/v1/drafts/00000000-0000-0000-0000-000000000000", headers=TECH)
    assert other.status_code == missing.status_code == 404 and other.json() == missing.json()


@pytest.mark.parametrize("bad", ["not-a-uuid", "123", "WO-4412"])
def test_malformed_draft_id_is_404_not_a_server_error(client, bad):
    assert client.get(f"/v1/drafts/{bad}", headers=TECH).status_code == 404


def test_routes_do_not_change_anything(client, draft, engine):
    with engine.connect() as conn:
        before = conn.execute(text("SELECT count(*) FROM audit_log")).scalar()
    client.get("/v1/jobs", headers=TECH)
    client.get("/v1/jobs/WO-4412", headers=TECH)
    client.get(f"/v1/drafts/{draft.draft_id}", headers=TECH)
    with engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM audit_log")).scalar() == before


def test_job_refresh_releases_connection_and_rechecks_assignment(client):
    from sqlalchemy import update

    from services.core.db.tables import work_orders

    pool = client.app.state.engine.pool

    class ChangedAssignment:
        def refresh(self, work_order_id):
            assert pool.checkedout() == 0
            with client.app.state.engine.begin() as conn:
                conn.execute(update(work_orders).where(work_orders.c.id == work_order_id)
                             .values(assigned_to="T-22"))
            return False

    client.app.state.stock_refresher = ChangedAssignment()
    assert client.get("/v1/jobs/WO-4412", headers=TECH).status_code == 404
    assert pool.checkedout() == 0


def test_job_load_with_single_connection_pool(client, db_url):
    from concurrent.futures import ThreadPoolExecutor

    from sqlalchemy import create_engine

    original = client.app.state.engine
    small = create_engine(db_url, pool_size=1, max_overflow=0, pool_timeout=1)
    client.app.state.engine = small

    class CheckedRefresh:
        def refresh(self, work_order_id):
            return False

    # Multiple simultaneous loads must serialize through the one connection without nesting.
    client.app.state.stock_refresher = CheckedRefresh()
    try:
        with ThreadPoolExecutor(max_workers=6) as executor:
            statuses = list(executor.map(
                lambda _: client.get("/v1/jobs/WO-4412", headers=TECH).status_code, range(12)))
        assert statuses == [200] * 12
        assert small.pool.checkedout() == 0
    finally:
        client.app.state.engine = original
        small.dispose()


def test_pool_saturation_returns_retryable_error_and_recovers(client, db_url):
    from sqlalchemy import create_engine

    original = client.app.state.engine
    small = create_engine(db_url, pool_size=1, max_overflow=0, pool_timeout=0.05)
    client.app.state.engine = small
    try:
        with small.connect():
            response = client.get("/v1/jobs/WO-4412", headers=TECH)
            assert response.status_code == 503
            assert response.headers["Retry-After"] == "2"
        assert client.get("/v1/jobs/WO-4412", headers=TECH).status_code == 200
        assert small.pool.checkedout() == 0
    finally:
        client.app.state.engine = original
        small.dispose()


def test_business_pool_connections_have_server_side_idle_expiry(db_url):
    from sqlalchemy import func, select

    from services.core.db.engine import make_engine

    engine = make_engine(db_url)
    try:
        with engine.connect() as conn:
            assert conn.execute(select(func.current_setting("idle_session_timeout"))).scalar() == "1min"
            assert conn.execute(select(func.current_setting("tcp_keepalives_idle"))).scalar() == "60"
    finally:
        engine.dispose()


def test_pool_recovers_after_server_expires_an_idle_connection(db_url):
    import time

    from sqlalchemy import func, select

    from services.core.db.engine import make_engine

    engine = make_engine(db_url)
    try:
        with engine.connect() as conn:
            conn = conn.execution_options(isolation_level="AUTOCOMMIT")
            pid = conn.execute(select(func.pg_backend_pid())).scalar()
            conn.execute(select(func.set_config("idle_session_timeout", "100ms", False)))
        time.sleep(0.3)
        with engine.connect() as conn:
            assert conn.execute(select(func.pg_backend_pid())).scalar() != pid
    finally:
        engine.dispose()
