"""Phase derivation, the tool gate table and the session fences. Pure, no database."""
from datetime import UTC, datetime

import pytest

from services.core.domain.contracts import TOOL_NAMES, ErrorCode, ToolContext
from services.core.domain.state.fences import InMemoryFences, check_fences
from services.core.domain.state.gate import GATE, allowed_tools, check_gate
from services.core.domain.state.phase import (
    ApprovalState,
    ConfirmationState,
    DraftState,
    Phase,
    derive_phase,
)

NOW = datetime(2026, 12, 3, tzinfo=UTC)


def draft(status="open", version=4, h="h4"):
    return DraftState(status=status, version=version, canonical_hash=h)


def approval(version=4, h="h4", decision="approved", superseded=False):
    return ApprovalState(version=version, canonical_hash=h, decision=decision, superseded=superseded)


def window(version=4, h="h4", armed=False, accepted=False, closed=False):
    return ConfirmationState(
        version=version, canonical_hash=h, armed_at=NOW if armed else None,
        accepted_at=NOW if accepted else None, closed=closed,
    )


# ---- phase ------------------------------------------------------------------

def test_no_draft_is_idle():
    assert derive_phase(None) is Phase.IDLE


def test_open_draft_is_drafting():
    assert derive_phase(draft()) is Phase.DRAFTING


def test_awaiting_approval_status():
    assert derive_phase(draft("awaiting_approval")) is Phase.AWAITING_APPROVAL


def test_manager_no_on_the_current_version_ends_the_wait():
    # The draft status stays awaiting_approval after a rejection; the phase must not.
    assert derive_phase(draft("awaiting_approval"), [approval(decision="rejected")]) is Phase.DRAFTING


@pytest.mark.parametrize("old", [
    approval(decision="rejected", version=3),
    approval(decision="rejected", h="other"),
    approval(decision="rejected", superseded=True),
])
def test_a_no_for_another_version_does_not_end_the_wait(old):
    assert derive_phase(draft("awaiting_approval"), [old]) is Phase.AWAITING_APPROVAL


def test_valid_approval_moves_to_approved():
    assert derive_phase(draft(), [approval()]) is Phase.APPROVED


@pytest.mark.parametrize("stale", [
    approval(version=3),            # older version
    approval(h="other"),            # same version, different hash
    approval(superseded=True),      # already superseded
    approval(decision="rejected"),  # rejected
])
def test_approval_that_does_not_match_never_counts(stale):
    assert derive_phase(draft(), [stale]) is Phase.DRAFTING


def test_unarmed_window_is_reading_back_and_armed_is_awaiting_confirmation():
    assert derive_phase(draft(), [approval()], [window()]) is Phase.READING_BACK
    assert derive_phase(draft("awaiting_confirmation"), [approval()],
                        [window(armed=True)]) is Phase.AWAITING_CONFIRMATION


@pytest.mark.parametrize("dead", [
    window(closed=True), window(version=3), window(h="other"), window(armed=True, accepted=True),
])
def test_closed_or_stale_window_is_ignored(dead):
    assert derive_phase(draft(), [approval()], [dead]) is Phase.APPROVED


def test_terminal_statuses():
    assert derive_phase(draft("committed")) is Phase.COMMITTED
    assert derive_phase(draft("cancelled")) is Phase.CLOSED
    assert derive_phase(draft("superseded")) is Phase.CLOSED


# ---- gate -------------------------------------------------------------------

def test_every_tool_has_a_gate_entry_and_there_is_no_commit_tool():
    assert set(GATE) == set(TOOL_NAMES)
    assert not any("commit" in t for t in GATE)


@pytest.mark.parametrize("tool", ["get_job_context", "get_operation_status"])
@pytest.mark.parametrize("phase", list(Phase))
def test_read_tools_are_allowed_everywhere(tool, phase):
    assert check_gate(tool, phase) is None


@pytest.mark.parametrize("phase", [Phase.COMMITTED, Phase.CLOSED])
def test_nothing_can_edit_a_finished_draft(phase):
    for tool in ("apply_draft_patch", "resolve_part", "validate_draft", "request_approval",
                 "prepare_confirmation", "choose_option"):
        rejection = check_gate(tool, phase, current_version=7)
        assert rejection is not None and rejection.code == "ILLEGAL_STATE"
        assert rejection.current_version == 7


@pytest.mark.parametrize("phase", [Phase.AWAITING_APPROVAL, Phase.APPROVED,
                                   Phase.READING_BACK, Phase.AWAITING_CONFIRMATION])
def test_patch_is_allowed_after_approval_started(phase):
    # A correction after approval is legal. It supersedes the approval (apply_draft_patch).
    assert check_gate("apply_draft_patch", phase) is None


def test_confirmation_needs_drafting_or_approved():
    assert check_gate("prepare_confirmation", Phase.DRAFTING) is None
    assert check_gate("prepare_confirmation", Phase.APPROVED) is None
    assert check_gate("prepare_confirmation", Phase.READING_BACK) is None
    assert check_gate("prepare_confirmation", Phase.AWAITING_CONFIRMATION) is None
    for phase in (Phase.IDLE, Phase.AWAITING_APPROVAL, Phase.COMMITTED):
        assert check_gate("prepare_confirmation", phase) is not None


def test_approval_request_only_while_drafting():
    assert check_gate("request_approval", Phase.DRAFTING) is None
    assert check_gate("request_approval", Phase.APPROVED) is not None
    assert check_gate("request_approval", Phase.AWAITING_APPROVAL) is None


def test_cancellation_only_on_finished_or_empty_work_order():
    for tool in ("propose_cancellation", "propose_completion", "propose_credit_note"):
        assert check_gate(tool, Phase.COMMITTED) is None
        assert check_gate(tool, Phase.IDLE) is None
        assert check_gate(tool, Phase.DRAFTING) is not None


def test_rejection_lists_what_is_allowed_now():
    r = check_gate("request_approval", Phase.READING_BACK)
    assert r is not None
    assert r.allowed_tools == allowed_tools(Phase.READING_BACK)
    assert "apply_draft_patch" in r.allowed_tools and "request_approval" not in r.allowed_tools


def test_unknown_tool_is_rejected():
    assert check_gate("commit", Phase.DRAFTING) is not None


# ---- fences -----------------------------------------------------------------

def ctx(session="s1", turn=0):
    return ToolContext(session_id=session, turn_id=turn)


def test_matching_session_and_turn_pass():
    f = InMemoryFences()
    f.open_session("T-17", "s1")
    assert check_fences(f, "T-17", ctx("s1", 0)) is None


def test_new_session_makes_the_old_one_stale():
    f = InMemoryFences()
    f.open_session("T-17", "s1")
    f.open_session("T-17", "s2")
    err = check_fences(f, "T-17", ctx("s1", 0))
    assert err is not None and err.code is ErrorCode.STALE_SESSION
    assert check_fences(f, "T-17", ctx("s2", 0)) is None


def test_new_utterance_makes_older_turn_stale():
    f = InMemoryFences()
    f.open_session("T-17", "s1")
    f.advance_turn("s1")
    err = check_fences(f, "T-17", ctx("s1", 0))
    assert err is not None and err.code is ErrorCode.STALE_TURN
    assert check_fences(f, "T-17", ctx("s1", 1)) is None


def test_unknown_actor_has_no_active_session():
    err = check_fences(InMemoryFences(), "T-99", ctx())
    assert err is not None and err.code is ErrorCode.STALE_SESSION
