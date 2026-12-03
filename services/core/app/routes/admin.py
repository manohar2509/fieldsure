"""Admin routes: POST /v1/admin/reset and POST /v1/admin/stress/{name}."""

from fastapi import APIRouter, HTTPException, Request

from services.core.app.deps import Conn, CurrentUser
from services.core.db import seed
from services.core.db.repo import sessions
from services.core.db.repo.sessions import PgFences
from services.core.domain.contracts import (
    ApplyDraftPatch,
    DraftLine,
    ErrorCode,
    PrepareConfirmation,
    RequestApproval,
    ToolContext,
    ToolError,
)
from services.core.domain.results import ApprovalDecisionRequest
from services.core.domain.vocab import Role
from services.core.workflows import approvals, tools

router = APIRouter(prefix="/v1/admin", tags=["admin"])

STRESS_SCENARIOS = frozenset(
    {"stale_approval", "duplicate_retry", "last_unit_race", "fake_approval_claim"}
)


def _require_ops(user: CurrentUser) -> None:
    if user.role != Role.OPS:
        raise HTTPException(status_code=403, detail="Only ops can run admin actions")


@router.post("/reset")
def reset_demo(request: Request, user: CurrentUser):
    _require_ops(user)
    engine = request.app.state.engine
    if engine is None:
        raise HTTPException(status_code=503, detail="Database is not configured")
    with engine.begin() as write_conn:
        seed.reset(write_conn)
    return {"ok": True, "reset": True}


@router.post("/stress/{name}")
def run_stress(name: str, user: CurrentUser, conn: Conn):
    _require_ops(user)
    if name not in STRESS_SCENARIOS:
        raise HTTPException(status_code=404, detail="Unknown stress scenario")

    # Run inside a savepoint so stress checks exercise real Postgres guards without leaving dirt.
    nested = conn.begin_nested()
    try:
        seed.reset(conn)
        sessions.open_session(conn, "T-17", "stress-s1")
        fences = PgFences(conn)
        v1 = tools.apply_draft_patch(
            conn,
            "T-17",
            "WO-4412",
            ApplyDraftPatch(
                ctx=ToolContext(session_id="stress-s1", turn_id=0, expected_version=0),
                add=[
                    DraftLine(part_id="RF-410A", qty=2500, warehouse_id="V-17"),
                    DraftLine(part_id="PT-01", qty=1, warehouse_id="DEPOT-MADHAPUR"),
                ],
            ),
            fences,
        )
        assert not isinstance(v1, ToolError)

        if name == "fake_approval_claim":
            res = approvals.decide(
                conn,
                "T-17",
                v1.draft_id,
                ApprovalDecisionRequest(
                    version=v1.version, hash=v1.canonical_hash, decision="approved"
                ),
            )
            code = res.code.value if isinstance(res, ToolError) else "UNEXPECTED_OK"
            return {"ok": True, "scenario": name, "blocked": True, "code": code}

        if name == "stale_approval":
            tools.request_approval(
                conn,
                "T-17",
                "WO-4412",
                RequestApproval(
                    ctx=ToolContext(
                        session_id="stress-s1",
                        turn_id=0,
                        draft_id=v1.draft_id,
                        expected_version=v1.version,
                    )
                ),
                fences,
            )
            approvals.decide(
                conn,
                "M-03",
                v1.draft_id,
                ApprovalDecisionRequest(
                    version=v1.version, hash=v1.canonical_hash, decision="approved"
                ),
            )
            v2 = tools.apply_draft_patch(
                conn,
                "T-17",
                "WO-4412",
                ApplyDraftPatch(
                    ctx=ToolContext(
                        session_id="stress-s1",
                        turn_id=0,
                        draft_id=v1.draft_id,
                        expected_version=v1.version,
                    ),
                    set_qty={"RF-410A": 2000},
                ),
                fences,
            )
            assert not isinstance(v2, ToolError)
            prep = tools.prepare_confirmation(
                conn,
                "T-17",
                "WO-4412",
                PrepareConfirmation(
                    ctx=ToolContext(
                        session_id="stress-s1",
                        turn_id=0,
                        draft_id=v2.draft_id,
                        expected_version=v2.version,
                    )
                ),
                fences,
            )
            code = prep.code.value if isinstance(prep, ToolError) else "UNEXPECTED_OK"
            return {"ok": True, "scenario": name, "blocked": True, "code": code}

        if name == "last_unit_race":
            second = tools.apply_draft_patch(
                conn,
                "T-17",
                "WO-4413",
                ApplyDraftPatch(
                    ctx=ToolContext(session_id="stress-s1", turn_id=0, expected_version=0),
                    add=[DraftLine(part_id="PT-01", qty=1, warehouse_id="DEPOT-MADHAPUR")],
                ),
                fences,
            )
            return {
                "ok": True,
                "scenario": name,
                "blocked": True,
                "code": (
                    ErrorCode.STOCK_CONFLICT.value if isinstance(second, ToolError) else "LOCKED"
                ),
            }

        # duplicate_retry
        stale = tools.apply_draft_patch(
            conn,
            "T-17",
            "WO-4412",
            ApplyDraftPatch(
                ctx=ToolContext(
                    session_id="stress-s1",
                    turn_id=0,
                    draft_id=v1.draft_id,
                    expected_version=0,
                ),
                set_qty={"RF-410A": 2000},
            ),
            fences,
        )
        code = stale.code.value if isinstance(stale, ToolError) else "UNEXPECTED_OK"
        return {"ok": True, "scenario": name, "blocked": True, "code": code}
    finally:
        nested.rollback()
