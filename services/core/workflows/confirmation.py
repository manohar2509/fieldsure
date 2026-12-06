"""Read-back windows, fenced playback arming and explicit closure."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

from sqlalchemy import func, insert, select, update

from services.core.db.repo import actions, bus, store
from services.core.db.tables import confirmations, live_sessions, parts, users, warehouses
from services.core.domain import flow_status, procurement, readback
from services.core.domain.contracts import ErrorCode, ToolContext, ToolError
from services.core.domain.events import Event
from services.core.domain.results import ConfirmationReply
from services.core.domain.state.fences import check_fences
from services.core.domain.state.gate import allowed_tools
from services.core.domain.vocab import WarehouseKind
from services.core.workflows import approvals, validation
from services.core.workflows.jobs import not_assigned

_STEPS = {
    "opened": "The server wrote the read-back and opened the confirm window",
    "accepted": "The technician's confirmation was accepted",
}


def emit(conn, draft, data, correlation_id=None):
    step = _STEPS.get(data.get("state"))
    if step:
        actions.record(
            conn, work_order_id=draft.work_order_id, actor="server",
            kind=actions.Kind.CONFIRMATION, draft_id=draft.id, version=draft.state.version,
            summary=step + (f" ({data['channel']})" if data.get("channel") else ""))
    bus.publish(
        conn,
        Event.CONFIRMATION_WINDOW,
        work_order_id=draft.work_order_id,
        draft_id=draft.id,
        version=draft.state.version,
        correlation_id=correlation_id or draft.id,
        data=data,
    )


def prepare_confirmation(conn, actor_id, work_order_id, request, fences):
    loaded = validation.target(
        conn, actor_id, work_order_id, request.ctx, fences, "prepare_confirmation"
    )
    if isinstance(loaded, ToolError):
        return loaded
    wo, draft, _ = loaded
    body, result, _ = validation.evaluated(conn, wo, draft)
    error = validation.blocker(result) or approvals.require_approval(conn, draft, result)
    if error:
        return error
    if result.canonical_hash != draft.state.canonical_hash:
        return ToolError(
            code=ErrorCode.APPROVAL_MISMATCH, message="Pricing changed. Review the draft"
        )
    old = (
        conn.execute(
            select(confirmations.c.nonce).where(
                confirmations.c.draft_id == draft.id, confirmations.c.closed.is_(False)
            )
        )
        .scalars()
        .all()
    )
    for nonce in old:
        close_window(conn, actor_id, nonce, "replaced")
    spoken = prior_prompts(conn, draft)
    tap_only = flow_status.readback_budget_spent(spoken)
    language = conn.execute(select(users.c.language).where(users.c.id == actor_id)).scalar()
    text, critical = readback.build(
        body,
        store.load_line_catalogue(conn),
        dict(conn.execute(select(warehouses.c.id, warehouses.c.name)).all()),
        store.load_aliases(conn),
        language,
        procured=_procured_sources(conn, body, language),
        to_order=_procured_sources(conn, body, language, to_order=True),
    )
    epoch = conn.execute(
        select(live_sessions.c.epoch).where(live_sessions.c.id == request.ctx.session_id)
    ).scalar()
    nonce = str(uuid4())
    expires = datetime.now(UTC) + timedelta(seconds=120)
    conn.execute(
        insert(confirmations).values(
            draft_id=draft.id,
            version=draft.state.version,
            canonical_hash=draft.state.canonical_hash,
            readback_text=text,
            expires_at=expires,
            actor_id=actor_id,
            session_id=request.ctx.session_id,
            session_epoch=epoch,
            turn=request.ctx.turn_id,
            nonce=nonce,
        )
    )
    emit(
        conn,
        draft,
        {
            "state": "opened",
            "nonce": nonce,
            "critical": critical,
            "readback_text": text,
            "expires_at": expires.isoformat(),
            "hash": draft.state.canonical_hash,
            **({"tap_only": True} if tap_only else {}),
        },
        correlation_id=f"{request.ctx.session_id}:{request.ctx.turn_id}",
    )
    phase = store.phase_of(conn, draft)
    if tap_only:
        # Two read-backs of this version are spent. The card and the Confirm button stay; the
        # agent says one plain line and does not read the text again.
        return ConfirmationReply(
            version=draft.state.version,
            canonical_hash=draft.state.canonical_hash,
            readback_text="",
            say_aloud=flow_status.tap_only_line(language),
            tap_only=True,
            phase=phase.value,
            allowed_tools=allowed_tools(phase, draft.kind),
        )
    return ConfirmationReply(
        version=draft.state.version,
        canonical_hash=draft.state.canonical_hash,
        readback_text=text,
        phase=phase.value,
        allowed_tools=allowed_tools(phase, draft.kind),
    )


def prior_prompts(conn, draft) -> int:
    """How many times this exact draft version was offered for read-back before now.

    One prompt is one agent turn: a model that calls prepare_confirmation twice in the same turn
    is still one prompt. Windows are counted whether they were armed, cut off or replaced."""
    c = confirmations.c
    turns = (
        select(c.session_id, c.turn)
        .where(
            c.draft_id == draft.id,
            c.version == draft.state.version,
            c.canonical_hash == draft.state.canonical_hash,
        )
        .distinct()
        .subquery()
    )
    return int(conn.execute(select(func.count()).select_from(turns)).scalar() or 0)


def arm_window(conn, actor_id, nonce, turn, fences):
    found = (
        conn.execute(select(confirmations).where(confirmations.c.nonce == nonce)).mappings().first()
    )
    if found is None or found["actor_id"] != actor_id:
        return not_assigned()
    error = check_fences(
        fences, actor_id, ToolContext(session_id=found["session_id"], turn_id=turn)
    )
    if error:
        return error
    draft = store.load_draft(conn, str(found["draft_id"]))
    if draft is None:
        return not_assigned()
    store.lock_work_order(conn, draft.work_order_id)
    draft = store.load_draft(conn, draft.id, lock=True)
    if draft is None:
        return not_assigned()
    row = (
        conn.execute(select(confirmations).where(confirmations.c.nonce == nonce).with_for_update())
        .mappings()
        .one()
    )
    if (
        row["closed"]
        or row["accepted_at"]
        or row["version"] != draft.state.version
        or row["canonical_hash"] != draft.state.canonical_hash
    ):
        return ToolError(code=ErrorCode.CONFIRMATION_REQUIRED, message="The window is closed")
    if row["turn"] != turn:
        return ToolError(code=ErrorCode.STALE_TURN, message="Speech interrupted the read-back")
    now = datetime.now(UTC)
    if row["expires_at"] <= now:
        close_window(conn, actor_id, nonce, "expired")
        return ToolError(code=ErrorCode.CONFIRMATION_EXPIRED, message="Read-back timed out")
    if row["armed_at"] is None:
        expires = now + timedelta(seconds=30)
        conn.execute(
            update(confirmations)
            .where(confirmations.c.nonce == nonce)
            .values(armed_at=now, expires_at=expires)
        )
        emit(
            conn,
            draft,
            {"state": "armed", "nonce": nonce, "expires_at": expires.isoformat()},
            correlation_id=f"{row['session_id']}:{turn}",
        )
    return {"ok": True}


def close_window(conn, actor_id, nonce, reason):
    row = (
        conn.execute(
            select(confirmations)
            .where(confirmations.c.nonce == nonce, confirmations.c.actor_id == actor_id)
            .with_for_update()
        )
        .mappings()
        .first()
    )
    if row is None:
        return not_assigned()
    if not row["closed"] and row["accepted_at"] is None:
        conn.execute(
            update(confirmations).where(confirmations.c.id == row["id"]).values(closed=True)
        )
        draft = store.load_draft(conn, str(row["draft_id"]))
        emit(conn, draft, {"state": "closed", "nonce": nonce, "reason": reason})
    return {"ok": True}


def close_open_windows(conn, actor_id, work_order_id, reason="session_replaced") -> int:
    """Close every unanswered read-back window of this work order's current draft."""
    draft = store.current_draft(conn, work_order_id)
    if draft is None:
        return 0
    c = confirmations.c
    nonces = (
        conn.execute(
            select(c.nonce).where(
                c.draft_id == draft.id, c.closed.is_(False), c.accepted_at.is_(None)
            )
        )
        .scalars()
        .all()
    )
    for nonce in nonces:
        close_window(conn, actor_id, nonce, reason)
    return len(nonces)


def _procured_sources(
    conn, body, language: str | None, to_order: bool = False
) -> dict[str, str]:
    """How each procurement line is said in a read-back: "ordered, about 2 to 3 days"."""
    kinds = dict(conn.execute(select(warehouses.c.id, warehouses.c.kind)).all())
    lead = {r.id: procurement.lead_range(r.lead_time_days_min, r.lead_time_days_max)
            for r in conn.execute(
                select(parts.c.id, parts.c.lead_time_days_min, parts.c.lead_time_days_max))}
    phrase = procurement.to_order_phrase if to_order else procurement.source_phrase
    return {
        f"{ln.part_id}@{ln.warehouse_id}": phrase(*lead[ln.part_id], language)
        for ln in body.lines if kinds.get(ln.warehouse_id or "") == WarehouseKind.PROCUREMENT.value
    }
