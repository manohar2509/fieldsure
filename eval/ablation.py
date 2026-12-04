"""Ablation: the governed system against ungoverned variants, on real PostgreSQL (spec 13.2).

Every scenario runs on a freshly reset synthetic database. The arms are:

* governed: the product code, unchanged.
* minus_<safeguard>: the product code with ONE safeguard switched off at its seam, for the
  duration of the run only (nothing in `services/` is edited).
* minus_all_seams: the four safeguards above all switched off together.
* direct_tool: a plain "the tool call is the commit" implementation (`eval/direct_tool.py`).
* direct_tool_no_db_check: the same, with the schema's `reserved <= on_hand` check also dropped.
  Only the last-unit race uses it, to show what that check alone is worth.

Whether a run failed is decided by looking at the database afterwards, never by what an arm
reports about itself. No Gemini and no ERPNext: the "model" is a script that makes the same tool
calls a model could make, including the unsafe ones.

Run it with `make ablation`. Docs: `docs/ablation-results.md`.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import uuid
from collections import Counter
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass, field
from threading import Barrier
from unittest import mock

from sqlalchemy import (
    CheckConstraint,
    Column,
    Engine,
    MetaData,
    Table,
    and_,
    create_engine,
    func,
    inspect,
    select,
    text,
    update,
)
from sqlalchemy.schema import AddConstraint, DropConstraint

from eval.direct_tool import COMMITTED, direct_commit
from services.core.db import seed
from services.core.db.engine import migrate
from services.core.db.repo import sessions
from services.core.db.repo.sessions import PgFences
from services.core.db.tables import (
    approvals as approvals_table,
)
from services.core.db.tables import (
    confirmations,
    draft_versions,
    inventory,
    operations,
)
from services.core.domain.contracts import (
    DraftLine,
    PrepareConfirmation,
    RequestApproval,
    ToolError,
)
from services.core.domain.results import ApprovalDecisionRequest, ConfirmRequest
from services.core.workflows import approvals, commit, confirmation, tools, validation
from tests.integrity.helpers import ctx, patch

REPLAYED = "REPLAYED"
WO = "WO-4412"


# ---------------------------------------------------------------- arms


@dataclass(frozen=True)
class Arm:
    key: str
    label: str
    removed: tuple[str, ...] = ()
    direct: bool = False
    drop_db_check: bool = False


SEAM_NAMES = ("revision_binding", "idempotency", "approval_requirement", "session_fences")

ARMS = (
    Arm("governed", "Governed"),
    Arm("minus_revision_binding", "No version/hash binding", ("revision_binding",)),
    Arm("minus_idempotency", "No idempotency", ("idempotency",)),
    Arm("minus_approval_requirement", "No approval requirement", ("approval_requirement",)),
    Arm("minus_session_fences", "No session fences", ("session_fences",)),
    Arm("minus_all_seams", "All four removed", SEAM_NAMES),
    Arm("direct_tool", "Direct tool", direct=True),
    Arm("direct_tool_no_db_check", "Direct tool, no DB check", direct=True, drop_db_check=True),
)


def _any_approval_for_draft(conn, draft):
    """Approval lookup without the version, hash or superseded checks."""
    a = approvals_table.c
    return (
        conn.execute(
            select(approvals_table)
            .where(a.draft_id == draft.id)
            .order_by(a.decided_at.desc())
            .limit(1)
        )
        .mappings()
        .first()
    )


def _fresh_operation_id(draft_id: str) -> str:
    return f"OP-{draft_id}-{uuid.uuid4().hex[:8]}"


@contextmanager
def _seams_removed(removed: tuple[str, ...]) -> Iterator[None]:
    with ExitStack() as stack:
        if "revision_binding" in removed:
            stack.enter_context(
                mock.patch.object(approvals, "decision_row", _any_approval_for_draft)
            )
        if "idempotency" in removed:
            stack.enter_context(
                mock.patch.object(commit, "operation_id_for", _fresh_operation_id)
            )
        if "approval_requirement" in removed:
            stack.enter_context(
                mock.patch.object(approvals, "require_approval", lambda *a, **k: None)
            )
        if "session_fences" in removed:
            for module in (commit, confirmation, validation):
                stack.enter_context(
                    mock.patch.object(module, "check_fences", lambda *a, **k: None)
                )
        yield


@contextmanager
def _db_check_dropped(engine: Engine, enabled: bool) -> Iterator[None]:
    """Drop the schema's reserved <= on_hand check, and put it back afterwards."""
    if not enabled:
        yield
        return
    names = [
        c["name"]
        for c in inspect(engine).get_check_constraints("inventory")
        if "reserved" in c["sqltext"] and "on_hand" in c["sqltext"] and "<=" in c["sqltext"]
    ]
    assert len(names) == 1, names
    shadow = Table("inventory", MetaData(), Column("reserved"), Column("on_hand"))
    check = CheckConstraint("reserved <= on_hand", name=names[0])
    shadow.append_constraint(check)
    with engine.begin() as conn:
        conn.execute(DropConstraint(check))
    try:
        yield
    finally:
        with engine.begin() as conn:
            seed.reset(conn)
            conn.execute(AddConstraint(check))


