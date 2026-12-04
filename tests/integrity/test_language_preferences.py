"""Language changes fence old read-backs atomically against confirmations and reconnects."""
from concurrent.futures import ThreadPoolExecutor, TimeoutError
from contextlib import contextmanager
from threading import Event

import pytest
from sqlalchemy import func, select

from services.core.db import seed
from services.core.db.repo import auth as auth_repo
from services.core.db.repo import sessions
from services.core.db.repo.sessions import PgFences
from services.core.db.tables import confirmations, operations, outbox
from services.core.domain.contracts import ErrorCode
from services.core.domain.results import ConfirmRequest
from services.core.workflows import auth, commit, confirmation
from tests.integrity.test_m2_authorisation import draft_ready, prepare

pytestmark = pytest.mark.integrity


def _readback(engine, *, channel="tap"):
    with engine.begin() as conn:
        seed.reset(conn)
        draft = draft_ready(conn, gas=500)
        window = prepare(conn, draft)
        confirmation.arm_window(conn, "T-17", window["nonce"], 0, PgFences(conn))
        turn = sessions.advance_turn(conn, "s1")
    return ConfirmRequest(draft_id=draft.draft_id, version=draft.version,
                          hash=draft.canonical_hash, nonce=window["nonce"], channel=channel,
                          session_id="s1", turn=turn)


@pytest.mark.parametrize("channel", ["tap", "voice"])
def test_language_change_wins_race_against_old_confirmation(engine, channel):
    request = _readback(engine, channel=channel)
    started = Event()

    def confirm():
        started.set()
        return commit.confirm_and_commit(engine.begin, "T-17", request)

    with ThreadPoolExecutor(max_workers=1) as pool:
        with engine.begin() as conn:
            account = auth.update_my_preferences(conn, "T-17", language="te-en")
            assert account["language"] == "te-en"
            pending = pool.submit(confirm)
            assert started.wait(5)
            with pytest.raises(TimeoutError):
                pending.result(timeout=0.15)
        result = pending.result(timeout=5)
    assert result.code == (ErrorCode.STALE_SESSION if channel == "voice"
                           else ErrorCode.CONFIRMATION_REQUIRED)
    with engine.connect() as conn:
        assert conn.execute(select(confirmations.c.closed)).scalar_one()
        assert conn.execute(select(func.count()).select_from(outbox)).scalar_one() == 0
        assert PgFences(conn).active_session("T-17") is None
        assert auth_repo.get_user_account(conn, "T-17")["language"] == "te-en"


@pytest.mark.parametrize("channel", ["tap", "voice"])
def test_inflight_commit_finishes_before_language_change(engine, channel):
    request = _readback(engine, channel=channel)
    commit_ready, release_commit, preference_started = Event(), Event(), Event()

    @contextmanager
    def paused_commit():
        with engine.begin() as conn:
            yield conn
            commit_ready.set()
            assert release_commit.wait(5)

    def update_language():
        preference_started.set()
        with engine.begin() as conn:
            return auth.update_my_preferences(conn, "T-17", language="te-en")

    with ThreadPoolExecutor(max_workers=2) as pool:
        committing = pool.submit(commit.confirm_and_commit, paused_commit, "T-17", request)
        try:
            assert commit_ready.wait(5)
            changing = pool.submit(update_language)
            assert preference_started.wait(5)
            with pytest.raises(TimeoutError):
                changing.result(timeout=0.15)
        finally:
            release_commit.set()
        result = committing.result(timeout=5)
        assert result.ok and not result.replayed
        assert changing.result(timeout=5)["language"] == "te-en"
    with engine.connect() as conn:
        assert conn.execute(select(func.count()).select_from(outbox)).scalar_one() == 1
        assert conn.execute(select(func.count()).select_from(operations)).scalar_one() == 2
        assert PgFences(conn).active_session("T-17") is None
        assert auth_repo.get_user_account(conn, "T-17")["language"] == "te-en"
    # A tap retry recovers the same receipt after the session was invalidated.
    replay = commit.confirm_and_commit(engine.begin, "T-17", request.model_copy(update={"channel": "tap"}))
    assert replay.ok and replay.replayed and replay.receipt == result.receipt


def test_unchanged_language_and_phone_preserve_live_session(conn):
    sessions.open_session(conn, "T-17", "s1")
    language = auth_repo.get_user_account(conn, "T-17")["language"]
    auth.update_my_preferences(conn, "T-17", language=language)
    auth.update_my_preferences(conn, "T-17", phone="9000000000")
    assert PgFences(conn).active_session("T-17") == "s1"
    with pytest.raises(auth.AuthError):
        auth.update_my_preferences(conn, "T-17", language="unsupported")
    assert PgFences(conn).active_session("T-17") == "s1"


def test_admin_language_change_fences_session_and_reconnect_uses_persisted_language(conn):
    sessions.open_session(conn, "T-17", "old")
    auth.update_user_admin(conn, "T-17", {"language": "te-en"})
    assert PgFences(conn).active_session("T-17") is None
    sessions.open_session(conn, "T-17", "new")
    assert auth_repo.get_user_account(conn, "T-17")["language"] == "te-en"
    assert PgFences(conn).active_session("T-17") == "new"


def test_new_session_readback_uses_new_language_and_new_nonce(engine):
    from services.core.domain.contracts import PrepareConfirmation, ToolContext
    from services.core.workflows import tools

    old = _readback(engine)
    with engine.begin() as conn:
        auth.update_my_preferences(conn, "T-17", language="te-en")
        sessions.open_session(conn, "T-17", "new-language")
        reply = tools.prepare_confirmation(conn, "T-17", "WO-4412", PrepareConfirmation(
            ctx=ToolContext(session_id="new-language", turn_id=0,
                            draft_id=old.draft_id, expected_version=old.version)
        ), PgFences(conn))
        assert reply.ok
        assert reply.readback_text.startswith("Final: repair anumathi")
        assert '"avunu confirm"' in reply.readback_text
        windows = conn.execute(select(confirmations)).mappings().all()
        assert len(windows) == 2
        old_window = next(w for w in windows if w["nonce"] == old.nonce)
        new_window = next(w for w in windows if w["nonce"] != old.nonce)
        assert old_window["closed"]
        assert not new_window["closed"] and new_window["armed_at"] is None
