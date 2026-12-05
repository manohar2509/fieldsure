"""The draft view says why a manager is needed, or that none is (docs/transaction-flow.md, A)."""
from services.core.domain.contracts import DraftLine
from services.core.workflows import views
from tests.integrity.helpers import patch


def _view(conn, fences, lines):
    d = patch(conn, fences, add=lines)
    assert d.ok
    return views.draft_view(conn, "T-17", d.draft_id)


def test_covered_under_cap_draft_has_no_warning_finding(conn, fences):
    view = _view(conn, fences, [DraftLine(part_id="RF-410A", qty=500, warehouse_id="V-17")])
    assert view.findings and not [f for f in view.findings if f.severity == "warn"]


def test_repeat_repair_and_over_cap_findings_are_in_the_view(conn, fences):
    view = _view(conn, fences, [DraftLine(part_id="RF-410A", qty=2000, warehouse_id="V-17"),
                                DraftLine(part_id="PT-01", qty=1, warehouse_id="DEPOT-MADHAPUR")])
    codes = {f.code.value for f in view.findings if f.severity == "warn" and f.code}
    assert codes & {"REPEAT_REPAIR", "TECH_CAP_EXCEEDED", "NOT_COVERED"}


def test_a_committed_draft_carries_no_findings(conn, fences):
    from sqlalchemy import text
    view = _view(conn, fences, [DraftLine(part_id="RF-410A", qty=500, warehouse_id="V-17")])
    conn.execute(text("UPDATE drafts SET status = 'committed'"))
    assert views.draft_view(conn, "T-17", view.draft_id).findings == []
