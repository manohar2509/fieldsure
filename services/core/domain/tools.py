"""M1 tool logic: get_job_context, resolve_part, apply_draft_patch.

Plain functions over a SQLAlchemy connection. The caller owns the transaction: commit after a
successful call, roll back on a returned error. The model never writes to the database; the
voice layer calls these with context it injects itself. No ADK or Google imports here.
"""
from __future__ import annotations

from sqlalchemy import Connection, text

from services.core.domain import bus, store
from services.core.domain.contracts import (
    ApplyDraftPatch,
    DraftBody,
    DraftLine,
    ErrorCode,
    ResolvePart,
    ToolContext,
    ToolError,
    canonical_hash,
)
from services.core.domain.events import Event
from services.core.domain.fences import Fences, check_fences
from services.core.domain.gate import allowed_tools, check_gate
from services.core.domain.phase import Phase
from services.core.domain.results import (
    CoverageLine,
    JobContext,
    PartInfo,
    PatchResult,
    ResolveResult,
    StockLine,
)


def _not_assigned() -> ToolError:
    return ToolError(code=ErrorCode.NOT_ASSIGNED, message="This work order is not assigned to you")


def _may_use(user: store.User | None, wo: store.WorkOrder | None) -> bool:
    """R01. A technician must be assigned to the job. Managers and ops may read any job."""
    if user is None or wo is None:
        return False
    return user.role in ("manager", "ops") or wo.assigned_to == user.id


# ---- get_job_context --------------------------------------------------------

def get_job_context(
    conn: Connection, actor_id: str, work_order_id: str
) -> JobContext | ToolError:
    user, wo = store.get_user(conn, actor_id), store.get_work_order(conn, work_order_id)
    if not _may_use(user, wo):
        return _not_assigned()
    assert wo is not None
    client = conn.execute(
        text("SELECT name, preapproval_cap_paise FROM clients WHERE id = :c"), {"c": wo.client_id}
    ).one()
    contract_id = conn.execute(
        text("SELECT contract_id FROM equipment WHERE serial_no = :s"), {"s": wo.serial_no}
    ).scalar_one()
    coverage = [
        CoverageLine(part_id=r.part_id, covered=r.covered)
        for r in conn.execute(
            text("SELECT part_id, covered FROM contract_coverage WHERE contract_id = :c"
                 " ORDER BY part_id"), {"c": contract_id})
    ] if contract_id else []
    stock = [
        StockLine(warehouse_id=r.warehouse_id, warehouse_kind=r.kind, part_id=r.part_id,
                  available=r.on_hand - r.reserved)
        for r in conn.execute(
            text("SELECT i.warehouse_id, w.kind, i.part_id, i.on_hand, i.reserved"
                 " FROM inventory i JOIN warehouses w ON w.id = i.warehouse_id"
                 " ORDER BY i.warehouse_id, i.part_id"))
    ]
    draft = store.current_draft(conn, wo.id)
    phase = store.phase_of(conn, draft)
    return JobContext(
        work_order_id=wo.id, status=wo.status, client_id=wo.client_id, client_name=client.name,
        serial_no=wo.serial_no, contract_id=contract_id, coverage=coverage,
        tech_cap_paise=wo.tech_cap_paise, client_preapproval_cap_paise=client.preapproval_cap_paise,
        stock=stock, draft_id=draft.id if draft else None,
        draft_version=draft.state.version if draft else None,
        phase=phase.value, allowed_tools=allowed_tools(phase),
    )


# ---- resolve_part -----------------------------------------------------------

def normalise(spoken: str) -> str:
    """Lower case, punctuation to spaces, single spaces. Works for any script."""
    kept = "".join(ch if ch.isalnum() else " " for ch in spoken.casefold())
    return " ".join(kept.split())


def _part_info(row) -> PartInfo:
    return PartInfo(part_id=row.id, name=row.name, unit=row.unit,
                    min_qty=row.min_qty, max_qty=row.max_qty)


def resolve_part(
    conn: Connection, call: ResolvePart, serial_no: str | None = None
) -> ResolveResult:
    """Exact alias, part id or part name resolves. Anything looser is a question, never a guess.

    With `serial_no` (injected from the job, never from the model) only parts fitted to that
    equipment count. One spoken name may match several parts; then the technician is asked.
    """
    spoken = normalise(call.spoken_name)
    if not spoken:
        return ResolveResult(status="unknown", message="No part name was given")
    parts = {p.id: p for p in conn.execute(
        text("SELECT id, name, unit, min_qty, max_qty FROM parts"))}
    aliases = conn.execute(text("SELECT alias, part_id FROM part_aliases")).all()
    fitted = None if serial_no is None else {r[0] for r in conn.execute(
        text("SELECT part_id FROM equipment_parts WHERE serial_no = :s"), {"s": serial_no})}

    def pick(ids: set[str]) -> list[PartInfo]:
        return [_part_info(parts[i]) for i in sorted(ids) if fitted is None or i in fitted]

    exact: dict[str, set[str]] = {}
    for a in aliases:
        exact.setdefault(normalise(a.alias), set()).add(a.part_id)
    for p in parts.values():
        exact.setdefault(normalise(p.id), set()).add(p.id)
        exact.setdefault(normalise(p.name), set()).add(p.id)
    if spoken in exact:
        found = pick(exact[spoken])
        if len(found) == 1:
            return ResolveResult(status="resolved", candidates=found)
        if found:
            return ResolveResult(status="ambiguous", candidates=found,
                                 message="More than one part has that name. Ask which one")
        return ResolveResult(status="unknown",
                             message="That part is not fitted to this equipment")

    words = set(spoken.split())
    close: set[str] = {a.part_id for a in aliases if words <= set(normalise(a.alias).split())}
    close |= {p.id for p in parts.values() if words <= set(normalise(p.name).split())}
    found = pick(close)
    if found:
        return ResolveResult(status="ambiguous", candidates=found,
                             message="Ask the technician which part they mean")
    return ResolveResult(status="unknown", message="No matching part. Ask them to say it again")


