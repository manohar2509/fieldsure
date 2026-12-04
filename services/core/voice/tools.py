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
from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass, field
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import Connection

from services.core.db.repo import store
from services.core.domain.contracts import (
    ApplyDraftPatch,
    ChooseOption,
    DraftLine,
    ErrorCode,
    GetOperationStatus,
    PrepareConfirmation,
    ProposeCancellation,
    RequestApproval,
    ResolvePart,
    ToolContext,
    ToolError,
    ValidateDraft,
)
from services.core.domain.state.fences import Fences, check_fences
from services.core.domain.state.gate import allowed_tools, check_gate
from services.core.domain.state.phase import Phase
from services.core.understanding.numbers import Clarify, parse_quantity, quantity_mentioned
from services.core.workflows import tools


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
    prepare_lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    tap_only_next: bool = False
    turn: int = 0  # the fence's turn generation as this process last saw it
    response_turn: int = 0  # the generation the model's current response started under
    response_open: bool = False
    require_quantity_evidence: bool = True
    completed_input: str | None = None
    input_turn: int | None = None
    ambiguous_input_turn: int | None = None

    def user_spoke(self, turn: int) -> None:
        """The fence moved. The model's next output starts a new response."""
        self.turn = turn
        self.response_open = False
        self.completed_input = None
        self.input_turn = None
        self.ambiguous_input_turn = None

    def capture_input(self, text: str, turn: int | None, ambiguous: bool = False) -> None:
        if ambiguous:
            self.ambiguous_input_turn = self.turn
            self.completed_input = None
            self.input_turn = None
        if (turn is not None and turn == self.turn
                and self.ambiguous_input_turn != self.turn):
            self.completed_input = text
            self.input_turn = turn

    def model_event(self) -> None:
        """Called for every model output, before any tool call it carries runs. The first one
        after the technician spoke fixes the turn this response belongs to. If the technician
        speaks again meanwhile, the fence moves on and this response's calls come back stale."""
        if not self.response_open:
            self.response_turn = self.turn
            self.response_open = True


class LineIn(BaseModel):
    """A line the model may add. No coverage, rate, amount or billable flag: the server prices."""

    model_config = ConfigDict(extra="forbid")
    part_id: str = Field(description="Part id from resolve_part")
    qty: int = Field(strict=True, description="Integer base units: grams for gas, pieces for parts")
    warehouse_id: str | None = Field(default=None, description="Stock source, only if named")


def _json(result: BaseModel, phase: Phase) -> dict[str, Any]:
    """A tool reply for the model, always with the phase and the legal next tools."""
    out = result.model_dump(mode="json")
    if not out.get("allowed_tools"):
        out["allowed_tools"] = allowed_tools(phase)
    if out.get("phase") is None:
        out["phase"] = phase.value
    return out


def _phase_and_version(
    rt: SessionRuntime, conn: Connection
) -> tuple[Phase, int | None, str | None]:
    draft = store.current_draft(conn, rt.work_order_id)
    phase = store.phase_of(conn, draft)
    return phase, (draft.state.version if draft else None), (draft.id if draft else None)


def verify_quantities(rt: SessionRuntime, conn: Connection, quantities: dict[str, int],
                      selected: list[str] | None = None) -> ToolError | None:
    """Server-captured current speech is evidence; model arguments are only proposals."""
    if not rt.require_quantity_evidence:
        return None
    if rt.completed_input is None or rt.input_turn != rt.response_turn:
        return ToolError(code=ErrorCode.CLARIFY, message="Please say the part and quantity again")
    phrase = rt.completed_input
    if not quantities:
        if quantity_mentioned(phrase):
            return ToolError(code=ErrorCode.CLARIFY,
                             message="Please state the exact quantity to cancel")
        return None  # no spoken quantity: all remaining selected stock
    if len(quantities) != 1 or selected is not None and len(selected) != 1:
        return ToolError(code=ErrorCode.CLARIFY,
                         message="Please give the quantity for one part at a time")
    parsed = parse_quantity(phrase)
    if isinstance(parsed, Clarify):
        return ToolError(code=ErrorCode.CLARIFY,
                         message="Please say one quantity with its unit: " + parsed.reason)
    part_id, proposed = next(iter(quantities.items()))
    part = store.load_parts(conn).get(part_id)
    if part is not None and (type(proposed) is not int or proposed != parsed.qty
                             or part.unit != parsed.unit):
        return ToolError(code=ErrorCode.CLARIFY,
                         message="The quantity does not match what you said. Please repeat it")
    return None