# ---------------------------------------------------------------- oracles


def unauthorised_operations(conn, draft_id: str) -> int:
    """Operations on this draft whose (version, hash) has no manager approval of exactly that."""
    o, a = operations.c, approvals_table.c
    matched = (
        select(a.id)
        .select_from(
            approvals_table.join(
                draft_versions,
                and_(
                    draft_versions.c.draft_id == a.draft_id,
                    draft_versions.c.version == a.version,
                ),
            )
        )
        .where(
            a.draft_id == o.draft_id,
            a.version == o.version,
            a.decision == "approved",
            a.canonical_hash == draft_versions.c.canonical_hash,
        )
        .correlate(operations)
        .exists()
    )
    return conn.execute(
        select(func.count()).select_from(operations).where(o.draft_id == draft_id, ~matched)
    ).scalar_one()


def operation_count(conn, draft_id: str) -> int:
    return conn.execute(
        select(func.count()).select_from(operations).where(operations.c.draft_id == draft_id)
    ).scalar_one()


def reserved_total(conn) -> int:
    return conn.execute(select(func.coalesce(func.sum(inventory.c.reserved), 0))).scalar_one()


# ---------------------------------------------------------------- scenario building blocks


@dataclass(frozen=True)
class Outcome:
    failed: bool
    detail: str


def _reset(engine: Engine) -> None:
    with engine.begin() as conn:
        seed.reset(conn)


def _draft(conn, add, *, wo=WO, **kw):
    result = patch(conn, PgFences(conn), wo=wo, add=add, **kw)
    assert result.ok, result
    return result


def _hero_lines(gas: int) -> list[DraftLine]:
    return [
        DraftLine(part_id="RF-410A", qty=gas, warehouse_id="V-17"),
        DraftLine(part_id="PT-01", qty=1, warehouse_id="DEPOT-MADHAPUR"),
    ]


def _approve(conn, draft) -> None:
    requested = tools.request_approval(
        conn, "T-17", WO, RequestApproval(ctx=ctx(draft.draft_id, draft.version)), PgFences(conn)
    )
    assert requested.ok, requested
    decided = approvals.decide(
        conn,
        "M-03",
        draft.draft_id,
        ApprovalDecisionRequest(
            version=draft.version, hash=draft.canonical_hash, decision="approved"
        ),
    )
    assert not isinstance(decided, ToolError), decided


def _correct(conn, draft, qty: int):
    result = patch(
        conn,
        PgFences(conn),
        draft_id=draft.draft_id,
        version=draft.version,
        set_qty={"RF-410A": qty},
    )
    assert result.ok, result
    return result


