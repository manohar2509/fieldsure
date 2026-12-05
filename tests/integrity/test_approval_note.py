"""The manager's decision note is stored on the approval and shown to the technician (CR29)."""
import pytest

from services.core.domain.contracts import DraftLine, RequestApproval
from services.core.domain.results import ApprovalDecisionRequest
from services.core.workflows import approvals, tools, views
from tests.integrity.helpers import ctx, patch

pytestmark = pytest.mark.integrity


def _sent(conn, fences):
    d = patch(conn, fences, add=[DraftLine(part_id="RF-410A", qty=2000, warehouse_id="V-17"),
                                DraftLine(part_id="PT-01", qty=1, warehouse_id="DEPOT-MADHAPUR")])
    assert d.ok
    sent = tools.request_approval(conn, "T-17", "WO-4412",
                                  RequestApproval(ctx=ctx(d.draft_id, d.version)), fences)
    assert sent.ok
    return d


def _decide(conn, d, note):
    reply = approvals.decide(conn, "M-03", d.draft_id, ApprovalDecisionRequest(
        version=d.version, hash=d.canonical_hash, decision="rejected", note=note))
    assert reply["ok"]


def _note(view):
    return [a.note for a in view.approvals]


def test_a_rejection_note_reaches_the_technician_and_the_manager_not_ops(conn, fences):
    d = _sent(conn, fences)
    _decide(conn, d, "  Use the covered part first  ")
    assert _note(views.draft_view(conn, "T-17", d.draft_id)) == ["Use the covered part first"]
    assert _note(views.draft_view(conn, "M-03", d.draft_id)) == ["Use the covered part first"]
    ops = views.draft_view(conn, "O-01", d.draft_id)
    assert not isinstance(ops, views.ToolError) and _note(ops) == [None]


def test_no_note_gives_null(conn, fences):
    d = _sent(conn, fences)
    _decide(conn, d, None)
    assert _note(views.draft_view(conn, "T-17", d.draft_id)) == [None]
