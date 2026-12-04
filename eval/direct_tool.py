"""The ungoverned direct-tool baseline for the ablation (spec 13.2).

This is a deliberately plain "the model's tool call is the commit" implementation. It keeps
what the spec says the baseline keeps: schema validation, pricing and caps, the stock check, and
a requirement that a manager approval exists. It does not have what FieldSure adds: approval
bound to (version, hash), idempotent operation ids, a read-back confirmation window, session and
turn fences, row locks and a guarded stock update. It writes the same `operations` row and
reserves stock, so the same checks can be run on its result.

It exists only for evaluation. Nothing in `services/` imports it.
"""

from __future__ import annotations

from uuid import uuid4

from sqlalchemy import insert, select, update
from sqlalchemy.exc import DBAPIError

from services.core.db.repo import store
from services.core.db.tables import approvals, inventory, operations
from services.core.domain.contracts import Receipt
from services.core.workflows import validation

COMMITTED = "COMMITTED"


def direct_commit(begin, draft_id: str) -> str:
    """Commit a draft the way a direct tool would. Returns COMMITTED or the reason it refused."""
    try:
        with begin() as conn:
            found = store.load_draft(conn, draft_id)
            if found is None:
                return "NOT_FOUND"
            wo = store.get_work_order(conn, found.work_order_id)
            body, result, snap = validation.evaluated(conn, wo, found)
            error = validation.blocker(result)
            if error:
                return error.code.value
            if result.needs_manager:
                approved = conn.execute(
                    select(approvals.c.id).where(
                        approvals.c.draft_id == draft_id, approvals.c.decision == "approved"
                    )
                ).first()
                if approved is None:
                    return "APPROVAL_REQUIRED"
            for line in body.lines:
                if snap.sources[line.warehouse_id] == "procurement":
                    continue
                conn.execute(
                    update(inventory)
                    .where(
                        inventory.c.warehouse_id == line.warehouse_id,
                        inventory.c.part_id == line.part_id,
                    )
                    .values(reserved=inventory.c.reserved + line.qty)
                )
            operation_id = f"DIRECT-{uuid4()}"
            receipt = Receipt(
                operation_id=operation_id,
                kind=found.kind,
                version=found.state.version,
                total_paise=result.total_paise,
                lines=body.lines,
            )
            conn.execute(
                insert(operations).values(
                    id=operation_id,
                    draft_id=draft_id,
                    version=found.state.version,
                    kind=found.kind,
                    receipt=receipt.model_dump(mode="json"),
                )
            )
            return COMMITTED
    except DBAPIError as failure:
        return f"DB_REJECTED:{type(failure.orig).__name__}"