def make_before_tool_callback(rt: SessionRuntime) -> Callable[..., Any]:
    """The gate. Runs before every tool call and returns a reply instead of running the tool when
    the call is not legal now. It never edits a call to make it pass (non-negotiable 4)."""

    async def before_tool_callback(
        tool: Any, args: dict[str, Any], tool_context: Any
    ) -> dict | None:
        def check() -> dict[str, Any] | None:
            with rt.begin() as conn:
                phase, version, _ = _phase_and_version(rt, conn)
                refused: ToolError | None = check_gate(tool.name, phase, version)
                if refused is None:
                    ctx = ToolContext(session_id=rt.session_id, turn_id=rt.response_turn)
                    refused = check_fences(rt.make_fences(conn), rt.actor_id, ctx)
                if refused is None:
                    return None
                if refused.code in (ErrorCode.STALE_SESSION, ErrorCode.STALE_TURN):
                    refused = refused.model_copy(update={
                        "allowed_tools": allowed_tools(phase), "phase": phase.value,
                        "current_version": version})
                return _json(refused, phase)

        return await asyncio.to_thread(check)

    return before_tool_callback


def make_tools(rt: SessionRuntime) -> list[Callable[..., Any]]:
    """The tool functions for one session. ADK builds each schema from the signature and the
    docstring, so both stay short: the context is billed again on every turn."""

    def ctx(draft_id: str | None, expected_version: int | None) -> ToolContext:
        return ToolContext(session_id=rt.session_id, turn_id=rt.response_turn,
                           draft_id=draft_id, expected_version=expected_version)

    async def get_job_context(expected_version: int | None = None) -> dict[str, Any]:
        """Read this job: contract coverage, stock, spending caps and the current draft."""
        def run() -> dict[str, Any]:
            with rt.begin() as conn:
                result = tools.get_job_context(conn, rt.actor_id, rt.work_order_id)
                phase, _, _ = _phase_and_version(rt, conn)
                return _json(result, phase)

        return await asyncio.to_thread(run)

    async def resolve_part(spoken_name: str, expected_version: int | None = None) -> dict[str, Any]:
        """Turn a spoken part name into a part id. Ask the technician if the answer is ambiguous."""
        def run() -> dict[str, Any]:
            with rt.begin() as conn:
                phase, _, draft_id = _phase_and_version(rt, conn)
                call = ResolvePart(ctx=ctx(draft_id, expected_version), spoken_name=spoken_name)
                result = tools.resolve_part(conn, call, serial_no=rt.serial_no)
                return _json(result, phase)

        return await asyncio.to_thread(run)

    async def apply_draft_patch(
        expected_version: int,
        add: list[LineIn] | None = None,
        remove_part_ids: list[str] | None = None,
        set_qty: dict[str, int] | None = None,
        notes: str | None = None,
    ) -> dict[str, Any]:
        """Change the draft. Pass expected_version from the last reply, or 0 for the first draft."""
        def run() -> dict[str, Any]:
            with rt.begin() as conn:
                phase, version, draft_id = _phase_and_version(rt, conn)
                fence = check_fences(rt.make_fences(conn), rt.actor_id,
                                     ctx(draft_id, expected_version))
                if fence is not None:
                    return _json(fence, phase)
                if expected_version != (version or 0):
                    return _json(ToolError(code=ErrorCode.STALE_VERSION,
                        message="The draft changed", current_version=version), phase)
                quantities = {line.part_id: line.qty for line in add or []} | (set_qty or {})
                if quantities and (refused := verify_quantities(rt, conn, quantities)) is not None:
                    return _json(refused, phase)
                patch = ApplyDraftPatch(
                    ctx=ctx(draft_id, expected_version),
                    add=[DraftLine(part_id=ln.part_id, qty=ln.qty, warehouse_id=ln.warehouse_id)
                         for ln in add or []],
                    remove_part_ids=remove_part_ids or [],
                    set_qty=set_qty or {},
                    notes=notes,
                )
                result = tools.apply_draft_patch(
                    conn, rt.actor_id, rt.work_order_id, patch, rt.make_fences(conn))
                if isinstance(result, ToolError):
                    return _json(result, phase)
                return _json(result, Phase(result.phase))

        return await asyncio.to_thread(run)

    def execute(request_type: Any, method: str, expected_version: int | None,
                **kwargs: Any) -> dict[str, Any]:
        with rt.begin() as conn:
            phase, _, draft_id = _phase_and_version(rt, conn)
            request = request_type(ctx=ctx(draft_id, expected_version), **kwargs)
            result = getattr(tools, method)(
                conn, rt.actor_id, rt.work_order_id, request, rt.make_fences(conn))
            return _json(result, phase)

    async def propose_cancellation(
        expected_version: int, part_ids: list[str], original_operation_id: str,
        expected_work_order_version: int, quantities: dict[str, int] | None = None,
        reason: Literal["CUSTOMER_DECLINED"] = "CUSTOMER_DECLINED",
    ) -> dict[str, Any]:
        """Propose cancellation of unused parts. Omitted quantities mean all remaining.

        Copy both revisions and original_operation_id from job context. This only proposes a draft.
        Correct an unconfirmed cancellation by calling this again with its latest expected_version.
        """
        def run() -> dict[str, Any]:
            with rt.begin() as conn:
                phase, version, draft_id = _phase_and_version(rt, conn)
                call_ctx = ctx(draft_id, expected_version)
                fence = check_fences(rt.make_fences(conn), rt.actor_id, call_ctx)
                if fence is not None:
                    return _json(fence, phase)
                if expected_version != (version or 0):
                    return _json(ToolError(code=ErrorCode.STALE_VERSION,
                        message="The draft changed", current_version=version), phase)
                refused = verify_quantities(rt, conn, quantities or {}, part_ids)
                if refused is not None:
                    return _json(refused, phase)
                try:
                    request = ProposeCancellation(
                        ctx=call_ctx, part_ids=part_ids,
                        original_operation_id=original_operation_id,
                        expected_work_order_version=expected_work_order_version,
                        quantities=quantities, reason=reason)
                except ValidationError:
                    return _json(ToolError(code=ErrorCode.CLARIFY,
                        message="Use the source receipt and integer quantities from context"),
                        phase)
                return _json(tools.propose_cancellation(
                    conn, rt.actor_id, rt.work_order_id, request, rt.make_fences(conn)), phase)
        return await asyncio.to_thread(run)

    async def validate_draft(expected_version: int) -> dict[str, Any]:
        """Check coverage, stock, repeat repairs and spending caps for this draft version."""
        return await asyncio.to_thread(execute, ValidateDraft, "validate_draft", expected_version)

    async def choose_option(expected_version: int, part_id: str,
                            warehouse_id: str) -> dict[str, Any]:
        """Choose a stock source offered by validate_draft for one part."""
        return await asyncio.to_thread(execute, ChooseOption, "choose_option", expected_version,
                                       part_id=part_id, warehouse_id=warehouse_id)

    async def request_approval(expected_version: int) -> dict[str, Any]:
        """Ask a manager to review this exact draft version. This never grants approval."""
        return await asyncio.to_thread(execute, RequestApproval, "request_approval",
                                       expected_version)

    async def prepare_confirmation(expected_version: int) -> dict[str, Any]:
        """Get the final server read-back. Speak readback_text exactly, then wait for the user."""
        async with rt.prepare_lock:
            barrier = rt.playback_barrier() if rt.playback_barrier else None
            result = await asyncio.to_thread(execute, PrepareConfirmation, "prepare_confirmation",
                                             expected_version)
            if barrier is not None and result.get("ok"):
                try:
                    await asyncio.wait_for(barrier, 10)
                except TimeoutError:
                    return ToolError(
                        code=ErrorCode.CONFIRMATION_REQUIRED,
                        message="Playback setup failed. Review the read-back card.",
                        phase=result.get("phase"), allowed_tools=result.get("allowed_tools", [])
                    ).model_dump(mode="json")
            return result

    async def get_operation_status(operation_id: str | None = None) -> dict[str, Any]:
        """Read this job's approval, confirmation, receipt and ERP status."""
        def run() -> dict[str, Any]:
            from services.core.domain.operations import operation_id_for

            with rt.begin() as conn:
                phase, version, draft_id = _phase_and_version(rt, conn)
                request = GetOperationStatus(ctx=ctx(draft_id, version),
                                             operation_id=(operation_id or (
                                                 operation_id_for(draft_id) if draft_id else "")))
                result = tools.get_operation_status(
                    conn, rt.actor_id, rt.work_order_id, request, rt.make_fences(conn))
                return _json(result, phase)
        return await asyncio.to_thread(run)

    return [get_job_context, resolve_part, apply_draft_patch, validate_draft, choose_option,
            request_approval, prepare_confirmation, get_operation_status, propose_cancellation]