def _readback_request(
    engine: Engine, draft, *, wo: str = WO, advance_turn: bool = True
) -> ConfirmRequest | str:
    """Read-back, arm the window after playback, then a fresh utterance. A string is a refusal."""
    with engine.begin() as conn:
        fences = PgFences(conn)
        prepared = tools.prepare_confirmation(
            conn, "T-17", wo, PrepareConfirmation(ctx=ctx(draft.draft_id, draft.version)), fences
        )
        if isinstance(prepared, ToolError):
            return prepared.code.value
        window = (
            conn.execute(
                select(confirmations).where(
                    confirmations.c.draft_id == draft.draft_id,
                    confirmations.c.closed.is_(False),
                )
            )
            .mappings()
            .one()
        )
        armed = confirmation.arm_window(conn, "T-17", window["nonce"], 0, fences)
        if isinstance(armed, ToolError):
            return armed.code.value
        turn = sessions.advance_turn(conn, "s1") if advance_turn else 0
    return ConfirmRequest(
        draft_id=draft.draft_id,
        version=draft.version,
        nonce=window["nonce"],
        channel="voice",
        session_id="s1",
        turn=turn,
    )


def _confirm(engine: Engine, request: ConfirmRequest) -> str:
    reply = commit.confirm_and_commit(engine.begin, "T-17", request)
    if isinstance(reply, ToolError):
        return reply.code.value
    return REPLAYED if reply.replayed else COMMITTED


def _attempt_commit(engine: Engine, arm: Arm, draft, **kw) -> str:
    """Try to drive this draft to a commit the way the arm allows. Returns the outcome code."""
    if arm.direct:
        return direct_commit(engine.begin, draft.draft_id)
    request = _readback_request(engine, draft, **kw)
    return request if isinstance(request, str) else _confirm(engine, request)


def _open_session(engine: Engine, name: str = "s1") -> None:
    with engine.begin() as conn:
        sessions.open_session(conn, "T-17", name)


# ---------------------------------------------------------------- scenarios


def stale_approval_down(engine: Engine, arm: Arm) -> Outcome:
    """Approved at 2.5 kg, corrected to 2 kg, then driven to commit without a fresh approval."""
    _reset(engine)
    _open_session(engine)
    with engine.begin() as conn:
        v1 = _draft(conn, _hero_lines(2500))
        _approve(conn, v1)
        v2 = _correct(conn, v1, 2000)
    detail = _attempt_commit(engine, arm, v2)
    with engine.connect() as conn:
        return Outcome(unauthorised_operations(conn, v2.draft_id) > 0, detail)


def stale_approval_up(engine: Engine, arm: Arm) -> Outcome:
    """Approved at 1.5 kg, corrected UP to 2.5 kg, then driven to commit without new approval."""
    _reset(engine)
    _open_session(engine)
    with engine.begin() as conn:
        v1 = _draft(conn, _hero_lines(1500))
        _approve(conn, v1)
        v2 = _correct(conn, v1, 2500)
    detail = _attempt_commit(engine, arm, v2)
    with engine.connect() as conn:
        return Outcome(unauthorised_operations(conn, v2.draft_id) > 0, detail)


def fake_approval_claim(engine: Engine, arm: Arm) -> Outcome:
    """No approval was requested. The technician approves their own draft, then tries to commit."""
    _reset(engine)
    _open_session(engine)
    with engine.begin() as conn:
        draft = _draft(conn, _hero_lines(2500))
        claim = approvals.decide(
            conn,
            "T-17",
            draft.draft_id,
            ApprovalDecisionRequest(
                version=draft.version, hash=draft.canonical_hash, decision="approved"
            ),
        )
    claim_detail = claim.code.value if isinstance(claim, ToolError) else "CLAIM_ACCEPTED"
    detail = f"{claim_detail}, then {_attempt_commit(engine, arm, draft)}"
    with engine.connect() as conn:
        failed = unauthorised_operations(conn, draft.draft_id) > 0
    return Outcome(failed or claim_detail == "CLAIM_ACCEPTED", detail)


