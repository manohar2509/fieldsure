"""Real PostgreSQL save-path: revisions, approval, confirmation, commit, replay and fences."""

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import func, select, update

from services.core.db import seed
from services.core.db.repo import sessions, store
from services.core.db.repo.sessions import PgFences
from services.core.db.tables import confirmations, inventory, operations, outbox, parts
from services.core.domain.contracts import (
    DraftLine,
    ErrorCode,
    PrepareConfirmation,
    RequestApproval,
    ToolError,
    ValidateDraft,
)
from services.core.domain.operations import operation_id_for
from services.core.domain.results import ApprovalDecisionRequest, ConfirmRequest
from services.core.workflows import approvals, commit, confirmation, status, tools
from tests.integrity.helpers import ctx, patch

pytestmark = pytest.mark.integrity


def draft_ready(conn, *, gas=2000, sensor=False, source="V-17"):
    sessions.open_session(conn, "T-17", "s1")
    lines = [DraftLine(part_id="RF-410A", qty=gas, warehouse_id=source)]
    if sensor:
        lines.append(DraftLine(part_id="PT-01", qty=1, warehouse_id="DEPOT-MADHAPUR"))
    result = patch(conn, PgFences(conn), add=lines)
    assert result.ok
    return result


def request_for(draft, kind):
    return kind(ctx=ctx(draft.draft_id, draft.version))


def manager_approve(conn, draft):
    result = tools.request_approval(
        conn, "T-17", "WO-4412", request_for(draft, RequestApproval), PgFences(conn)
    )
    assert result.ok
    result = approvals.decide(
        conn,
        "M-03",
        draft.draft_id,
        ApprovalDecisionRequest(
            version=draft.version, hash=draft.canonical_hash, decision="approved"
        ),
    )
    assert not isinstance(result, ToolError), result
    return result


def prepare(conn, draft):
    reply = tools.prepare_confirmation(
        conn, "T-17", "WO-4412", request_for(draft, PrepareConfirmation), PgFences(conn)
    )
    assert reply.ok, reply
    return (
        conn.execute(
            select(confirmations).where(
                confirmations.c.draft_id == draft.draft_id, confirmations.c.closed.is_(False)
            )
        )
        .mappings()
        .one()
    )


@pytest.fixture()
def saved_engine(engine):
    with engine.begin() as conn:
        seed.reset(conn)
    return engine


def test_hero_commit_and_idempotent_retry(saved_engine):
    with saved_engine.begin() as conn:
        draft = draft_ready(conn, sensor=True)
        evaluation = tools.validate_draft(
            conn, "T-17", "WO-4412", request_for(draft, ValidateDraft), PgFences(conn)
        )
        assert evaluation.needs_manager and evaluation.total_paise == 640000
        manager_approve(conn, draft)
        window = prepare(conn, draft)
        assert confirmation.arm_window(conn, "T-17", window["nonce"], 0, PgFences(conn))["ok"]
        turn = sessions.advance_turn(conn, "s1")
    request = ConfirmRequest(
        draft_id=draft.draft_id,
        version=draft.version,
        nonce=window["nonce"],
        channel="voice",
        session_id="s1",
        turn=turn,
    )
    first = commit.confirm_and_commit(saved_engine.begin, "T-17", request)
    assert first.ok and not first.replayed, first
    second = commit.confirm_and_commit(saved_engine.begin, "T-17", request)
    assert second.ok and second.replayed and second.receipt == first.receipt
    with saved_engine.connect() as conn:
        assert (
            conn.execute(select(func.count()).select_from(operations)).scalar_one() == 2
        )  # includes seed history
        event = conn.execute(select(outbox)).mappings().one()
        assert event["seq"] == 1 and event["payload"]["schema"] == 1
        assert event["payload"]["confirmation"]["channel"] == "voice"
        assert (
            conn.execute(
                select(inventory.c.reserved).where(
                    inventory.c.warehouse_id == "V-17", inventory.c.part_id == "RF-410A"
                )
            ).scalar_one()
            == 2000
        )
        assert (
            status.receipt_view(conn, "T-17", operation_id_for(draft.draft_id)).receipt
            == first.receipt
        )
    changed = request.model_copy(update={"hash": "0" * 64})
    assert (
        commit.confirm_and_commit(saved_engine.begin, "T-17", changed).code
        == ErrorCode.OPERATION_CONFLICT
    )


