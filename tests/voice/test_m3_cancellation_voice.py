"""Voice M3 tests: propose_cancellation exposure, runtime quantity verification, and gate."""

from types import SimpleNamespace

import pytest
from sqlalchemy import select

from services.core.db import seed
from services.core.db.repo import sessions
from services.core.db.repo.sessions import PgFences
from services.core.db.tables import confirmations
from services.core.domain.contracts import (
    DraftLine,
    ErrorCode,
    PrepareConfirmation,
    RequestApproval,
    ToolError,
    ValidateDraft,
)
from services.core.domain.results import ApprovalDecisionRequest, ConfirmRequest
from services.core.voice.tools import SessionRuntime, make_before_tool_callback, make_tools
from services.core.workflows import approvals, commit, confirmation, tools
from tests.integrity.helpers import ctx, patch

pytestmark = pytest.mark.asyncio


def _authorise_hero(engine):
    with engine.begin() as conn:
        seed.reset(conn)
        sessions.open_session(conn, "T-17", "s1")
        draft = patch(
            conn,
            PgFences(conn),
            add=[
                DraftLine(part_id="RF-410A", qty=2000, warehouse_id="V-17"),
                DraftLine(part_id="PT-01", qty=1, warehouse_id="DEPOT-MADHAPUR"),
            ],
        )
        assert draft.ok
        ev = tools.validate_draft(
            conn, "T-17", "WO-4412", ValidateDraft(ctx=ctx(draft.draft_id, draft.version)),
            PgFences(conn),
        )
        assert ev.needs_manager
        req = tools.request_approval(
            conn, "T-17", "WO-4412", RequestApproval(ctx=ctx(draft.draft_id, draft.version)),
            PgFences(conn),
        )
        assert req.ok
        dec = approvals.decide(
            conn,
            "M-03",
            draft.draft_id,
            ApprovalDecisionRequest(
                version=draft.version, hash=draft.canonical_hash, decision="approved"
            ),
        )
        assert not isinstance(dec, ToolError), dec
        prep = tools.prepare_confirmation(
            conn,
            "T-17",
            "WO-4412",
            PrepareConfirmation(ctx=ctx(draft.draft_id, draft.version)),
            PgFences(conn),
        )
        assert prep.ok
        win = (
            conn.execute(
                select(confirmations).where(
                    confirmations.c.draft_id == draft.draft_id, confirmations.c.closed.is_(False)
                )
            )
            .mappings()
            .one()
        )
        assert confirmation.arm_window(conn, "T-17", win["nonce"], 0, PgFences(conn))["ok"]
        turn = sessions.advance_turn(conn, "s1")

    reply = commit.confirm_and_commit(
        engine.begin,
        "T-17",
        ConfirmRequest(
            draft_id=draft.draft_id,
            version=draft.version,
            nonce=win["nonce"],
            channel="voice",
            session_id="s1",
            turn=turn,
        ),
    )
    assert not isinstance(reply, ToolError), reply
    return reply.receipt.operation_id, draft.version, turn


async def test_voice_propose_cancellation_runtime_quantity_and_post_commit_resolve(engine):
    op_id, auth_version, turn = _authorise_hero(engine)
    rt = SessionRuntime(
        actor_id="T-17",
        work_order_id="WO-4412",
        serial_no="VRF-02",
        session_id="s1",
        begin=engine.begin,
        make_fences=PgFences,
        turn=turn,
        response_turn=turn,
        response_open=True,
    )
    guard = make_before_tool_callback(rt)
    by_name = {fn.__name__: fn for fn in make_tools(rt)}

    # resolve_part is allowed after commit so the technician can name a part to cancel.
    assert await guard(SimpleNamespace(name="resolve_part"), {}, None) is None
    # apply_draft_patch is still blocked after commit.
    blocked = await guard(SimpleNamespace(name="apply_draft_patch"), {}, None)
    assert blocked is not None and blocked["code"] == ErrorCode.ILLEGAL_STATE.value

    # Ambiguous spoken quantity returns CLARIFY without creating a draft.
    rt.last_utterance = "kuch kilo"
    ambig = await by_name["propose_cancellation"](
        expected_version=auth_version,
        original_operation_id=op_id,
        expected_work_order_version=2,
        part_ids=["RF-410A"],
        quantities={"RF-410A": 1500},
    )
    assert ambig["ok"] is False and ambig["code"] == ErrorCode.CLARIFY.value

    # Disagreement between spoken phrase (3 kg) and model argument (1500 g) returns CLARIFY.
    rt.last_utterance = "teen kilo"
    mismatch = await by_name["propose_cancellation"](
        expected_version=auth_version,
        original_operation_id=op_id,
        expected_work_order_version=2,
        part_ids=["RF-410A"],
        quantities={"RF-410A": 1500},
    )
    assert mismatch["ok"] is False and mismatch["code"] == ErrorCode.CLARIFY.value

    # Matching spoken phrase ("dedh kilo" = 1500 g) succeeds and creates the cancel draft.
    rt.last_utterance = "dedh kilo"
    created = await by_name["propose_cancellation"](
        expected_version=auth_version,
        original_operation_id=op_id,
        expected_work_order_version=2,
        part_ids=["RF-410A"],
        quantities={"RF-410A": 1500},
    )
    assert created["ok"] is True
    assert created["version"] == 1
    assert created["remaining_total_paise"] == 160000
    assert "prepare_confirmation" in created["allowed_tools"]
    assert "apply_draft_patch" not in created["allowed_tools"]

    # Editing the cancel draft via propose_cancellation is allowed by the gate.
    assert await guard(SimpleNamespace(name="propose_cancellation"), {}, None) is None