# ---- apply_draft_patch ------------------------------------------------------

def _correlation(ctx: ToolContext) -> str:
    return f"{ctx.session_id}:{ctx.turn_id}"


def _apply(conn: Connection, lines: list[DraftLine], patch: ApplyDraftPatch, serial_no: str):
    """Apply the patch to a copy of the lines. Returns (lines, None) or (None, rejection)."""
    out = [ln.model_copy() for ln in lines]
    by_part = {ln.part_id: ln for ln in out}
    limits = {r.id: (r.min_qty, r.max_qty) for r in conn.execute(
        text("SELECT id, min_qty, max_qty FROM parts"))}
    warehouses = {r[0] for r in conn.execute(text("SELECT id FROM warehouses"))}
    fitted = {r[0] for r in conn.execute(
        text("SELECT part_id FROM equipment_parts WHERE serial_no = :s"), {"s": serial_no})}

    def bad_qty(part_id: str, qty: int) -> ToolError | None:
        lo, hi = limits[part_id]
        if not lo <= qty <= hi:
            return ToolError(code=ErrorCode.QTY_OUT_OF_RANGE,
                             message=f"{part_id} quantity must be between {lo} and {hi}")
        return None

    def reject(code: ErrorCode, message: str) -> tuple[None, ToolError]:
        return None, ToolError(code=code, message=message)

    for part_id in patch.remove_part_ids:
        if part_id not in by_part:
            return reject(ErrorCode.UNKNOWN_LINE, f"{part_id} is not on the draft")
        out = [ln for ln in out if ln.part_id != part_id]
        by_part.pop(part_id)
    for part_id, qty in patch.set_qty.items():
        if part_id not in by_part:
            return reject(ErrorCode.UNKNOWN_LINE, f"{part_id} is not on the draft")
        if (err := bad_qty(part_id, qty)) is not None:
            return None, err
        by_part[part_id].qty = qty
    for line in patch.add:
        if line.part_id not in limits:
            return reject(ErrorCode.UNKNOWN_PART, f"Unknown part {line.part_id}")
        if line.part_id not in fitted:
            return reject(ErrorCode.UNKNOWN_PART, f"{line.part_id} is not fitted to this equipment")
        if line.part_id in by_part:
            return reject(ErrorCode.DUPLICATE_LINE, f"{line.part_id} is already on the draft")
        if (err := bad_qty(line.part_id, line.qty)) is not None:
            return None, err
        if line.warehouse_id is not None and line.warehouse_id not in warehouses:
            return reject(ErrorCode.UNKNOWN_WAREHOUSE, f"Unknown source {line.warehouse_id}")
        new = line.model_copy()
        out.append(new)
        by_part[new.part_id] = new
    return out, None