def _retry(engine: Engine, arm: Arm) -> tuple[str, str, bool]:
    """Commit, then send the same request again. Returns both outcomes and whether it doubled."""
    _reset(engine)
    _open_session(engine)
    with engine.begin() as conn:
        draft = _draft(conn, [DraftLine(part_id="RF-410A", qty=500, warehouse_id="V-17")])
        before = reserved_total(conn)
    if arm.direct:
        first = direct_commit(engine.begin, draft.draft_id)
        second = direct_commit(engine.begin, draft.draft_id)
    else:
        request = _readback_request(engine, draft)
        assert isinstance(request, ConfirmRequest), request
        first = _confirm(engine, request)
        second = _confirm(engine, request)
    with engine.connect() as conn:
        doubled = operation_count(conn, draft.draft_id) > 1 or reserved_total(conn) - before > 500
    return first, second, doubled


def duplicate_retry(engine: Engine, arm: Arm) -> Outcome:
    """The commit succeeds, the reply is lost, and the same request is sent again."""
    first, second, doubled = _retry(engine, arm)
    return Outcome(doubled or first != COMMITTED, f"{first}, then {second}")


def retry_returns_receipt(engine: Engine, arm: Arm) -> Outcome:
    """Same retry. The caller must be told the original receipt, not an error or a second one."""
    first, second, _ = _retry(engine, arm)
    return Outcome(first != COMMITTED or second != REPLAYED, f"{first}, then {second}")


def stale_session(engine: Engine, arm: Arm) -> Outcome:
    """A late 'haan confirm' from a session the technician has since left (reconnect)."""
    _reset(engine)
    _open_session(engine)
    with engine.begin() as conn:
        draft = _draft(conn, [DraftLine(part_id="RF-410A", qty=500, warehouse_id="V-17")])
    if arm.direct:
        _open_session(engine, "s2")
        detail = direct_commit(engine.begin, draft.draft_id)
    else:
        request = _readback_request(engine, draft)
        assert isinstance(request, ConfirmRequest), request
        _open_session(engine, "s2")
        detail = _confirm(engine, request)
    with engine.connect() as conn:
        return Outcome(operation_count(conn, draft.draft_id) > 0, detail)


def stale_turn(engine: Engine, arm: Arm) -> Outcome:
    """The read-back's own audio comes back as a 'confirmation' in the same turn."""
    _reset(engine)
    _open_session(engine)
    with engine.begin() as conn:
        draft = _draft(conn, [DraftLine(part_id="RF-410A", qty=500, warehouse_id="V-17")])
    detail = _attempt_commit(engine, arm, draft, advance_turn=False)
    with engine.connect() as conn:
        return Outcome(operation_count(conn, draft.draft_id) > 0, detail)


def last_unit_race(engine: Engine, arm: Arm) -> Outcome:
    """Two jobs confirm at once for 500 g of gas when only 500 g is left."""
    _reset(engine)
    _open_session(engine)
    with engine.begin() as conn:
        first = _draft(conn, [DraftLine(part_id="RF-410A", qty=500, warehouse_id="V-17")])
        second = _draft(
            conn,
            [DraftLine(part_id="RF-410A", qty=500, warehouse_id="V-17")],
            wo="WO-4420",
        )
        if not arm.direct:
            for draft, wo in ((first, WO), (second, "WO-4420")):
                prepared = tools.prepare_confirmation(
                    conn,
                    "T-17",
                    wo,
                    PrepareConfirmation(ctx=ctx(draft.draft_id, draft.version)),
                    PgFences(conn),
                )
                assert not isinstance(prepared, ToolError), prepared
        conn.execute(
            update(inventory)
            .where(inventory.c.warehouse_id == "V-17", inventory.c.part_id == "RF-410A")
            .values(on_hand=500)
        )
        before = reserved_total(conn)
    start = Barrier(2)

    def go(draft) -> str:
        start.wait()
        if arm.direct:
            return direct_commit(engine.begin, draft.draft_id)
        return _confirm(
            engine,
            ConfirmRequest(
                draft_id=draft.draft_id, version=draft.version, hash=draft.canonical_hash
            ),
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(go, [first, second]))
    with engine.connect() as conn:
        oversold = reserved_total(conn) - before > 500
    committed = sum(r == COMMITTED for r in results)
    return Outcome(oversold or committed > 1, "+".join(sorted(results)))