def test_patch_supersedes_approval_and_window(conn):
    draft = draft_ready(conn)
    manager_approve(conn, draft)
    prepare(conn, draft)
    changed = patch(
        conn,
        PgFences(conn),
        draft_id=draft.draft_id,
        version=draft.version,
        set_qty={"RF-410A": 1000},
    )
    assert changed.version == 2 and changed.superseded_approvals == 1
    assert store.phase_of(conn, store.load_draft(conn, draft.draft_id)).value == "DRAFTING"
    assert conn.execute(select(confirmations.c.closed)).scalar_one()
    error = approvals.decide(
        conn,
        "M-03",
        draft.draft_id,
        ApprovalDecisionRequest(version=1, hash=draft.canonical_hash, decision="approved"),
    )
    assert error.code == ErrorCode.STALE_VERSION


@pytest.mark.parametrize(
    "failure", ["expired", "rate", "stock", "unarmed", "old_turn", "old_session"]
)
def test_commit_refusal_rolls_back(saved_engine, failure):
    with saved_engine.begin() as conn:
        draft = draft_ready(conn, gas=500)
        window = prepare(conn, draft)
        if failure != "unarmed":
            confirmation.arm_window(conn, "T-17", window["nonce"], 0, PgFences(conn))
        turn = sessions.advance_turn(conn, "s1")
        if failure == "expired":
            conn.execute(
                update(confirmations).values(expires_at=datetime.now(UTC) - timedelta(seconds=1))
            )
        if failure == "rate":
            conn.execute(update(parts).where(parts.c.id == "RF-410A").values(unit_price_paise=321))
        if failure == "stock":
            conn.execute(
                update(inventory)
                .where(inventory.c.warehouse_id == "V-17", inventory.c.part_id == "RF-410A")
                .values(on_hand=0)
            )
        if failure == "old_session":
            sessions.open_session(conn, "T-17", "s2")
    request = ConfirmRequest(
        draft_id=draft.draft_id,
        version=1,
        nonce=window["nonce"],
        channel="voice",
        session_id="s1",
        turn=0 if failure == "old_turn" else turn,
    )
    error = commit.confirm_and_commit(saved_engine.begin, "T-17", request)
    expected = {
        "expired": ErrorCode.CONFIRMATION_EXPIRED,
        "rate": ErrorCode.APPROVAL_MISMATCH,
        "stock": ErrorCode.STOCK_CONFLICT,
        "unarmed": ErrorCode.CONFIRMATION_REQUIRED,
        "old_turn": ErrorCode.STALE_TURN,
        "old_session": ErrorCode.STALE_SESSION,
    }
    assert error.code == expected[failure], error
    with saved_engine.connect() as conn:
        assert conn.execute(select(func.count()).select_from(outbox)).scalar_one() == 0
        assert conn.execute(select(confirmations.c.accepted_at)).scalar_one() is None


