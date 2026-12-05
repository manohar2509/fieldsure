"""Resume and read-back limits on real Postgres (docs/transaction-flow.md, rows B and C)."""
import pytest
from sqlalchemy import text

from services.core.db import seed
from services.core.db.repo import sessions
from services.core.domain.contracts import (
    ConfirmationPrompt,
    DraftLine,
    PrepareConfirmation,
    ToolError,
    ValidateDraft,
)
from services.core.domain.flow_status import MAX_READBACK_PROMPTS, tap_only_line, where_am_i
from services.core.domain.state.phase import Phase
from services.core.workflows import tools as wf
from tests.integrity.helpers import ctx, patch
from tests.voice.test_resume_pg import _hero_until, reenter

LANG = "hi-en"  # the seeded technician's saved language

pytestmark = [pytest.mark.integrity, pytest.mark.asyncio]


def _plain_draft(conn):
    """500 g of gas: covered, not a repeat, under the cap. No manager is needed."""
    d = patch(conn, sessions.PgFences(conn), add=[
        DraftLine(part_id="RF-410A", qty=500, warehouse_id="V-17")])
    assert d.ok
    v = wf.validate_draft(conn, "T-17", "WO-4412", ValidateDraft(
        ctx=ctx(d.draft_id, d.version)), sessions.PgFences(conn))
    assert v.ok and not v.needs_manager
    return d


def _prepare(conn, d, turn=None):
    """One agent turn asks for a read-back. Pass `turn` to repeat inside the same turn."""
    if turn is None:
        turn = sessions.advance_turn(conn, "s1")
    return wf.prepare_confirmation(conn, "T-17", "WO-4412", PrepareConfirmation(
        ctx=ctx(d.draft_id, d.version, turn=turn)), sessions.PgFences(conn))


def _open(conn):
    return conn.execute(text(
        "SELECT count(*) FROM confirmations WHERE closed = false AND accepted_at IS NULL")).scalar()


@pytest.fixture()
def fresh(engine):
    with engine.begin() as conn:
        seed.reset(conn)
        sessions.open_session(conn, "T-17", "s1")
    return engine


# ---- C: at most two spoken read-backs per draft version ----------------------------------


def test_third_prompt_for_one_version_is_tap_only_with_a_plain_line(fresh):
    with fresh.begin() as conn:
        d = _plain_draft(conn)
        first, second = _prepare(conn, d), _prepare(conn, d)
        assert not first.tap_only and first.readback_text
        assert not second.tap_only and second.readback_text
        third = _prepare(conn, d)
    assert isinstance(third, ConfirmationPrompt) and third.tap_only
    assert third.readback_text == "" and third.say_aloud == tap_only_line("hi-en")
    assert MAX_READBACK_PROMPTS == 2


def test_a_model_that_calls_the_tool_twice_in_one_turn_spends_one_prompt(fresh):
    with fresh.begin() as conn:
        d = _plain_draft(conn)
        same = sessions.advance_turn(conn, "s1")
        _prepare(conn, d, same)
        _prepare(conn, d, same)
        assert not _prepare(conn, d).tap_only
        assert _prepare(conn, d).tap_only


def test_a_new_version_gets_its_own_two_prompts(fresh):
    with fresh.begin() as conn:
        d = _plain_draft(conn)
        for _ in range(3):
            _prepare(conn, d)
        again = patch(conn, sessions.PgFences(conn), draft_id=d.draft_id, version=d.version,
                      turn=sessions.advance_turn(conn, "s1"), set_qty={"RF-410A": 600})
        assert again.ok and again.version == d.version + 1
        wf.validate_draft(conn, "T-17", "WO-4412", ValidateDraft(
            ctx=ctx(d.draft_id, again.version)), sessions.PgFences(conn))
        reply = _prepare(conn, again)
    assert not reply.tap_only and reply.readback_text


def test_the_tap_only_window_still_confirms_by_tap(fresh):
    from services.core.domain.results import ConfirmRequest
    from services.core.workflows import commit
    with fresh.begin() as conn:
        d = _plain_draft(conn)
        for _ in range(3):
            reply = _prepare(conn, d)
        assert reply.tap_only
        nonce = conn.execute(text(
            "SELECT nonce FROM confirmations WHERE closed = false")).scalar()
        turn = sessions.advance_turn(conn, "s1")
    done = commit.confirm_and_commit(fresh.begin, "T-17", ConfirmRequest(
        draft_id=d.draft_id, version=d.version, hash=reply.canonical_hash, nonce=nonce,
        channel="tap",
        session_id="s1", turn=turn))
    assert not isinstance(done, ToolError), done


def test_a_confirmed_version_is_never_prompted_again(fresh):
    with fresh.begin() as conn:
        d = _plain_draft(conn)
        _prepare(conn, d)
        conn.execute(text("UPDATE drafts SET status = 'committed'"))
        err = _prepare(conn, d)
    assert isinstance(err, ToolError) and err.code.value == "ILLEGAL_STATE"


