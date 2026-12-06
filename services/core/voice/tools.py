"""The tools the model can call, and the callback that guards every call.

Three tools exist so far: get_job_context, resolve_part and apply_draft_patch. M2 adds the rest.
There is no commit tool. The model supplies only domain arguments plus `expected_version`.
Everything else comes from server state in `SessionRuntime`: who the technician is, which work
order, which session and which turn generation. The model never sends money fields, and it
cannot: the server prices every line (change request 5).

Every reply, success or error, carries `allowed_tools`, so the model does not have to remember
the process.

Calls into the database run in a worker thread, so a slow query never stalls the audio loop.
"""
from __future__ import annotations

import asyncio
import functools
import logging
from collections import deque
from collections.abc import Awaitable, Callable
from contextlib import AbstractContextManager
from contextvars import ContextVar
from dataclasses import dataclass, field
from fractions import Fraction
from typing import Any, Literal

from google.adk.tools import FunctionTool
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import Connection

from services.core.db.repo import auth, erp_deliveries, store
from services.core.domain.contracts import (
    ApplyDraftPatch,
    ChooseOption,
    ConfirmPickup,
    DraftLine,
    ErrorCode,
    GetOperationStatus,
    PrepareConfirmation,
    ProposeCancellation,
    ProposeCompletion,
    ProposeCreditNote,
    RequestApproval,
    ResolvePart,
    ToolContext,
    ToolError,
    ValidateDraft,
)
from services.core.domain.office_hold import refused_line
from services.core.domain.pickup_note import collect_line
from services.core.domain.state.fences import Fences, check_fences
from services.core.domain.state.gate import allowed_tools, check_gate
from services.core.domain.state.phase import Phase
from services.core.domain.vocab import DraftKind
from services.core.platform.stock import StockRefresher, StockRefreshError
from services.core.understanding.magnitude import Ask, check_magnitude
from services.core.understanding.numbers import Clarify, Quantity, parse_quantity
from services.core.voice import spoken_notes
from services.core.voice.guardrails import READ_TOOLS, rejected_input, untrusted_data
from services.core.voice.model_reply import compact, lean_schema
from services.core.workflows import procurement as procurement_wf
from services.core.workflows import tools, views
from services.core.workflows.completion import pending_pickup_names

_call_scope: ContextVar[tuple[str, int, str] | None] = ContextVar("voice_call_scope", default=None)
PLAYBACK_SETUP_TIMEOUT_S = 10


def _spoken_quantity_conflict(rt: SessionRuntime, conn: Connection,
                              quantities: dict[str, int]) -> str | None:
    """Compare a quantity the model passes with what the technician just said.

    Captured speech must contain a clear weight for gas. A yes to its type cannot supply one.
    Otherwise stop a clear mismatch when exactly one patched part uses the spoken unit. Counts
    without a number and calls without captured speech still rely on read-back confirmation.
    Returns the text for CLARIFY.
    """
    utterance = (_call_scope.get() or ("", 0, rt.last_utterance))[2]
    if not quantities or not utterance.strip():
        return None
    parsed = parse_quantity(utterance)
    parts = store.load_parts(conn)
    weighed = [pid for pid in quantities if pid in parts and parts[pid].unit == "g"]
    if weighed and (not isinstance(parsed, Quantity) or parsed.unit != "g"):
        return ("No clear weight was spoken for " + ", ".join(weighed)
                + ". Ask how many kilos or grams. A yes to the gas type is not a quantity.")
    if not isinstance(parsed, Quantity):
        return None
    same_unit = {pid: qty for pid, qty in quantities.items()
                 if pid in parts and parts[pid].unit == parsed.unit}
    if len(same_unit) != 1:
        return None
    part_id, requested = next(iter(same_unit.items()))
    if requested == parsed.qty:
        return None
    return (f"Spoken quantity ({parsed.qty} {parsed.unit}) disagrees with {requested} for "
            f"{part_id}. Ask the technician for one part and one quantity.")


def _magnitude_conflict(conn: Connection, quantities: dict[str, int]) -> str | None:
    """Ask once when a quantity is implausible for its part: 1 g of gas, or out of range with a
    likely twin in range (25 kg for 2.5 kg). The model never picks the alternative itself.
    Quantities that are merely legal and ordinary pass, and range errors without a twin are
    left to rule R03. Returns the text for CLARIFY."""
    parts = store.load_parts(conn)
    for part_id, qty in quantities.items():
        part = parts.get(part_id)
        if part is None or qty <= 0 or part.unit not in ("g", "pc"):
            continue
        verdict = check_magnitude(
            Quantity(qty=qty, unit=part.unit, number=Fraction(qty)), part.min_qty, part.max_qty)
        in_range = part.min_qty <= qty <= part.max_qty
        if isinstance(verdict, Ask) and (verdict.alternatives or in_range):
            options = " or ".join(str(a) for a in verdict.alternatives)
            return (f"{part_id}: {qty} {part.unit} looks wrong ({verdict.reason})."
                    + (f" Did the technician mean {options}?" if options else "")
                    + " Ask once, then use their answer.")
    return None


