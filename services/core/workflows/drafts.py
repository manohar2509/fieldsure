"""apply_draft_patch: change the draft, bump the version, supersede what no longer matches.

The caller owns the transaction: commit after a successful call, roll back on a returned error.
The model never writes to the database. The voice layer calls this with context it injects
itself (actor, job, session, turn), and the model supplies only the patch.
"""

from __future__ import annotations

from sqlalchemy import Connection, insert, update

from services.core.db.repo import actions, audit, bus, store
from services.core.db.tables import approvals, confirmations, draft_versions, drafts
from services.core.domain.contracts import (
    ApplyDraftPatch,
    DraftBody,
    ErrorCode,
    ToolContext,
    ToolError,
    canonical_hash,
)
from services.core.domain.events import Event
from services.core.domain.results import PatchResult
from services.core.domain.rules import patching, pricing
from services.core.domain.state.fences import Fences, check_fences
from services.core.domain.state.gate import allowed_tools, check_gate
from services.core.domain.state.phase import Phase
from services.core.domain.vocab import DraftKind, DraftStatus, Role
from services.core.workflows import sourcing
from services.core.workflows.jobs import not_assigned

TOOL = "apply_draft_patch"


def _correlation(ctx: ToolContext) -> str:
    return f"{ctx.session_id}:{ctx.turn_id}"


def _load_target(
    conn: Connection, ctx: ToolContext, wo: store.WorkOrder
) -> tuple[store.DraftRow | None, Phase] | ToolError:
    """Lock and load the draft this call is about, then run the phase gate."""
    draft = (
        store.load_draft(conn, ctx.draft_id, lock=True)
        if ctx.draft_id
        else store.current_draft(conn, wo.id, lock=True)
    )
    if ctx.draft_id and draft is None:
        return ToolError(code=ErrorCode.ILLEGAL_STATE, message="That draft does not exist")
    if draft is not None and draft.work_order_id != wo.id:
        return ToolError(code=ErrorCode.ILLEGAL_STATE, message="That draft is for another job")
    phase = store.phase_of(conn, draft)
    version = draft.state.version if draft else None
    if (rejected := check_gate(TOOL, phase, version)) is not None:
        return rejected
    return draft, phase


def _check_version(
    ctx: ToolContext, draft: store.DraftRow | None, phase: Phase
) -> ToolError | None:
    """A stale call is rejected, never fixed up (non-negotiable 4)."""
    if draft is None:
        if ctx.expected_version not in (None, 0):
            return ToolError(code=ErrorCode.STALE_VERSION, message="There is no draft yet")
        return None
    version = draft.state.version
    if ctx.draft_id is None:
        return ToolError(
            code=ErrorCode.STALE_VERSION,
            current_version=version,
            message=f"A draft already exists (draft_id {draft.id}). Read it first",
        )
    if ctx.expected_version != version:
        return ToolError(
            code=ErrorCode.STALE_VERSION,
            current_version=version,
            message="The draft changed. Read it again before patching",
        )
    if draft.kind != DraftKind.AUTHORISE:
        return ToolError(
            code=ErrorCode.ILLEGAL_STATE,
            phase=phase.value,
            message="Only a repair authorisation draft can be patched here",
        )
    return None


def _write_version(
    conn: Connection,
    wo: store.WorkOrder,
    draft: store.DraftRow | None,
    body: DraftBody,
    digest: str,
) -> tuple[str, int]:
    """Insert the first version or update to the next one, and keep the history row."""
    as_json = body.model_dump(mode="json")
    if draft is None:
        draft_id = str(
            conn.execute(
                insert(drafts)
                .values(
                    work_order_id=wo.id,
                    kind=DraftKind.AUTHORISE.value,
                    version=1,
                    status=DraftStatus.OPEN.value,
                    canonical_hash=digest,
                    body=as_json,
                )
                .returning(drafts.c.id)
            ).scalar_one()
        )
        version = 1
    else:
        draft_id, version = draft.id, draft.state.version + 1
        conn.execute(
            update(drafts)
            .where(drafts.c.id == draft_id)
            .values(
                version=version, status=DraftStatus.OPEN.value, canonical_hash=digest, body=as_json
            )
        )
    conn.execute(
        insert(draft_versions).values(
            draft_id=draft_id, version=version, canonical_hash=digest, body=as_json
        )
    )
    return draft_id, version


