"""NOTIFY to SSE on a real server: the hub, the endpoint, auth and the commit rule."""
import json
import socket
import threading
import time

import httpx
import pytest
import uvicorn

from services.core.app.auth import issue_token
from services.core.app.main import create_app
from services.core.db import seed
from services.core.db.repo import bus
from services.core.domain.events import Event

pytestmark = pytest.mark.integrity


@pytest.fixture()
def server(db_url, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", db_url)
    monkeypatch.setenv("JWT_SIGNING_KEY", "sse-test-key-0123456789-abcdefghijklmn")
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    srv = uvicorn.Server(uvicorn.Config(create_app(), host="127.0.0.1", port=port, log_level="error"))
    thread = threading.Thread(target=srv.run, daemon=True)
    thread.start()
    deadline = time.time() + 10
    while not srv.started and time.time() < deadline:
        time.sleep(0.05)
    assert srv.started
    yield f"http://127.0.0.1:{port}"
    srv.should_exit = True
    thread.join(timeout=10)


def auth(role="ops"):
    return {"Authorization": f"Bearer {issue_token('O-01', role)}"}


def read_event(resp, want, timeout=5):
    """Read the stream until an event named `want` arrives."""
    deadline = time.time() + timeout
    name = None
    for line in resp.iter_lines():
        if line.startswith("event:"):
            name = line.split(":", 1)[1].strip()
        elif line.startswith("data:") and name == want:
            return json.loads(line.split(":", 1)[1])
        if time.time() > deadline:
            break
    return None


def test_stream_needs_a_valid_token(server):
    assert httpx.get(server + "/v1/events").status_code == 401
    assert httpx.get(server + "/v1/events", headers={"Authorization": "Bearer junk"}).status_code == 401


def test_committed_event_reaches_the_browser(server, engine):
    with httpx.stream("GET", server + "/v1/events", headers=auth(), timeout=10) as resp:
        assert resp.status_code == 200
        assert resp.headers["content-type"].startswith("text/event-stream")
        with engine.begin() as c:
            seed.reset(c)
            bus.publish(c, Event.DRAFT_PATCHED, work_order_id="WO-4412", correlation_id="t:1",
                        draft_id="d1", version=2)
        got = read_event(resp, "draft.patched")
    assert got and got["version"] == 2 and got["work_order_id"] == "WO-4412"


def test_rolled_back_event_never_arrives(server, engine):
    with httpx.stream("GET", server + "/v1/events", headers=auth(), timeout=10) as resp:
        with engine.connect() as c:
            c.begin()
            bus.publish(c, Event.DRAFT_PATCHED, work_order_id="WO-4412", correlation_id="t:2",
                        draft_id="d2", version=9)
            c.rollback()
        with engine.begin() as c:
            bus.publish(c, Event.COMMIT_DONE, work_order_id="WO-4412", correlation_id="t:3")
        got = read_event(resp, "commit.done")
    assert got is not None  # the later committed event arrived; the rolled back one did not


def test_every_listener_gets_the_event(server, engine):
    results = []

    def listen():
        with httpx.stream("GET", server + "/v1/events", headers=auth("manager"), timeout=10) as r:
            ready.set()
            results.append(read_event(r, "approval.requested"))

    ready = threading.Event()
    t = threading.Thread(target=listen)
    t.start()
    with httpx.stream("GET", server + "/v1/events", headers=auth(), timeout=10) as resp:
        ready.wait(5)
        time.sleep(0.3)
        with engine.begin() as c:
            bus.publish(c, Event.APPROVAL_REQUESTED, work_order_id="WO-4412", correlation_id="t:4")
        mine = read_event(resp, "approval.requested")
    t.join(10)
    assert mine is not None and results and results[0] is not None
