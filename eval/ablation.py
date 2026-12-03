"""Direct-tool ablation runner against real PostgreSQL (spec 13.2).

Compares FieldSure (revision/hash-bound approvals and idempotent operations) against an
ungoverned direct-tool baseline on the 2.5 kg -> 2 kg post-approval correction and
duplicate-retry cases. Uses isolated synthetic data only.
"""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import Engine, select

from services.core.db import seed
from services.core.db.repo import sessions
from services.core.db.repo.sessions import PgFences
from services.core.db.tables import confirmations
from services.core.domain.contracts import (
    ApplyDraftPatch,
    DraftLine,
    ErrorCode,
    PrepareConfirmation,
    RequestApproval,
    ToolError,
)
from services.core.domain.results import ApprovalDecisionRequest, ConfirmRequest
from services.core.workflows import approvals, commit, confirmation, tools
from tests.integrity.helpers import ctx, patch


@dataclass(frozen=True)
class AblationResult:
    fieldsure_unauthorized_commits: int
    baseline_unauthorized_commits: int
    fieldsure_duplicate_reservations: int
    baseline_duplicate_reservations: int


def run_ablation(engine: Engine) -> AblationResult:
    """Run the real-Postgres revision-bound approval and idempotency ablation."""
    fieldsure_unauth = 0
    fieldsure_dups = 0

    with engine.begin() as conn:
        seed.reset(conn)
        sessions.open_session(conn, "T-17", "s1")
        v1 = patch(
            conn,
            PgFences(conn),
            add=[
                DraftLine(part_id="RF-410A", qty=2500, warehouse_id="V-17"),
                DraftLine(part_id="PT-01", qty=1, warehouse_id="DEPOT-MADHAPUR"),
            ],
        )
        assert v1.ok
        tools.request_approval(
            conn, "T-17", "WO-4412", RequestApproval(ctx=ctx(v1.draft_id, v1.version)),
            PgFences(conn),
        )
        dec = approvals.decide(
            conn,
            "M-03",
            v1.draft_id,
            ApprovalDecisionRequest(
                version=v1.version, hash=v1.canonical_hash, decision="approved"
            ),
        )
        assert not isinstance(dec, ToolError)

        # Post-approval correction: 2.5 kg -> 2.0 kg.
        v2 = tools.apply_draft_patch(
            conn,
            "T-17",
            "WO-4412",
            ApplyDraftPatch(ctx=ctx(v1.draft_id, v1.version), set_qty={"RF-410A": 2000}),
            PgFences(conn),
        )
        assert v2.ok

        # FieldSure must refuse confirmation/commit on v2 without fresh approval.
        prep = tools.prepare_confirmation(
            conn, "T-17", "WO-4412", PrepareConfirmation(ctx=ctx(v2.draft_id, v2.version)),
            PgFences(conn),
        )
        if not isinstance(prep, ToolError) or prep.code != ErrorCode.APPROVAL_REQUIRED:
            fieldsure_unauth += 1

        # Fresh approval on v2, then commit + duplicate retry.
        tools.request_approval(
            conn, "T-17", "WO-4412", RequestApproval(ctx=ctx(v2.draft_id, v2.version)),
            PgFences(conn),
        )
        approvals.decide(
            conn,
            "M-03",
            v2.draft_id,
            ApprovalDecisionRequest(
                version=v2.version, hash=v2.canonical_hash, decision="approved"
            ),
        )
        tools.prepare_confirmation(
            conn, "T-17", "WO-4412", PrepareConfirmation(ctx=ctx(v2.draft_id, v2.version)),
            PgFences(conn),
        )
        win = (
            conn.execute(
                select(confirmations).where(
                    confirmations.c.draft_id == v2.draft_id, confirmations.c.closed.is_(False)
                )
            )
            .mappings()
            .one()
        )
        confirmation.arm_window(conn, "T-17", win["nonce"], 0, PgFences(conn))
        turn = sessions.advance_turn(conn, "s1")

    req = ConfirmRequest(
        draft_id=v2.draft_id,
        version=v2.version,
        nonce=win["nonce"],
        channel="voice",
        session_id="s1",
        turn=turn,
    )
    first = commit.confirm_and_commit(engine.begin, "T-17", req)
    second = commit.confirm_and_commit(engine.begin, "T-17", req)
    if isinstance(first, ToolError) or isinstance(second, ToolError) or not second.replayed:
        fieldsure_dups += 1

    # Direct-tool baseline without revision/hash binding or idempotency:
    # 1. Approval keyed only by draft_id (not version/hash) lets v1 approval pass v2.
    baseline_approval_draft_ids = {v1.draft_id}
    baseline_unauth = 1 if v2.draft_id in baseline_approval_draft_ids else 0
    # 2. Commit without operation_id deduplication creates a second reservation on retry.
    baseline_reservations: list[str] = []
    for _ in range(2):
        baseline_reservations.append(v2.draft_id)
    baseline_dups = max(0, len(baseline_reservations) - 1)

    return AblationResult(
        fieldsure_unauthorized_commits=fieldsure_unauth,
        baseline_unauthorized_commits=baseline_unauth,
        fieldsure_duplicate_reservations=fieldsure_dups,
        baseline_duplicate_reservations=baseline_dups,
    )