@dataclass
class SessionRuntime:
    """Server-held facts about one voice session. The model never sees or sets these."""

    actor_id: str
    work_order_id: str
    serial_no: str
    session_id: str
    begin: Callable[[], AbstractContextManager[Connection]]  # engine.begin in production
    make_fences: Callable[[Connection], Fences]  # PgFences in production, InMemoryFences in tests
    playback_barrier: Callable[[], asyncio.Future[None]] | None = None
    playback_setup_failed: Callable[[], Awaitable[None]] | None = None
    prepare_lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    tap_only_next: bool = False
    turn: int = 0  # the fence's turn generation as this process last saw it
    response_turn: int = 0  # the generation the model's current response started under
    response_open: bool = False
    last_utterance: str = ""
    opening_wait: bool = False  # reset for every Live opening; never model-controlled
    opening_approval: tuple[str, int] | None = None
    opening_capture: bool = False
    opening_events: list[tuple[str, str | None, int | None, str | None]] = field(
        default_factory=list)
    shown_allowed: list[str] | None = None  # allowed_tools as last shown to the model
    shown_session: str = ""  # the Live session that list was shown in
    # Told before every tool call runs and after it answers (tool name, arguments, reply).
    # Display and audit only: they cannot change a reply, and a failure is logged and ignored.
    on_call: Callable[[str, dict[str, Any]], Awaitable[None]] | None = None
    on_tool: Callable[[str, dict[str, Any], dict[str, Any]], Awaitable[None]] | None = None
    stock_refresher: StockRefresher | None = None
    conversation_id: str | None = None  # persistent identity, never a safety fence
    transport_ready: bool = False
    profile_language: str = "en"
    pending_calls: set[asyncio.Task] = field(default_factory=set)
    require_capture: bool = False
    capture_seen: bool = False
    enforce_input_guard: bool = False
    permitted_tools: frozenset[str] | None = None
    input_blocked: bool = False
    server_inputs: deque[str] = field(default_factory=lambda: deque(maxlen=8))

    def opening_event(self, kind: str, draft_id: str | None, version: int | None,
                      decision: str | None = None) -> None:
        if kind not in ("draft.patched", "approval.superseded", "approval.decided"):
            return
        if self.opening_capture:
            self.opening_events.append((kind, draft_id, version, decision))
            return
        if self.opening_approval is None:
            return
        if kind in ("draft.patched", "approval.superseded"):
            if draft_id == self.opening_approval[0]:
                self.opening_approval = None
        elif decision == "approved" and (draft_id, version) == self.opening_approval:
            self.opening_wait = False
            self.opening_approval = None

    async def begin_call(self, name: str, args: dict[str, Any]) -> None:
        if self.on_call is not None:
            try:
                await self.on_call(name, args)
            except Exception:
                logging.getLogger(__name__).exception("tool observer failed")

    async def observe(self, name: str, args: dict[str, Any], reply: Any) -> None:
        if self.on_tool is None or not isinstance(reply, dict):
            return
        try:
            await self.on_tool(name, args, reply)
        except Exception:
            logging.getLogger(__name__).exception("tool observer failed")

    def user_spoke(self, turn: int) -> None:
        """The fence moved. The model's next output starts a new response."""
        if turn != self.turn:
            self.last_utterance = ""
            self.input_blocked = False
            if self.enforce_input_guard:
                self.permitted_tools = READ_TOOLS
        self.turn = turn
        self.response_open = False

    def accept_input(self, text: str) -> bool:
        """A final transcript permits progression, but does not authenticate the speaker."""
        self.last_utterance = text
        self.input_blocked = rejected_input(text)
        self.permitted_tools = READ_TOOLS if self.input_blocked else None
        return not self.input_blocked

    def model_event(self) -> None:
        """Called for every model output, before any tool call it carries runs. The first one
        after the technician spoke fixes the turn this response belongs to. If the technician
        speaks again meanwhile, the fence moves on and this response's calls come back stale."""
        if not self.response_open:
            self.response_turn = self.turn
            self.response_open = True


