import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from services.core.app.main import app as core_app
from services.core.domain.contracts import (
    TOOL_NAMES,
    DraftBody,
    DraftLine,
    canonical_hash,
)
from services.core.domain.events import Event
from services.worker.main import app as worker_app


def body(**kw):
    return DraftBody(work_order_id="WO-4412", **kw)


def test_hash_ignores_notes_and_line_order():
    a = body(lines=[DraftLine(part_id="PT-01", qty=1), DraftLine(part_id="RF-410A", qty=3000)], notes="x")
    b = body(lines=[DraftLine(part_id="RF-410A", qty=3000), DraftLine(part_id="PT-01", qty=1)], notes="y")
    assert canonical_hash(a) == canonical_hash(b)


def test_hash_changes_on_material_change():
    a = body(lines=[DraftLine(part_id="RF-410A", qty=3000)])
    b = body(lines=[DraftLine(part_id="RF-410A", qty=2500)])
    c = body(lines=[DraftLine(part_id="RF-410A", qty=3000, warehouse_id="DEPOT")])
    assert len({canonical_hash(a), canonical_hash(b), canonical_hash(c)}) == 3


def test_quantities_must_be_positive_integers():
    with pytest.raises(ValidationError):
        DraftLine(part_id="PT-01", qty=0)
    with pytest.raises(ValidationError):
        DraftLine(part_id="PT-01", qty=1, extra="no")


def test_no_commit_tool_exists():
    assert not any("commit" in n for n in TOOL_NAMES)
    assert len(TOOL_NAMES) == 11


def test_event_names_are_unique():
    values = [e.value for e in Event]
    assert len(values) == len(set(values))


def test_health_and_stubs():
    core, worker = TestClient(core_app), TestClient(worker_app)
    assert core.get("/healthz").json()["ok"] is True
    assert worker.get("/healthz").json()["ok"] is True
    assert core.get("/v1/jobs").status_code == 501