# ---- B: resume goes back to where the job stopped ----------------------------------------


async def test_resume_while_drafting_says_the_status_and_does_not_start_a_read_back(fresh):
    with fresh.begin() as conn:
        _plain_draft(conn)
    summary = await reenter(fresh)
    head = summary.split("Authoritative job context: ")[0]
    assert where_am_i(Phase.DRAFTING, 1, LANG) in head
    assert "Do not call validate_draft, request_approval or prepare_confirmation" in head
    assert "immediately call prepare_confirmation" not in head


async def test_resume_with_an_open_window_closes_it_and_goes_back_to_drafting(fresh):
    with fresh.begin() as conn:
        d = _plain_draft(conn)
        assert _prepare(conn, d).ok and _open(conn) == 1
    summary = await reenter(fresh)
    head = summary.split("Authoritative job context: ")[0]
    with fresh.begin() as conn:
        assert _open(conn) == 0
    assert where_am_i(Phase.DRAFTING, 1, LANG) in head and "haan confirm" not in head.lower()
    assert "Do not call validate_draft, request_approval or prepare_confirmation" in head


async def test_resume_waiting_for_the_manager_waits(fresh):
    _hero_until(fresh, "awaiting")
    head = (await reenter(fresh)).split("Authoritative job context: ")[0]
    assert "waiting for manager approval" in head
    assert where_am_i(Phase.AWAITING_APPROVAL, 1, LANG) in head
    assert "prepare_confirmation only" not in head


async def test_resume_after_approval_does_not_read_back_by_itself(fresh):
    _hero_until(fresh, "approved")
    head = (await reenter(fresh)).split("Authoritative job context: ")[0]
    assert "ALREADY APPROVED" in head and "only when the technician says to go on" in head
    assert "immediately" not in head


async def test_reconnect_in_a_read_back_phase_does_not_restart_it(fresh):
    with fresh.begin() as conn:
        d = _plain_draft(conn)
        _prepare(conn, d)
    head = (await reenter(fresh, "reconnect")).split("Authoritative job context: ")[0]
    assert head.startswith("[system] Reconnected.")
    assert "Do not call validate_draft, request_approval or prepare_confirmation" in head


# ---- D: kill the socket at every phase and reconnect --------------------------------------


def _armed(engine):
    """A read-back that was spoken and armed, then the socket died before 'haan confirm'."""
    from services.core.workflows import confirmation
    with engine.begin() as conn:
        seed.reset(conn)
        sessions.open_session(conn, "T-17", "s1")
        d = _plain_draft(conn)
        turn = sessions.advance_turn(conn, "s1")
        reply = _prepare(conn, d, turn)
        nonce = conn.execute(text("SELECT nonce FROM confirmations WHERE closed = false")).scalar()
        assert confirmation.arm_window(conn, "T-17", nonce, turn, sessions.PgFences(conn))["ok"]
    return d, reply, nonce


async def test_killed_while_armed_the_old_confirmation_cannot_commit_and_resume_waits(engine):
    from services.core.domain.results import ConfirmRequest
    from services.core.workflows import commit
    d, reply, nonce = _armed(engine)
    head = (await reenter(engine)).split("Authoritative job context: ")[0]
    assert "haan confirm" not in head.lower()
    assert "Do not call validate_draft, request_approval or prepare_confirmation" in head
    with engine.begin() as conn:
        assert _open(conn) == 0
        turn = 99
    late = commit.confirm_and_commit(engine.begin, "T-17", ConfirmRequest(
        draft_id=d.draft_id, version=d.version, hash=reply.canonical_hash, nonce=nonce,
        channel="voice", session_id="s1", turn=turn))
    assert isinstance(late, ToolError)  # the window is closed and the session was replaced


@pytest.mark.parametrize("stage", ["awaiting", "approved", "readback"])
async def test_killed_in_each_manager_phase_resume_does_not_start_a_read_back(engine, stage):
    _hero_until(engine, stage)
    head = (await reenter(engine)).split("Authoritative job context: ")[0]
    assert "haan confirm" not in head.lower() and "immediately" not in head
    with engine.begin() as conn:
        assert _open(conn) == 0


async def test_killed_after_the_commit_resume_never_asks_to_confirm(engine):
    from tests.voice.test_m3_cancellation_voice import _authorise_hero
    _authorise_hero(engine)
    head = (await reenter(engine)).split("Authoritative job context: ")[0]
    assert "ALREADY AUTHORISED" in head and "Do NOT ask to confirm the old authorisation" in head


async def test_a_job_with_no_draft_resumes_as_a_fresh_job(engine):
    with engine.begin() as conn:
        seed.reset(conn)
    assert "New open job with no draft yet" in await reenter(engine)