class LineIn(BaseModel):
    """A line to add."""

    model_config = ConfigDict(extra="forbid")
    part_id: str = Field(description="from resolve_part or rate_cards")
    qty: int = Field(
        description="whole quantity needed: grams for gas, pieces for parts, "
                    "hours or visits for labour"
    )
    warehouse_id: str | None = Field(
        default=None,
        description="only if the technician named one place; else leave empty, the server "
                    "splits the quantity over van, depot and order")
    line_kind: Literal["part", "labour"] = Field(
        default="part",
        description="part for spare parts or refrigerant, labour for service/labour lines")


class SourceChoice(BaseModel):
    model_config = ConfigDict(extra="forbid")
    part_id: str
    warehouse_id: str


def _json(result: BaseModel, phase: Phase, draft_kind: str | None = None) -> dict[str, Any]:
    """A tool reply for the model, always with the phase and the legal next tools."""
    out = result.model_dump(mode="json")
    if not out.get("allowed_tools"):
        out["allowed_tools"] = allowed_tools(phase, draft_kind)
    if out.get("phase") is None:
        out["phase"] = phase.value
    return out


def _phase_and_version(
    rt: SessionRuntime, conn: Connection
) -> tuple[Phase, int | None, str | None, str | None]:
    draft = store.current_draft(conn, rt.work_order_id)
    phase = store.phase_of(conn, draft)
    return (
        phase,
        (draft.state.version if draft else None),
        (draft.id if draft else None),
        (draft.kind if draft else None),
    )


def stock_error_reply(rt: SessionRuntime, message: str) -> dict[str, Any]:
    with rt.begin() as conn:
        phase, _, _, draft_kind = _phase_and_version(rt, conn)
        return _json(
            ToolError(code=ErrorCode.STOCK_UNAVAILABLE, message=message), phase, draft_kind)


def draft_for_model(conn: Connection, actor_id: str, draft_id: str | None) -> dict[str, Any] | None:
    """What the model may know about the current draft: kind, phase, version and the lines in
    plain words (no money). `JobContext` carries only the id and version, so the model reads
    the content from here. None means there is no draft (the only case where "empty" is true)."""
    if not draft_id:
        return None
    view = views.draft_view(conn, actor_id, draft_id)
    if isinstance(view, ToolError):
        return None
    result = {
        "draft_id": view.draft_id, "kind": view.kind, "status": view.status,
        "phase": view.phase, "version": view.version, "notes": view.notes,
        "lines": [{"part_id": ln.part_id, "name": ln.name, "qty": ln.qty, "unit": ln.unit,
                   "warehouse_id": ln.warehouse_id} for ln in view.lines],
    }
    current_decision = next((a for a in reversed(view.approvals)
                             if not a.superseded and a.version == view.version
                             and a.canonical_hash == view.canonical_hash), None)
    if current_decision is not None:
        result["approval_decision"] = current_decision.decision
        if current_decision.note:
            result["manager_note"] = untrusted_data("manager_note", current_decision.note)
    blocks = [f.model_dump(mode="json") for f in view.findings if f.severity == "block"]
    if blocks:
        result["findings"] = blocks
        account = auth.get_user_account(conn, actor_id)
        note = spoken_notes.say_aloud(blocks, {}, account["language"] if account else None)
        if note:
            result["say_aloud"] = note
    return result


def add_office_hold(conn: Connection, work_order_id: str, language: str | None,
                    reply: dict[str, Any]) -> None:
    """When the ERP refused the reservation, give the model the true sentence to say."""
    if reply.get("ok") is not False and (
            erp_deliveries.refused_authorisation(conn, work_order_id) is not None):
        reply["office_hold"] = refused_line(language)
        reply["office_hold_rule"] = (
            "Say office_hold word for word. Never say the office has the part or that it is "
            "synced. Do not complete the job; the technician may cancel the part.")


def add_pickup_note(conn: Connection, work_order_id: str, language: str | None,
                    reply: dict[str, Any]) -> None:
    """Depot parts not collected yet: give the model the true sentence and the one tool to use."""
    if reply.get("ok") is False:
        return
    names = pending_pickup_names(conn, work_order_id)
    if names:
        reply["pickup_note"] = collect_line(names, language)
        reply["pickup_note_rule"] = (
            "Say pickup_note when parts or the job come up. When the technician says they "
            "collected the part, call confirm_pickup with work_order_version. Not before.")