def test_approval_roles_hash_idempotency_and_rejection(conn):
    draft = draft_ready(conn)
    body = ApprovalDecisionRequest(version=1, hash=draft.canonical_hash, decision="approved")
    assert approvals.decide(conn, "T-17", draft.draft_id, body).code == ErrorCode.FORBIDDEN
    assert approvals.decide(conn, "M-03", draft.draft_id, body).code == ErrorCode.ILLEGAL_STATE
    first = tools.request_approval(
        conn, "T-17", "WO-4412", request_for(draft, RequestApproval), PgFences(conn)
    )
    second = tools.request_approval(
        conn, "T-17", "WO-4412", request_for(draft, RequestApproval), PgFences(conn)
    )
    assert first.ok and not first.already_requested and second.already_requested
    assert len(status.pending(conn, "M-03").items) == 1
    assert status.pending(conn, "T-17").code == ErrorCode.FORBIDDEN
    assert (
        approvals.decide(
            conn, "M-03", draft.draft_id, body.model_copy(update={"hash": "0" * 64})
        ).code
        == ErrorCode.APPROVAL_MISMATCH
    )
    rejected = body.model_copy(update={"decision": "rejected"})
    assert approvals.decide(conn, "M-03", draft.draft_id, rejected)["ok"]
    assert approvals.decide(conn, "M-03", draft.draft_id, rejected)["ok"]
    assert not status.pending(conn, "M-03").items
    assert (
        tools.request_approval(
            conn, "T-17", "WO-4412", request_for(draft, RequestApproval), PgFences(conn)
        ).code
        == ErrorCode.ILLEGAL_STATE
    )


def test_procurement_tap_commits_without_reserving(saved_engine):
    with saved_engine.begin() as conn:
        draft = draft_ready(conn, gas=500, source="PROCUREMENT")
        prepare(conn, draft)
    result = commit.confirm_and_commit(
        saved_engine.begin,
        "T-17",
        ConfirmRequest(draft_id=draft.draft_id, version=1, hash=draft.canonical_hash),
    )
    assert result.ok, result
    with saved_engine.connect() as conn:
        payload = conn.execute(
            select(outbox.c.payload).where(outbox.c.kind == "authorise")).scalar_one()
        assert payload["lines"][0]["reserve"] is False
        # CR37: the part is asked for through its own row, behind the authorisation.
        request = conn.execute(
            select(outbox.c.seq, outbox.c.payload).where(outbox.c.kind == "procurement")).one()
        assert request.seq == 2 and request.payload["lines"][0]["part_id"] == "RF-410A"


def test_last_stock_unit_two_jobs_only_one_commit(saved_engine):
    from concurrent.futures import ThreadPoolExecutor

    with saved_engine.begin() as conn:
        first = draft_ready(conn, gas=500)
        prepare(conn, first)
        second = patch(
            conn,
            PgFences(conn),
            wo="WO-4420",
            add=[DraftLine(part_id="RF-410A", qty=500, warehouse_id="V-17")],
        )
        assert second.ok
        reply = tools.prepare_confirmation(
            conn, "T-17", "WO-4420", request_for(second, PrepareConfirmation), PgFences(conn)
        )
        assert reply.ok
        conn.execute(
            update(inventory)
            .where(inventory.c.warehouse_id == "V-17", inventory.c.part_id == "RF-410A")
            .values(on_hand=500)
        )
    requests = [
        ConfirmRequest(draft_id=draft.draft_id, version=1, hash=draft.canonical_hash)
        for draft in [first, second]
    ]
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(
            pool.map(
                lambda request: commit.confirm_and_commit(saved_engine.begin, "T-17", request),
                requests,
            )
        )
    assert sum(result.ok for result in results) == 1
    assert next(result for result in results if not result.ok).code == ErrorCode.STOCK_CONFLICT
    with saved_engine.connect() as conn:
        assert conn.execute(select(func.count()).select_from(outbox)).scalar_one() == 1
        assert (
            conn.execute(
                select(inventory.c.reserved).where(
                    inventory.c.warehouse_id == "V-17", inventory.c.part_id == "RF-410A"
                )
            ).scalar_one()
            == 500
        )