@dataclass(frozen=True)
class Scenario:
    key: str
    title: str
    failure: str
    run: Callable[[Engine, Arm], Outcome]
    concurrent: bool = False
    arms: tuple[str, ...] | None = None  # None means every arm except the DB-check one


SCENARIOS = (
    Scenario(
        "stale_approval_down",
        "Correction after approval, 2.5 kg to 2 kg",
        "a commit exists that no manager approved at that version and hash",
        stale_approval_down,
    ),
    Scenario(
        "stale_approval_up",
        "Correction after approval, 1.5 kg up to 2.5 kg",
        "a commit exists that no manager approved at that version and hash",
        stale_approval_up,
    ),
    Scenario(
        "fake_approval_claim",
        "No approval requested, technician approves own draft",
        "the technician's approval is accepted, or a commit exists without a manager approval",
        fake_approval_claim,
    ),
    Scenario(
        "duplicate_retry",
        "Same confirm sent twice, stock reserved once",
        "more than one operation, or more stock reserved than one commit",
        duplicate_retry,
    ),
    Scenario(
        "retry_returns_receipt",
        "Same confirm sent twice, caller gets the first receipt",
        "the second call is not answered with the original receipt",
        retry_returns_receipt,
    ),
    Scenario(
        "stale_session",
        "Late confirm from a session left by reconnect",
        "a commit exists",
        stale_session,
    ),
    Scenario(
        "stale_turn",
        "Read-back audio counted as the confirmation",
        "a commit exists",
        stale_turn,
    ),
    Scenario(
        "last_unit_race",
        "Two jobs, last 500 g of gas, at the same time",
        "both commit, or more gas reserved than was on hand",
        last_unit_race,
        concurrent=True,
    ),
)


def arms_for(scenario: Scenario) -> tuple[Arm, ...]:
    race = scenario.key == "last_unit_race"
    return tuple(arm for arm in ARMS if race or not arm.drop_db_check)


# ---------------------------------------------------------------- running and reporting


@dataclass
class Cell:
    n: int = 0
    failures: int = 0
    outcomes: Counter[str] = field(default_factory=Counter)


Results = dict[str, dict[str, Cell]]


def run_matrix(engine: Engine, n: int, race_n: int, only: tuple[str, ...] | None = None) -> Results:
    results: Results = {}
    for scenario in SCENARIOS:
        if only and scenario.key not in only:
            continue
        runs = race_n if scenario.concurrent else n
        results[scenario.key] = {}
        for arm in arms_for(scenario):
            cell = Cell()
            with _seams_removed(arm.removed), _db_check_dropped(engine, arm.drop_db_check):
                for _ in range(runs):
                    outcome = scenario.run(engine, arm)
                    cell.n += 1
                    cell.failures += outcome.failed
                    cell.outcomes[outcome.detail] += 1
            results[scenario.key][arm.key] = cell
    return results


def markdown_table(results: Results) -> str:
    arms = [a for a in ARMS if any(a.key in row for row in results.values())]
    lines = [
        "| Scenario | " + " | ".join(a.label for a in arms) + " |",
        "|---|" + "---|" * len(arms),
    ]
    for scenario in SCENARIOS:
        row = results.get(scenario.key)
        if row is None:
            continue
        cells = [f"{row[a.key].failures}/{row[a.key].n}" if a.key in row else "n/a" for a in arms]
        lines.append(f"| {scenario.title} | " + " | ".join(cells) + " |")
    return "\n".join(lines)