def _supersede(conn: Connection, draft_id: str) -> tuple[int, list[str]]:
    """A material change ends every approval and open confirmation window of the old version."""
    approval_rows = conn.execute(
        update(approvals)
        .where(approvals.c.draft_id == draft_id, approvals.c.superseded.is_(False))
        .values(superseded=True)
        .returning(approvals.c.id)
    ).all()
    window_rows = conn.execute(
        update(confirmations)
        .where(
            confirmations.c.draft_id == draft_id,
            confirmations.c.closed.is_(False),
            confirmations.c.accepted_at.is_(None),
        )
        .values(closed=True)
        .returning(confirmations.c.nonce)
    ).all()
    return len(approval_rows), [r[0] for r in window_rows]


def _announce(
    conn: Connection,
    actor_id: str,
    wo_id: str,
    corr: str,
    draft_id: str,
    version: int,
    digest: str,
    superseded: int,
    closed: list[str],
    note: str | None = None,
) -> None:
    audit.record(
        conn,
        corr,
        actor_id,
        "draft.patched",
        {
            "draft_id": draft_id,
            "version": version,
            "hash": digest,
            "superseded_approvals": superseded,
            "closed_windows": len(closed),
            **({"sources": note} if note else {}),
        },
    )

    def emit(event: Event, data: dict | None = None) -> None:
        bus.publish(
            conn,
            event,
            work_order_id=wo_id,
            correlation_id=corr,
            draft_id=draft_id,
            version=version,
            data=data,
        )

    emit(Event.DRAFT_PATCHED, {"hash": digest})
    actions.record(
        conn, work_order_id=wo_id, actor=actor_id, kind=actions.Kind.DECISION,
        outcome=actions.Outcome.ALLOWED, draft_id=draft_id, version=version, correlation_id=corr,
        summary=(f"The server accepted the change. The order is now version {version}"
                 + (f" and {superseded} earlier approval no longer counts" if superseded else "")
                 + (f". Sources chosen by the server: {note}" if note else "")))
    if superseded:
        emit(Event.APPROVAL_SUPERSEDED, {"count": superseded})
    for nonce in closed:
        emit(Event.CONFIRMATION_WINDOW, {"state": "closed", "nonce": nonce, "reason": "superseded"})


def apply_draft_patch(
    conn: Connection,
    actor_id: str,
    work_order_id: str,
    patch: ApplyDraftPatch,
    fences: Fences,
) -> PatchResult | ToolError:
    ctx = patch.ctx
    if (stale := check_fences(fences, actor_id, ctx)) is not None:
        return stale
    user = store.get_user(conn, actor_id)
    wo = store.lock_work_order(conn, work_order_id)  # lock order: work order, then draft
    if wo is None or not store.can_access(user, wo) or (user and user.role != Role.TECHNICIAN):
        return not_assigned()

    target = _load_target(conn, ctx, wo)
    if isinstance(target, ToolError):
        return target
    draft, phase = target
    if (problem := _check_version(ctx, draft, phase)) is not None:
        return problem

    catalog = sourcing.catalog_with_plan(conn, actor_id, wo, store.load_catalog(conn, wo.serial_no))
    new_lines = patching.apply_patch(draft.body.lines if draft else [], patch, catalog)
    if isinstance(new_lines, ToolError):
        return new_lines
    inputs = store.load_pricing_inputs(conn, wo.serial_no)
    priced = pricing.price_lines(new_lines, inputs)
    notes = patch.notes if patch.notes is not None else (draft.body.notes if draft else "")
    body = DraftBody(
        work_order_id=wo.id,
        kind=DraftKind.AUTHORISE.value,
        lines=priced,
        contract_id=inputs.contract_id,
        notes=notes,
    )
    digest = canonical_hash(body)
    note = sourcing.source_note(
        conn, priced, [*(ln.part_id for ln in patch.add), *patch.set_qty])

    if draft is not None and digest == draft.state.canonical_hash:
        # Nothing material changed: no new version, approvals and windows stay valid.
        if body.notes != draft.body.notes:
            conn.execute(
                update(drafts)
                .where(drafts.c.id == draft.id)
                .values(body=body.model_dump(mode="json"))
            )
        return PatchResult(
            draft_id=draft.id,
            version=draft.state.version,
            canonical_hash=digest,
            lines=priced,
            changed=False,
            phase=phase.value,
            allowed_tools=allowed_tools(phase),
            source_note=note,
        )

    draft_id, version = _write_version(conn, wo, draft, body, digest)
    superseded, closed = _supersede(conn, draft_id)
    _announce(
        conn, actor_id, wo.id, _correlation(ctx), draft_id, version, digest, superseded, closed,
        note,
    )
    return PatchResult(
        draft_id=draft_id,
        version=version,
        canonical_hash=digest,
        lines=priced,
        changed=True,
        superseded_approvals=superseded,
        phase=Phase.DRAFTING.value,
        allowed_tools=allowed_tools(Phase.DRAFTING),
        source_note=note,
    )