def add_waiting_note(conn: Connection, work_order_id: str, language: str | None,
                     reply: dict[str, Any]) -> None:
    """A part for the job has not arrived: give the model the true sentence, and no completion."""
    if reply.get("ok") is False:
        return
    note = procurement_wf.waiting_note(conn, work_order_id, language)
    if note:
        reply["waiting_note"] = note
        reply["waiting_note_rule"] = (
            "Say waiting_note word for word when the part or the job comes up. Never promise a "
            "date. Do not propose completion until the office has received the part. The "
            "technician cannot confirm receipt.")


def scope_job_context(conn: Connection, serial_no: str, reply: dict[str, Any]) -> None:
    """Give Live one authoritative fitted catalogue; contract coverage and stock are not fitment."""
    fitted = store.fitted_parts(conn, serial_no)
    parts = store.load_parts(conn)
    reply["fitted_parts"] = [
        {"part_id": pid, "name": parts[pid].name, "unit": parts[pid].unit}
        for pid in sorted(fitted) if pid in parts]
    for key in ("stock", "coverage"):
        if key in reply:
            reply[key] = [row for row in reply[key] if row["part_id"] in fitted]


def make_before_tool_callback(rt: SessionRuntime) -> Callable[..., Any]:
    """The gate. Runs before every tool call and returns a reply instead of running the tool when
    the call is not legal now. It never edits a call to make it pass (non-negotiable 4)."""

    bound_session = rt.session_id

    async def before_tool_callback(
        tool: Any, args: dict[str, Any], tool_context: Any
    ) -> dict | None:
        identity = (bound_session, rt.response_turn, rt.last_utterance)
        opening_wait = rt.opening_wait
        permitted = rt.permitted_tools
        # Context belongs to this call, not to the mutable runtime of a later turn.
        if tool_context is not None:
            tool_context._fieldsure_scope = identity

        def check() -> dict[str, Any] | None:
            with rt.begin() as conn:
                phase, version, _, draft_kind = _phase_and_version(rt, conn)
                gate_kind = (
                    DraftKind.CANCEL.value
                    if tool.name == "resolve_part" and phase == Phase.COMMITTED
                    else draft_kind
                )
                refused: ToolError | None = check_gate(tool.name, phase, version, gate_kind)
                if refused is None:
                    ctx = ToolContext(session_id=identity[0], turn_id=identity[1])
                    refused = check_fences(rt.make_fences(conn), rt.actor_id, ctx)
                if refused is None and permitted is not None and tool.name not in permitted:
                    refused = ToolError(
                        code=ErrorCode.CLARIFY,
                        message=("This interaction does not permit that action. "
                                 "Ask for fresh job instructions."))
                if (refused is None and opening_wait and tool.name not in (
                        "get_job_context", "get_operation_status", "resolve_part")):
                    refused = ToolError(
                        code=ErrorCode.ILLEGAL_STATE,
                        message=("Resume status only. Wait for fresh speech "
                                 "before progressing the job."))
                if refused is None:
                    return None
                if refused.code in (ErrorCode.STALE_SESSION, ErrorCode.STALE_TURN):
                    refused = refused.model_copy(update={
                        "allowed_tools": allowed_tools(phase, draft_kind), "phase": phase.value,
                        "current_version": version})
                return _json(refused, phase, draft_kind)

        reply = await asyncio.to_thread(check)
        if reply is not None:
            await rt.begin_call(tool.name, args)
            await rt.observe(tool.name, args, reply)
        return reply

    return before_tool_callback


class LeanFunctionTool(FunctionTool):
    """A function tool whose schema leaves out titles and null defaults (billed on every turn)."""

    def _get_declaration(self) -> Any:
        decl = super()._get_declaration()
        if decl is not None and decl.parameters_json_schema is not None:
            decl.parameters_json_schema = lean_schema(decl.parameters_json_schema)
        return decl

    async def run_async(self, *, args: dict[str, Any], tool_context: Any) -> Any:
        token = _call_scope.set(getattr(tool_context, "_fieldsure_scope", None))
        try:
            return await super().run_async(args=args, tool_context=tool_context)
        finally:
            _call_scope.reset(token)


def lean_tools(rt: SessionRuntime) -> list[FunctionTool]:
    return [LeanFunctionTool(fn) for fn in make_tools(rt)]


def make_after_tool_callback(rt: SessionRuntime) -> Callable[..., Any]:
    """Gives the model the smaller copy of each reply (`model_reply.compact`). The full reply
    has already gone to the screen and the timeline, and the reducer still reads `phase`."""

    async def after_tool_callback(
        tool: Any, args: dict[str, Any], tool_context: Any, tool_response: Any
    ) -> dict | None:
        if not isinstance(tool_response, dict):
            return None
        if rt.shown_session != rt.session_id:
            rt.shown_session, rt.shown_allowed = rt.session_id, None
        shown = compact(tool_response, rt.shown_allowed)
        if tool_response.get("allowed_tools"):
            rt.shown_allowed = list(tool_response["allowed_tools"])
        return shown

    return after_tool_callback