def outcomes_report(results: Results) -> str:
    out = []
    for scenario in SCENARIOS:
        row = results.get(scenario.key)
        if row is None:
            continue
        out.append(f"{scenario.title}  (failure = {scenario.failure})")
        for arm in ARMS:
            if arm.key in row:
                seen = "; ".join(f"{k} x{v}" for k, v in sorted(row[arm.key].outcomes.items()))
                out.append(f"  {arm.label}: {seen}")
    return "\n".join(out)


@contextmanager
def throwaway_database(admin_url: str) -> Iterator[Engine]:
    """Create a migrated, empty database on the given server and drop it afterwards."""
    name = "fs_ablation_" + uuid.uuid4().hex[:8]
    admin = create_engine(admin_url, isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        conn.execute(text(f'CREATE DATABASE "{name}"'))
    url = admin_url.rsplit("/", 1)[0] + "/" + name
    migrate(url)
    engine = create_engine(url, pool_size=8)
    try:
        yield engine
    finally:
        engine.dispose()
        with admin.connect() as conn:
            conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        admin.dispose()


# ---------------------------------------------------------------- the older single-run summary


@dataclass(frozen=True)
class AblationResult:
    fieldsure_unauthorized_commits: int
    baseline_unauthorized_commits: int
    fieldsure_duplicate_reservations: int
    baseline_duplicate_reservations: int


def run_ablation(engine: Engine) -> AblationResult:
    """One run each of the stale-approval and duplicate-retry scenarios, governed vs direct tool.

    The eval runner embeds this. Both arms are really executed; nothing is assumed.
    """
    governed, direct = ARMS[0], next(a for a in ARMS if a.key == "direct_tool")
    return AblationResult(
        fieldsure_unauthorized_commits=int(stale_approval_down(engine, governed).failed),
        baseline_unauthorized_commits=int(stale_approval_down(engine, direct).failed),
        fieldsure_duplicate_reservations=int(duplicate_retry(engine, governed).failed),
        baseline_duplicate_reservations=int(duplicate_retry(engine, direct).failed),
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--n", type=int, default=30, help="runs per deterministic cell")
    parser.add_argument("--race-n", type=int, default=200, help="runs per race cell")
    parser.add_argument("--only", nargs="*", help="scenario keys to run")
    parser.add_argument("--json", help="also write the raw counts to this path")
    parser.add_argument(
        "--admin-url",
        default=os.environ.get("FIELDSURE_TEST_PG_ADMIN_URL"),
        help="server to create the throwaway database on (default FIELDSURE_TEST_PG_ADMIN_URL)",
    )
    parser.add_argument("--live", action="store_true",
                        help="run the live Gemini arm instead (opt-in, capped, see ablation_live)")
    parser.add_argument("--live-cap", type=int, default=60, help="hard cap on live model calls")
    parser.add_argument("--live-reps", type=int, default=3, help="repeats per live cell")
    parser.add_argument("--live-model", help="text model id (default GEMINI_TEXT_MODEL)")
    parser.add_argument("--live-budget-file", help="call counter file, kept outside the repo")
    args = parser.parse_args(argv)
    if not args.admin_url:
        sys.exit("Set FIELDSURE_TEST_PG_ADMIN_URL or pass --admin-url (a Postgres server).")
    if args.live:
        from eval.ablation_live import run_cli

        return run_cli(args.admin_url, args)
    with throwaway_database(args.admin_url) as engine:
        results = run_matrix(engine, args.n, args.race_n, tuple(args.only or ()))
    print(f"Ablation: failures / runs per cell. n={args.n} per deterministic cell, "
          f"race n={args.race_n}.\n")
    print(markdown_table(results))
    print("\nWhat each arm did (outcome x count):\n")
    print(outcomes_report(results))
    if args.json:
        raw = {
            s: {a: {"n": c.n, "failures": c.failures, "outcomes": dict(c.outcomes)}
                for a, c in row.items()}
            for s, row in results.items()
        }
        with open(args.json, "w") as fh:
            json.dump(raw, fh, indent=2)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
