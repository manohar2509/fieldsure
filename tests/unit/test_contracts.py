import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from services.core.app.main import app as core_app
from services.core.domain.contracts import (
    TOOL_NAMES,
    DraftBody,
    DraftLine,
    ErrorCode,
    RuleId,
    ToolError,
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
    assert core.get("/v1/receipts/R-1").status_code == 501


# ---- change request 3: error codes ------------------------------------------

@pytest.mark.parametrize("code", [
    "ILLEGAL_STATE", "DUPLICATE_LINE", "UNKNOWN_LINE", "UNKNOWN_WAREHOUSE",
    "CLARIFY", "STOCK_CONFLICT", "OPERATION_CONFLICT", "OVER_RELEASE",
])
def test_spec_error_codes_exist(code):
    assert ErrorCode(code).value == code


def test_tool_error_can_carry_phase_and_allowed_tools():
    e = ToolError(code=ErrorCode.ILLEGAL_STATE, message="no", phase="COMMITTED",
                  allowed_tools=["get_job_context"], current_version=3)
    dumped = e.model_dump(mode="json")
    assert dumped["ok"] is False and dumped["code"] == "ILLEGAL_STATE"
    assert dumped["phase"] == "COMMITTED" and dumped["allowed_tools"] == ["get_job_context"]
    plain = ToolError(code=ErrorCode.STALE_VERSION, message="x").model_dump(mode="json")
    assert plain["phase"] is None and plain["allowed_tools"] == []


# ---- change request 4: rule ids ---------------------------------------------

def test_there_are_eleven_rules_r01_to_r11():
    assert [r.value for r in RuleId] == [f"R{n:02d}" for n in range(1, 12)]


# ---- change request 5: money and versions are in the hash -------------------

def priced(**kw):
    line = {"part_id": "RF-410A", "qty": 2000, "coverage": "excluded", "rate_paise": 320,
            "amount_paise": 640000}
    line.update(kw)
    return body(lines=[DraftLine(**line)], contract_id="C7")


@pytest.mark.parametrize("change", [
    {"rate_paise": 330, "amount_paise": 660000},   # rate changed
    {"amount_paise": 640001},                      # amount changed alone
    {"coverage": "covered", "billable": False},    # contract now covers it
    {"billable": False},                           # who pays changed
])
def test_hash_changes_when_money_or_coverage_changes(change):
    assert canonical_hash(priced()) != canonical_hash(priced(**change))


def test_hash_changes_with_contract_and_rules_version():
    base = priced()
    other_contract = base.model_copy(update={"contract_id": "C8"})
    no_contract = base.model_copy(update={"contract_id": None})
    other_rules = base.model_copy(update={"rules_version": "v2"})
    hashes = {canonical_hash(b) for b in (base, other_contract, no_contract, other_rules)}
    assert len(hashes) == 4


def test_hash_still_ignores_notes_and_order_with_pricing():
    a = body(lines=[DraftLine(part_id="PT-01", qty=1, amount_paise=0, rate_paise=420000),
                    DraftLine(part_id="RF-410A", qty=1, rate_paise=320, amount_paise=320)], notes="x")
    b = body(lines=[DraftLine(part_id="RF-410A", qty=1, rate_paise=320, amount_paise=320),
                    DraftLine(part_id="PT-01", qty=1, amount_paise=0, rate_paise=420000)], notes="y")
    assert canonical_hash(a) == canonical_hash(b)


def test_money_fields_are_integers_and_not_negative():
    with pytest.raises(ValidationError):
        DraftLine(part_id="PT-01", qty=1, amount_paise=-1)
    with pytest.raises(ValidationError):
        DraftLine(part_id="PT-01", qty=1, rate_paise=-5)