def price_lines(
    conn: Connection, serial_no: str, lines: list[DraftLine]
) -> tuple[list[DraftLine], str | None]:
    """Set coverage, billable, rate and amount on every line from the database.

    Whatever the model sent for those fields is overwritten, so the model never decides money
    (non-negotiable 1). A part the contract does not list has coverage "unknown": it is charged
    until a rule escalates it, never assumed covered. An expired contract covers nothing.
    Returns the priced lines and the contract id that priced them.
    """
    contract_id = conn.execute(
        text("SELECT e.contract_id FROM equipment e JOIN contracts c ON c.id = e.contract_id"
             " WHERE e.serial_no = :s AND c.valid_from <= current_date"
             " AND current_date <= c.valid_to"), {"s": serial_no}).scalar()
    covered = {} if contract_id is None else dict(conn.execute(
        text("SELECT part_id, covered FROM contract_coverage WHERE contract_id = :c"),
        {"c": contract_id}).all())
    rates = dict(conn.execute(text("SELECT id, unit_price_paise FROM parts")).all())
    priced = []
    for ln in lines:
        if ln.part_id not in covered:
            coverage = "unknown"
        else:
            coverage = "covered" if covered[ln.part_id] else "excluded"
        billable = coverage != "covered"
        priced.append(ln.model_copy(update={
            "coverage": coverage,
            "billable": billable,
            "rate_paise": rates[ln.part_id],
            "amount_paise": ln.qty * rates[ln.part_id] if billable else 0,
        }))
    return priced, contract_id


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
    if not _may_use(user, wo) or (user and user.role != "technician"):
        return _not_assigned()
    assert wo is not None

    draft = (store.load_draft(conn, ctx.draft_id, lock=True) if ctx.draft_id
             else store.current_draft(conn, wo.id, lock=True))
    if draft is not None and draft.work_order_id != wo.id:
        return ToolError(code=ErrorCode.ILLEGAL_STATE, message="That draft is for another job")
    phase = store.phase_of(conn, draft)
    version = draft.state.version if draft else None

    if (rejected := check_gate("apply_draft_patch", phase, version)) is not None:
        return rejected
    if draft is None:
        if ctx.expected_version not in (None, 0):
            return ToolError(code=ErrorCode.STALE_VERSION, message="There is no draft yet")
    else:
        if ctx.draft_id is None:
            return ToolError(code=ErrorCode.STALE_VERSION, current_version=version,
                             message=f"A draft already exists (draft_id {draft.id}). Read it first")
        if ctx.expected_version != version:
            return ToolError(code=ErrorCode.STALE_VERSION, current_version=version,
                             message="The draft changed. Read it again before patching")
        if draft.kind != "authorise":
            return ToolError(code=ErrorCode.ILLEGAL_STATE, phase=phase.value,
                             message="Only a repair authorisation draft can be patched here")

    old_lines = draft.body.lines if draft else []
    new_lines, problem = _apply(conn, old_lines, patch, wo.serial_no)
    if problem is not None:
        return problem
    assert new_lines is not None
    new_lines, contract_id = price_lines(conn, wo.serial_no, new_lines)
    notes = patch.notes if patch.notes is not None else (draft.body.notes if draft else "")
    body = DraftBody(work_order_id=wo.id, kind="authorise", lines=new_lines,
                     contract_id=contract_id, notes=notes)
    new_hash = canonical_hash(body)
    corr = _correlation(ctx)

    if draft is not None and new_hash == draft.state.canonical_hash:
        # Nothing material changed: no new version, approvals and windows stay valid.
        if body.notes != draft.body.notes:
            conn.execute(text("UPDATE drafts SET body = CAST(:b AS jsonb) WHERE id = CAST(:d AS uuid)"),
                         {"b": body.model_dump_json(), "d": draft.id})
        return PatchResult(draft_id=draft.id, version=draft.state.version, canonical_hash=new_hash,
                           lines=new_lines, changed=False, phase=phase.value,
                           allowed_tools=allowed_tools(phase))

    new_version = (draft.state.version + 1) if draft else 1
    if draft is None:
        draft_id = str(conn.execute(
            text("INSERT INTO drafts (work_order_id, kind, version, status, canonical_hash, body)"
                 " VALUES (:w, 'authorise', 1, 'open', :h, CAST(:b AS jsonb)) RETURNING id"),
            {"w": wo.id, "h": new_hash, "b": body.model_dump_json()}).scalar_one())
    else:
        draft_id = draft.id
        conn.execute(
            text("UPDATE drafts SET version = :v, status = 'open', canonical_hash = :h,"
                 " body = CAST(:b AS jsonb) WHERE id = CAST(:d AS uuid)"),
            {"v": new_version, "h": new_hash, "b": body.model_dump_json(), "d": draft_id})
    conn.execute(
        text("INSERT INTO draft_versions (draft_id, version, canonical_hash, body)"
             " VALUES (CAST(:d AS uuid), :v, :h, CAST(:b AS jsonb))"),
        {"d": draft_id, "v": new_version, "h": new_hash, "b": body.model_dump_json()})

    superseded = conn.execute(
        text("UPDATE approvals SET superseded = true WHERE draft_id = CAST(:d AS uuid)"
             " AND NOT superseded RETURNING id"), {"d": draft_id}).all()
    closed = conn.execute(
        text("UPDATE confirmations SET closed = true WHERE draft_id = CAST(:d AS uuid)"
             " AND NOT closed AND accepted_at IS NULL RETURNING id"), {"d": draft_id}).all()

    bus.audit(conn, corr, actor_id, "draft.patched",
              {"draft_id": draft_id, "version": new_version, "hash": new_hash,
               "superseded_approvals": len(superseded), "closed_windows": len(closed)})
    bus.publish(conn, Event.DRAFT_PATCHED, work_order_id=wo.id, correlation_id=corr,
                draft_id=draft_id, version=new_version, hash=new_hash)
    if superseded:
        bus.publish(conn, Event.APPROVAL_SUPERSEDED, work_order_id=wo.id, correlation_id=corr,
                    draft_id=draft_id, version=new_version, count=len(superseded))
    if closed:
        bus.publish(conn, Event.CONFIRMATION_WINDOW, work_order_id=wo.id, correlation_id=corr,
                    draft_id=draft_id, version=new_version, state="closed")

    return PatchResult(draft_id=draft_id, version=new_version, canonical_hash=new_hash,
                       lines=new_lines, changed=True, superseded_approvals=len(superseded),
                       phase=Phase.DRAFTING.value, allowed_tools=allowed_tools(Phase.DRAFTING))
