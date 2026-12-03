"""Parts fitted to each asset: resolving names and rejecting parts."""

import pytest

from services.core.db.repo import sessions
from services.core.db.repo.sessions import PgFences
from services.core.domain.contracts import (
    ApplyDraftPatch,
    DraftLine,
    ErrorCode,
    ToolError,
)
from services.core.workflows import tools
from tests.integrity.helpers import session_ctx, spoken

pytestmark = pytest.mark.integrity


def test_pressure_sensor_is_one_part_on_vrf_02_and_a_question_on_vrf_05(conn):
    one_part = spoken(conn, "pressure sensor", "VRF-02")
    assert one_part.status == "resolved" and [c.part_id for c in one_part.candidates] == ["PT-01"]
    two = spoken(conn, "pressure sensor", "VRF-05")
    assert two.status == "ambiguous" and {c.part_id for c in two.candidates} == {"PT-S", "PT-D"}


def test_a_part_not_fitted_to_the_asset_does_not_resolve(conn):
    r = spoken(conn, "expansion valve", "VRF-05")
    assert r.status == "unknown" and "not fitted" in r.message
    assert spoken(conn, "suction sensor", "VRF-02").status == "unknown"


def test_loose_name_is_limited_to_fitted_parts(conn):
    r = spoken(conn, "sensor", "VRF-02")
    assert r.status == "ambiguous" and [c.part_id for c in r.candidates] == ["PT-01"]


def test_patch_rejects_a_part_not_fitted_to_the_job_equipment(conn):
    sessions.open_session(conn, "T-17", "s1")
    f = PgFences(conn)
    r = tools.apply_draft_patch(conn, "T-17", "WO-4412", ApplyDraftPatch(
        ctx=session_ctx("s1"), add=[DraftLine(part_id="PT-D", qty=1)]), f)
    assert isinstance(r, ToolError) and r.code is ErrorCode.UNKNOWN_PART
    assert "not fitted" in r.message
    # The same part is accepted on the job whose equipment has it (VRF-05).
    ok = tools.apply_draft_patch(conn, "T-17", "WO-4420", ApplyDraftPatch(
        ctx=session_ctx("s1"), add=[DraftLine(part_id="PT-D", qty=1)]), f)
    assert ok.ok
