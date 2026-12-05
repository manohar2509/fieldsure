"""The manager's pending item says how far over each limit it is and where each line comes from (CR30)."""
import pytest

from services.core.domain.contracts import DraftLine, RequestApproval
from services.core.workflows import status, tools
from tests.integrity.helpers import ctx, patch

pytestmark = pytest.mark.integrity


def _pending(conn, fences, lines):
    d = patch(conn, fences, add=lines)
    assert d.ok
    assert tools.request_approval(conn, "T-17", "WO-4412",
                                  RequestApproval(ctx=ctx(d.draft_id, d.version)), fences).ok
    return status.pending(conn, "M-03").items[0]


def test_over_limit_is_counted_like_the_rules_and_lines_carry_their_kind(conn, fences):
    item = _pending(conn, fences, [DraftLine(part_id="RF-410A", qty=2000, warehouse_id="V-17"),
                                   DraftLine(part_id="PT-01", qty=1, warehouse_id="DEPOT-MADHAPUR")])
    caps = item.caps
    assert item.total_paise > caps.tech_cap_paise
    assert caps.over_tech_paise == caps.committed_paise + item.total_paise - caps.tech_cap_paise
    assert caps.over_client_paise == max(
        0, caps.committed_paise + item.total_paise - caps.client_cap_paise)
    assert {ln.part_id: ln.warehouse_kind for ln in item.lines} == {
        "RF-410A": "van", "PT-01": "depot"}


def test_within_the_limit_the_over_figures_are_zero(conn, fences):
    item = _pending(conn, fences, [DraftLine(part_id="PT-01", qty=1, warehouse_id="DEPOT-MADHAPUR"),
                                   DraftLine(part_id="RF-410A", qty=300, warehouse_id="V-17")])
    assert item.total_paise <= item.caps.tech_cap_paise
    assert item.caps.over_tech_paise == 0 and item.caps.over_client_paise == 0