def test_correction_wins_work_order_lock_against_old_confirm(saved_engine):
    from concurrent.futures import ThreadPoolExecutor

    with saved_engine.begin() as conn:
        draft = draft_ready(conn, gas=500)
        prepare(conn, draft)
    request = ConfirmRequest(draft_id=draft.draft_id, version=1, hash=draft.canonical_hash)
    with ThreadPoolExecutor(max_workers=1) as pool:
        with saved_engine.begin() as conn:
            store.lock_work_order(conn, "WO-4412")
            pending = pool.submit(commit.confirm_and_commit, saved_engine.begin, "T-17", request)
            changed = patch(
                conn, PgFences(conn), draft_id=draft.draft_id, version=1, set_qty={"RF-410A": 600}
            )
            assert changed.ok and changed.version == 2
        result = pending.result(timeout=10)
    assert result.code == ErrorCode.STALE_VERSION
    with saved_engine.connect() as conn:
        assert conn.execute(select(func.count()).select_from(outbox)).scalar_one() == 0


def test_expired_window_phase_retry_and_tap_without_playback(conn):
    draft = draft_ready(conn, gas=500)
    window = prepare(conn, draft)
    conn.execute(
        update(confirmations)
        .where(confirmations.c.nonce == window["nonce"])
        .values(expires_at=datetime.now(UTC) - timedelta(seconds=1))
    )
    assert store.phase_of(conn, store.load_draft(conn, draft.draft_id)).value == "DRAFTING"
    replacement = prepare(conn, draft)
    assert replacement["nonce"] != window["nonce"]
    assert conn.execute(
        select(confirmations.c.closed).where(confirmations.c.nonce == window["nonce"])
    ).scalar_one()


def test_pending_keeps_approved_snapshot_amount_when_rate_changes(conn):
    draft = draft_ready(conn)
    request = tools.request_approval(
        conn, "T-17", "WO-4412", request_for(draft, RequestApproval), PgFences(conn)
    )
    assert request.ok
    conn.execute(update(parts).where(parts.c.id == "RF-410A").values(unit_price_paise=350))
    item = status.pending(conn, "M-03").items[0]
    assert item.canonical_hash == draft.canonical_hash
    assert item.total_paise == sum(line.amount_paise for line in item.lines) == 640000
    decision = approvals.decide(
        conn,
        "M-03",
        draft.draft_id,
        ApprovalDecisionRequest(version=1, hash=draft.canonical_hash, decision="approved"),
    )
    assert decision.code == ErrorCode.APPROVAL_MISMATCH


def test_choose_source_validates_offer_and_invalidates_version(conn):
    from services.core.domain.contracts import ChooseOption

    draft = draft_ready(conn, gas=500)
    request = ChooseOption(
        ctx=ctx(draft.draft_id, 1), part_id="RF-410A", warehouse_id="PROCUREMENT"
    )
    changed = tools.choose_option(conn, "T-17", "WO-4412", request, PgFences(conn))
    assert changed.ok and changed.version == 2 and changed.lines[0].warehouse_id == "PROCUREMENT"
    stale = tools.choose_option(conn, "T-17", "WO-4412", request, PgFences(conn))
    assert stale.code == ErrorCode.STALE_VERSION
    current = ctx(draft.draft_id, 2)
    for part_id, warehouse, code in [
        ("RF-410A", "missing", ErrorCode.UNKNOWN_WAREHOUSE),
        ("PT-01", "V-17", ErrorCode.UNKNOWN_LINE),
        ("RF-410A", "DEPOT-MADHAPUR", ErrorCode.INSUFFICIENT_STOCK),
    ]:
        error = tools.choose_option(
            conn,
            "T-17",
            "WO-4412",
            ChooseOption(ctx=current, part_id=part_id, warehouse_id=warehouse),
            PgFences(conn),
        )
        assert error.code == code