def make_tools(rt: SessionRuntime) -> list[Callable[..., Any]]:
    """The tool functions for one session. ADK builds each schema from the signature and the
    docstring, so both stay short: the context is billed again on every turn."""

    bound_session = rt.session_id

    def ctx(draft_id: str | None, expected_version: int | None) -> ToolContext:
        session_id, turn, _ = _call_scope.get() or (
            bound_session, rt.response_turn, rt.last_utterance)
        return ToolContext(session_id=session_id, turn_id=turn,
                           draft_id=draft_id, expected_version=expected_version)

    async def get_job_context(expected_version: int | None = None) -> dict[str, Any]:
        """Read this job: fitted_parts (only compatible choices), coverage, stock and draft."""
        stock_from_mirror = None
        if rt.stock_refresher is not None:
            try:
                stock_from_mirror = await asyncio.to_thread(
                    rt.stock_refresher.refresh, rt.work_order_id)
            except StockRefreshError as exc:
                return await asyncio.to_thread(stock_error_reply, rt, str(exc))

        def run() -> dict[str, Any]:
            with rt.begin() as conn:
                result = tools.get_job_context(conn, rt.actor_id, rt.work_order_id)
                phase, _, draft_id, draft_kind = _phase_and_version(rt, conn)
                reply = _json(result, phase, draft_kind)
                if not isinstance(result, ToolError):
                    scope_job_context(conn, rt.serial_no, reply)
                    reply["draft"] = draft_for_model(conn, rt.actor_id, draft_id)
                    add_office_hold(conn, rt.work_order_id, rt.profile_language, reply)
                    add_pickup_note(conn, rt.work_order_id, rt.profile_language, reply)
                    add_waiting_note(conn, rt.work_order_id, rt.profile_language, reply)
                return reply

        reply = await asyncio.to_thread(run)
        if stock_from_mirror is not None and "code" not in reply:
            reply["stock_source"] = "fresh_mirror" if stock_from_mirror else "live_erp"
        return reply

    async def resolve_part(spoken_name: str, expected_version: int | None = None,
                           also: list[str] | None = None) -> dict[str, Any]:
        """Turn spoken part names (no quantities) into part ids. Other parts go in `also`."""
        def run() -> dict[str, Any]:
            with rt.begin() as conn:
                phase, _, draft_id, draft_kind = _phase_and_version(rt, conn)
                replies = []
                for name in [spoken_name, *(also or [])]:
                    call = ResolvePart(ctx=ctx(draft_id, expected_version), spoken_name=name)
                    result = tools.resolve_part(conn, call, serial_no=rt.serial_no)
                    reply = _json(result, phase, draft_kind)
                    if result.status != "resolved":
                        scope_job_context(conn, rt.serial_no, reply)
                    replies.append(reply)
                if not also:
                    return replies[0]
                for reply in replies:
                    reply.pop("allowed_tools", None)
                    reply.pop("phase", None)
                return {"ok": all(r.get("ok") for r in replies), "results": replies,
                        "phase": phase.value, "allowed_tools": allowed_tools(phase, draft_kind)}

        return await asyncio.to_thread(run)

    async def apply_draft_patch(
        expected_version: int,
        add: list[LineIn] | None = None,
        remove_part_ids: list[str] | None = None,
        set_qty: dict[str, int] | None = None,
        notes: str | None = None,
    ) -> dict[str, Any]:
        """Change the draft, then check it (findings, needs_manager, say_aloud). First: 0.
        Give the whole quantity; the server splits it. If the reply has source_note, say it
        exactly."""
        def run() -> dict[str, Any]:
            with rt.begin() as conn:
                phase, _, draft_id, draft_kind = _phase_and_version(rt, conn)
                spoken: dict[str, int] = {}
                for ln in add or []:  # a part named with two sources is one spoken quantity
                    spoken[ln.part_id] = spoken.get(ln.part_id, 0) + ln.qty
                spoken |= set_qty or {}
                refused = (_spoken_quantity_conflict(rt, conn, spoken)
                           or _magnitude_conflict(conn, spoken))
                if refused is not None:
                    return _json(
                        ToolError(code=ErrorCode.CLARIFY, message=refused, phase=phase.value,
                                  allowed_tools=allowed_tools(phase, draft_kind)),
                        phase, draft_kind)
                patch = ApplyDraftPatch(
                    ctx=ctx(draft_id, expected_version),
                    add=[
                        DraftLine(
                            part_id=ln.part_id,
                            qty=ln.qty,
                            warehouse_id=ln.warehouse_id,
                            line_kind=ln.line_kind,
                        )
                        for ln in add or []
                    ],
                    remove_part_ids=remove_part_ids or [],
                    set_qty=set_qty or {},
                    notes=notes,
                )
                result = tools.apply_draft_patch(
                    conn, rt.actor_id, rt.work_order_id, patch, rt.make_fences(conn))
                if isinstance(result, ToolError):
                    return _json(result, phase, draft_kind)
                reply = _json(result, Phase(result.phase), draft_kind)
            if reply.get("changed"):
                checked = validate_reply(reply["version"])
                for key in ("findings", "needs_manager", "say_aloud"):
                    if key in checked:  # blocking findings come with ok False: keep them
                        reply[key] = checked[key]
            return reply

        return await asyncio.to_thread(run)

    def execute(request_type: Any, method: str, expected_version: int | None,
                **kwargs: Any) -> dict[str, Any]:
        with rt.begin() as conn:
            phase, _, draft_id, draft_kind = _phase_and_version(rt, conn)
            request = request_type(ctx=ctx(draft_id, expected_version), **kwargs)
            result = getattr(tools, method)(
                conn, rt.actor_id, rt.work_order_id, request, rt.make_fences(conn))
            return _json(result, phase, draft_kind)

    def validate_reply(version: int) -> dict[str, Any]:
        reply = execute(ValidateDraft, "validate_draft", version)
        if reply.get("findings"):
            with rt.begin() as conn:
                account = auth.get_user_account(conn, rt.actor_id)
                names = {pid: part.name for pid, part in store.load_parts(conn).items()}
            note = spoken_notes.say_aloud(
                reply["findings"], names, account["language"] if account else None)
            if note:
                reply["say_aloud"] = note
        return reply

    async def validate_draft(expected_version: int) -> dict[str, Any]:
        """Check coverage, stock, repeat repairs and spending caps for this draft version.
        If the reply has say_aloud, speak it word for word."""
        stock_from_mirror = None
        if rt.stock_refresher is not None:
            try:
                stock_from_mirror = await asyncio.to_thread(
                    rt.stock_refresher.refresh, rt.work_order_id)
            except StockRefreshError as exc:
                return await asyncio.to_thread(stock_error_reply, rt, str(exc))
        reply = await asyncio.to_thread(validate_reply, expected_version)
        if stock_from_mirror is not None and "code" not in reply:
            reply["stock_source"] = "fresh_mirror" if stock_from_mirror else "live_erp"
        return reply

    async def choose_option(expected_version: int, part_id: str, warehouse_id: str,
                            also: list[SourceChoice] | None = None) -> dict[str, Any]:
        """Choose a stock source offered in the findings. Put other parts in `also`."""
        def run() -> dict[str, Any]:
            version = expected_version
            reply = execute(ChooseOption, "choose_option", version,
                            part_id=part_id, warehouse_id=warehouse_id)
            for extra in also or []:
                if not reply.get("ok"):
                    break  # the first refusal ends the batch; the reply says why
                version = reply["version"]
                reply = execute(ChooseOption, "choose_option", version,
                                part_id=extra.part_id, warehouse_id=extra.warehouse_id)
            return reply

        return await asyncio.to_thread(run)

    async def request_approval(expected_version: int) -> dict[str, Any]:
        """Ask a manager to review this draft version."""
        def run() -> dict[str, Any]:
            reply = execute(RequestApproval, "request_approval", expected_version)
            reply["approval_requested"] = (reply.get("ok") is True
                                           and reply.get("phase") == Phase.AWAITING_APPROVAL.value)
            if reply.get("code") in (
                ErrorCode.CLIENT_CAP_EXCEEDED.value, ErrorCode.INSUFFICIENT_STOCK.value,
            ):
                with rt.begin() as conn:
                    account = auth.get_user_account(conn, rt.actor_id)
                    _, _, draft_id, _ = _phase_and_version(rt, conn)
                    view = views.draft_view(conn, rt.actor_id, draft_id) if draft_id else None
                    findings = ([f.model_dump(mode="json") for f in view.findings]
                                if view is not None and not isinstance(view, ToolError) else [])
                note = spoken_notes.say_aloud(
                    findings, {}, account["language"] if account else None)
                if note:
                    reply["say_aloud"] = note
            return reply

        return await asyncio.to_thread(run)

    async def prepare_confirmation(expected_version: int) -> dict[str, Any]:
        """Get the server read-back. Speak readback_text exactly, then wait."""
        async with rt.prepare_lock:
            if rt.opening_wait:
                return ToolError(
                    code=ErrorCode.ILLEGAL_STATE,
                    message=("Resume status only. Wait for fresh technician speech "
                             "before read-back."),
                ).model_dump(mode="json")
            barrier = rt.playback_barrier() if rt.playback_barrier else None
            result = await asyncio.to_thread(execute, PrepareConfirmation, "prepare_confirmation",
                                             expected_version)
            if barrier is not None and result.get("ok"):
                try:
                    await asyncio.wait_for(barrier, PLAYBACK_SETUP_TIMEOUT_S)
                except TimeoutError:
                    if rt.playback_setup_failed is not None:
                        try:
                            await rt.playback_setup_failed()
                        except Exception:
                            logging.getLogger(__name__).exception(
                                "Could not report playback setup failure to the voice reducer")
                    return ToolError(
                        code=ErrorCode.CONFIRMATION_REQUIRED,
                        message="Playback setup failed. Review the read-back card.",
                        phase=result.get("phase"), allowed_tools=result.get("allowed_tools", [])
                    ).model_dump(mode="json")
            return result

    async def propose_cancellation(
        expected_version: int,
        original_operation_id: str,
        expected_work_order_version: int,
        part_ids: list[str],
        quantities: dict[str, int] | None = None,
        reason: Literal["CUSTOMER_DECLINED"] = "CUSTOMER_DECLINED",
    ) -> dict[str, Any]:
        """Cancel unused reserved parts after authorisation."""
        def run() -> dict[str, Any]:
            with rt.begin() as conn:
                phase, _, draft_id, draft_kind = _phase_and_version(rt, conn)
                utterance = (_call_scope.get() or ("", 0, rt.last_utterance))[2]
                if quantities and utterance.strip():
                    parsed = parse_quantity(utterance)
                    if isinstance(parsed, Clarify):
                        return _json(
                            ToolError(
                                code=ErrorCode.CLARIFY,
                                message=(
                                    f"Quantity is ambiguous ({parsed.reason}). "
                                    "Ask the technician to clarify."
                                ),
                                phase=phase.value,
                                allowed_tools=allowed_tools(phase, draft_kind),
                            ),
                            phase,
                            draft_kind,
                        )
                    if (
                        isinstance(parsed, Quantity)
                        and len(quantities) == 1
                        and next(iter(quantities.values())) != parsed.qty
                    ):
                        requested = next(iter(quantities.values()))
                        return _json(
                            ToolError(
                                code=ErrorCode.CLARIFY,
                                message=(
                                    f"Spoken quantity ({parsed.qty} {parsed.unit}) "
                                    f"disagrees with {requested}. Ask the technician to clarify."
                                ),
                                phase=phase.value,
                                allowed_tools=allowed_tools(phase, draft_kind),
                            ),
                            phase,
                            draft_kind,
                        )
                request = ProposeCancellation(
                    ctx=ctx(draft_id, expected_version),
                    original_operation_id=original_operation_id,
                    expected_work_order_version=expected_work_order_version,
                    part_ids=part_ids,
                    quantities=quantities,
                    reason=reason,
                )
                result = tools.propose_cancellation(
                    conn, rt.actor_id, rt.work_order_id, request, rt.make_fences(conn)
                )
                if isinstance(result, ToolError):
                    return _json(result, phase, draft_kind)
                return _json(result, Phase(result.phase), DraftKind.CANCEL.value)

        return await asyncio.to_thread(run)

    async def confirm_pickup(
        expected_work_order_version: int,
        expected_version: int | None = None,
    ) -> dict[str, Any]:
        """The technician says they collected the reserved depot parts from the depot.

        Pass expected_work_order_version from get_job_context. The server moves the parts to the
        van and needs no read-back or approval. Say only that the parts are in the van, naming
        them from the reply; if it refuses, say the reason.
        """
        def run() -> dict[str, Any]:
            with rt.begin() as conn:
                phase, _, draft_id, draft_kind = _phase_and_version(rt, conn)
                request = ConfirmPickup(
                    ctx=ctx(draft_id, expected_version),
                    expected_work_order_version=expected_work_order_version,
                )
                result = tools.confirm_pickup(
                    conn, rt.actor_id, rt.work_order_id, request, rt.make_fences(conn)
                )
                return _json(result, phase, draft_kind)

        return await asyncio.to_thread(run)

    async def get_operation_status(operation_id: str | None = None) -> dict[str, Any]:
        """Read approval, confirmation, receipt and ERP status."""
        def run() -> dict[str, Any]:
            from services.core.domain.operations import operation_id_for

            with rt.begin() as conn:
                phase, version, draft_id, draft_kind = _phase_and_version(rt, conn)
                request = GetOperationStatus(ctx=ctx(draft_id, version),
                                             operation_id=(operation_id or (
                                                 operation_id_for(draft_id) if draft_id else "")))
                result = tools.get_operation_status(
                    conn, rt.actor_id, rt.work_order_id, request, rt.make_fences(conn))
                reply = _json(result, phase, draft_kind)
                add_office_hold(conn, rt.work_order_id, rt.profile_language, reply)
                return reply
        return await asyncio.to_thread(run)

    async def propose_completion(
        expected_version: int,
        actual_lines: list[LineIn],
    ) -> dict[str, Any]:
        """Complete the job with the parts actually used."""
        def run() -> dict[str, Any]:
            with rt.begin() as conn:
                phase, _, draft_id, draft_kind = _phase_and_version(rt, conn)
                request = ProposeCompletion(
                    ctx=ctx(draft_id, expected_version),
                    actual_lines=[
                        DraftLine(
                            part_id=ln.part_id,
                            qty=ln.qty,
                            warehouse_id=ln.warehouse_id,
                            line_kind=ln.line_kind,
                        )
                        for ln in actual_lines
                    ],
                )
                result = tools.propose_completion(
                    conn, rt.actor_id, rt.work_order_id, request, rt.make_fences(conn)
                )
                if isinstance(result, ToolError):
                    return _json(result, phase, draft_kind)
                return _json(result, Phase(result.phase), DraftKind.COMPLETE.value)

        return await asyncio.to_thread(run)

    async def propose_credit_note(
        expected_version: int,
        reason: str,
        credit_rupees: int | None = None,
    ) -> dict[str, Any]:
        """Credit note after completion (needs manager approval)."""
        def run() -> dict[str, Any]:
            with rt.begin() as conn:
                phase, _, draft_id, draft_kind = _phase_and_version(rt, conn)
                request = ProposeCreditNote(
                    ctx=ctx(draft_id, expected_version),
                    reason=reason,
                    amount_paise=(credit_rupees * 100 if credit_rupees is not None else None),
                )
                result = tools.propose_credit_note(
                    conn, rt.actor_id, rt.work_order_id, request, rt.make_fences(conn)
                )
                if isinstance(result, ToolError):
                    return _json(result, phase, draft_kind)
                return _json(result, Phase(result.phase), DraftKind.CREDIT_NOTE.value)

        return await asyncio.to_thread(run)

    def observed(fn: Callable[..., Any]) -> Callable[..., Any]:
        @functools.wraps(fn)
        async def wrapper(*args: Any, **kwargs: Any) -> Any:
            token = _call_scope.set(_call_scope.get() or (
                bound_session, rt.response_turn, rt.last_utterance))

            async def execute_call() -> Any:
                if bound_session == rt.session_id:
                    await rt.begin_call(fn.__name__, kwargs)
                if rt.permitted_tools is not None and fn.__name__ not in rt.permitted_tools:
                    def refusal() -> dict[str, Any]:
                        scope = _call_scope.get() or (
                            bound_session, rt.response_turn, rt.last_utterance)
                        with rt.begin() as conn:
                            phase, _, _, kind = _phase_and_version(rt, conn)
                            stale = check_fences(rt.make_fences(conn), rt.actor_id,
                                                 ToolContext(session_id=scope[0], turn_id=scope[1]))
                            return _json(stale or ToolError(
                                code=ErrorCode.CLARIFY,
                                message=("This interaction permits reads only. "
                                         "Repeat the job request."),
                            ), phase, kind)
                    reply = await asyncio.to_thread(refusal)
                else:
                    reply = await fn(*args, **kwargs)
                if bound_session == rt.session_id:
                    await rt.observe(fn.__name__, kwargs, reply)
                return reply

            task = asyncio.create_task(execute_call())
            rt.pending_calls.add(task)
            def finished(done: asyncio.Task) -> None:
                rt.pending_calls.discard(done)
                if not done.cancelled():
                    done.exception()  # Observe exceptions even if the awaiting SDK was cancelled.
            task.add_done_callback(finished)
            try:
                return await asyncio.shield(task)
            finally:
                _call_scope.reset(token)
        return wrapper

    return [observed(fn) for fn in (
        get_job_context, resolve_part, apply_draft_patch, validate_draft, choose_option,
        request_approval, prepare_confirmation, propose_cancellation, propose_completion,
        propose_credit_note, get_operation_status, confirm_pickup)]