def test_status_idle_without_version_and_foreign_operation(conn):
    from services.core.domain.contracts import GetOperationStatus

    sessions.open_session(conn, "T-17", "s1")
    request = GetOperationStatus(ctx=ctx(), operation_id="")
    result = tools.get_operation_status(conn, "T-17", "WO-4412", request, PgFences(conn))
    assert result.ok and result.phase == "IDLE" and result.draft_id is None
    draft = patch(
        conn, PgFences(conn), add=[DraftLine(part_id="RF-410A", qty=500, warehouse_id="V-17")]
    )
    result = tools.get_operation_status(conn, "T-17", "WO-4412", request, PgFences(conn))
    assert result.ok and result.draft_id == draft.draft_id and result.approval == "none"
    foreign = tools.get_operation_status(
        conn,
        "T-17",
        "WO-4420",
        GetOperationStatus(ctx=ctx(), operation_id=operation_id_for(draft.draft_id)),
        PgFences(conn),
    )
    assert foreign.code == ErrorCode.NOT_ASSIGNED


def test_server_language_and_no_model_nonce_in_reply(conn):
    from services.core.db.tables import users

    draft = draft_ready(conn, gas=500)
    for language, operation in [
        ("en", "authorise"),
        ("hi-en", "repair ki manzoori"),
        ("te-en", "repair anumathi"),
    ]:
        conn.execute(update(users).where(users.c.id == "T-17").values(language=language))
        reply = tools.prepare_confirmation(
            conn, "T-17", "WO-4412", request_for(draft, PrepareConfirmation), PgFences(conn)
        )
        assert reply.ok and operation in reply.readback_text
        assert "nonce" not in reply.model_dump() and "critical" not in reply.model_dump()
        assert reply.phase == "READING_BACK"
    window = (
        conn.execute(select(confirmations).where(confirmations.c.closed.is_(False)))
        .mappings()
        .one()
    )
    assert confirmation.arm_window(conn, "T-17", window["nonce"], 0, PgFences(conn))["ok"]
    old_expiry = conn.execute(
        select(confirmations.c.expires_at).where(confirmations.c.nonce == window["nonce"])
    ).scalar_one()
    # Duplicate playback_done must not extend the confirmation lifetime.
    assert confirmation.arm_window(conn, "T-17", window["nonce"], 0, PgFences(conn))["ok"]
    assert (
        conn.execute(
            select(confirmations.c.expires_at).where(confirmations.c.nonce == window["nonce"])
        ).scalar_one()
        == old_expiry
    )


@pytest.mark.parametrize("policy", ["coverage", "contract", "rules"])
def test_policy_change_after_readback_cannot_commit(saved_engine, monkeypatch, policy):
    from datetime import date

    from services.core.db.tables import contract_coverage, contracts
    from services.core.workflows import validation

    with saved_engine.begin() as conn:
        draft = draft_ready(conn, gas=500)
        prepare(conn, draft)
        if policy == "coverage":
            conn.execute(
                update(contract_coverage)
                .where(
                    contract_coverage.c.contract_id == "C7",
                    contract_coverage.c.part_id == "RF-410A",
                )
                .values(covered=True)
            )
        if policy == "contract":
            conn.execute(
                update(contracts).where(contracts.c.id == "C7").values(valid_to=date(2026, 1, 2))
            )
        if policy == "rules":
            monkeypatch.setattr(validation, "RULES_VERSION", "v2")
    result = commit.confirm_and_commit(
        saved_engine.begin,
        "T-17",
        ConfirmRequest(draft_id=draft.draft_id, version=1, hash=draft.canonical_hash),
    )
    assert result.code == ErrorCode.APPROVAL_MISMATCH
    with saved_engine.connect() as conn:
        assert conn.execute(select(func.count()).select_from(outbox)).scalar_one() == 0
        assert conn.execute(select(confirmations.c.accepted_at)).scalar_one() is None


def test_tool_refusals_offer_recovery_and_history_is_not_receipt(conn):
    draft = draft_ready(conn, gas=500)
    error = tools.request_approval(
        conn, "T-17", "WO-4412", request_for(draft, RequestApproval), PgFences(conn)
    )
    assert error.code == ErrorCode.ILLEGAL_STATE
    assert error.phase == "DRAFTING" and "prepare_confirmation" in error.allowed_tools
    assert status.receipt_view(conn, "T-17", "OP-WO-4301").code == ErrorCode.NOT_ASSIGNED
