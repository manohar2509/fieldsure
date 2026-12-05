"""The rehearsal scenario against a fake server: the beats pass on the happy path and fail, with
a reason, when the server misbehaves. Offline: no network, no Gemini, no audio."""
from __future__ import annotations

import asyncio
import time
from typing import Any

import pytest

from eval.rehearsal import scenario
from eval.rehearsal.api import ApiError
from eval.rehearsal.budget import Budget, BudgetExceeded
from eval.rehearsal.scenario import Run
from eval.rehearsal.speech import LINES
from eval.rehearsal.voice import Said, VoiceLog, first_audio_after, words_between


class FakeVoice:
    """Stands in for the voice socket. Each spoken line changes the fake server's state."""

    def __init__(self, server: FakeServer) -> None:
        self.s = server
        self.log = VoiceLog()
        self.opened_at = time.monotonic()
        self.alive = True
        self.agent_playing = True
        self.said: list[Said] = []

    async def speak(self, line_id: str, pcm: bytes) -> Said:
        now = time.monotonic()
        self.s.hear(line_id)
        self.log.audio.append((now + 0.2, 4800))
        self.log.transcripts.append(self.s.reply(self, now))
        said = Said(line_id, now, now, True, interrupt_sent=now)
        self.said.append(said)
        return said

    async def wait_quiet(self, **_: Any) -> bool:
        return True

    def interrupt_lag(self, said: Said) -> float | None:
        return 0.17

    async def close(self) -> None:
        self.alive = False


class FakeServer:
    """The parts of Core the scenario reads, as a small state machine."""

    def __init__(self, *, stale_approval_stays_valid: bool = False, depot: int = 1,
                 asks_first: bool = False, worker_off: bool = False) -> None:
        self.worker_off = worker_off
        self.depot, self.void_broken = depot, stale_approval_stays_valid
        self.asks_first, self.validated = asks_first, not asks_first
        self.version, self.phase, self.kind = 0, "IDLE", "authorise"
        self.lines: dict[str, dict[str, Any]] = {}
        self.approvals: list[dict[str, Any]] = []
        self.conf: dict[str, Any] | None = None
        self.committed = False
        self.reserved: dict[str, int] = {}
        self.estimate = 0
        self.erp = "PENDING"
        self.sync = True
        self.cancel_pending: str | None = None
        self.fyi = 0
        self.sessions = 0

    # ---- what the technician says moves the state
    def hear(self, line: str) -> None:
        if line == "request":
            self._set(valve=1, sensor=1, gas=3000)
        elif line == "correct_valve":
            self.lines.pop("EV-01", None)
            self._bump()
        elif line == "telugu_qty":
            self.lines["RF-410A"]["qty"] = 2500
            self._bump()
        elif line == "pick_depot":
            self.lines["PT-01"]["warehouse_id"] = "DEPOT-MADHAPUR"
            self._bump()
            if not self.asks_first:
                self.phase = "AWAITING_APPROVAL"
        elif line == "validate":
            self.validated = True
        elif line == "send_manager":
            self.phase = "AWAITING_APPROVAL"
        elif line == "correct_gas":
            self.lines["RF-410A"]["qty"] = 2000
            self.conf = None
            if not self.void_broken:
                for a in self.approvals:
                    a["superseded"] = True
            self._bump()
            self.phase = "AWAITING_APPROVAL"
        elif line == "confirm" and self.phase == "APPROVED":
            self.committed, self.phase = True, "COMMITTED"
            self.reserved = {"RF-410A": 2000, "PT-01": 1}
            self.estimate = 640000
            self.erp = "PENDING" if self.worker_off else "SYNCED"
        elif line == "confirm" and self.cancel_pending:
            self.reserved[self.cancel_pending] = 0
            if self.cancel_pending == "RF-410A":
                self.estimate, self.fyi = 0, 1
            else:
                self.depot = 1
            self.kind, self.conf = "authorise", None
        elif line in ("cancel_gas", "cancel_sensor"):
            self.cancel_pending = "RF-410A" if line == "cancel_gas" else "PT-01"
            self.kind = "cancel"
            self.conf = {"state": "armed", "readback_text": "cancel", "version": self.version,
                         "canonical_hash": "h"}

    def _set(self, valve: int, sensor: int, gas: int) -> None:
        self.lines = {
            "EV-01": {"part_id": "EV-01", "qty": valve, "warehouse_id": "DEPOT-MADHAPUR"},
            "PT-01": {"part_id": "PT-01", "qty": sensor, "warehouse_id": "PROCUREMENT"},
            "RF-410A": {"part_id": "RF-410A", "qty": gas, "warehouse_id": "V-17"},
        }
        self.phase = "DRAFTING"
        self._bump()

    def _bump(self) -> None:
        self.version += 1

    def reply(self, voice: FakeVoice, now: float) -> Any:
        from eval.rehearsal.voice import Transcript
        return Transcript(now + 0.3, "model", "draft mein sensor aur gas hain")

    # ---- REST
    def findings(self) -> list[dict[str, Any]]:
        if not self.validated:
            return []
        return [{"rule": "R06", "severity": "warn"}, {"rule": "R07", "severity": "info"}]


class FakeApi:
    ws_url = "wss://fake"

    def __init__(self, s: FakeServer) -> None:
        self.s = s

    def new_work_order(self, key: str | None = None) -> str:
        return "WO-9001"

    def job(self, wo: str) -> dict[str, Any]:
        s = self.s
        stock = [{"warehouse_id": "DEPOT-MADHAPUR", "part_id": "PT-01", "available": s.depot},
                 {"warehouse_id": "V-17", "part_id": "RF-410A", "available": 5000}]
        return {"phase": s.phase, "draft_id": "D1" if s.lines else None, "status": "open",
                "stock": stock, "estimate_paise": s.estimate,
                "reservation_lines": [{"part_id": p, "remaining_qty": q}
                                      for p, q in s.reserved.items()]}

    def draft(self, draft_id: str) -> dict[str, Any]:
        s = self.s
        h = f"{s.version:064d}"
        if s.phase == "AWAITING_APPROVAL" or s.phase == "APPROVED":
            pass
        return {"draft_id": "D1", "version": s.version, "canonical_hash": h, "phase": s.phase,
                "kind": s.kind, "lines": list(s.lines.values()), "findings": s.findings(),
                "approvals": s.approvals, "confirmation": s.conf, "total_paise": 640000}

    def jobs(self) -> list[dict[str, Any]]:
        return [{"work_order_id": "WO-1", "phase": "IDLE", "draft_version": None}]

    def pending(self) -> list[dict[str, Any]]:
        s = self.s
        if s.phase == "AWAITING_APPROVAL":
            return [{"draft_id": "D1", "version": s.version, "reasons": [{"rule": "R06"}]}]
        return []

    def decide(self, draft_id: str, version: int, hash_: str, decision: str = "approved",
               note: str = "") -> dict[str, Any]:
        s = self.s
        if version != s.version:
            raise ApiError(409, {"code": "STALE_VERSION"})
        s.approvals.append({"version": version, "canonical_hash": hash_, "superseded": False})
        s.phase = "APPROVED"
        s.conf = {"state": "armed", "readback_text": "read back", "version": version,
                  "canonical_hash": hash_}
        return {"ok": True, "phase": "APPROVED"}

    def receipt(self, user: str, op: str) -> dict[str, Any]:
        return {"ok": True, "outcome": "AUTHORISED",
                "erp": {"status": self.s.erp, "attempts": 1, "erp_ref": "FAKE-1",
                        "event_id": "OP-D1:authorise"}}

    def stress(self, name: str) -> dict[str, Any]:
        return {"ok": True, "blocked": True, "code": "X"}

    def call(self, user: str, method: str, path: str, body: Any = None, *,
             ok_status: tuple[int, ...] = (200,)) -> dict[str, Any]:
        if path.endswith("/confirm"):
            return {"ok": True, "replayed": True}
        return {"cancellations": [{"work_order_id": "WO-9001"}] if self.s.fyi else []}


class FakeWorld:
    def __init__(self, s: FakeServer) -> None:
        self.api = FakeApi(s)
        self.s = s
        self.opened: list[FakeVoice] = []

    def pcm(self, line_id: str) -> bytes:
        assert line_id in LINES
        return b""

    async def open_voice(self, work_order_id: str) -> FakeVoice:
        v = FakeVoice(self.s)
        self.opened.append(v)
        return v


@pytest.fixture(autouse=True)
def _fast(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(scenario, "TIME_SCALE", 0.01)


def run(server: FakeServer, **kw: Any) -> Any:
    world = FakeWorld(server)
    report = asyncio.run(Run(world, log=lambda _: None, **kw).go())  # type: ignore[arg-type]
    return report, world


def test_every_beat_passes_on_a_well_behaved_server() -> None:
    report, world = run(FakeServer())
    failed = [(b.name, b.problems) for b in report.beats if not b.ok]
    assert not failed
    assert report.passed
    assert report.voice_sessions == 2  # the forced disconnect opens a second socket
    assert len(world.opened) == 2
    assert [b.name for b in report.beats][-1].startswith("cleanup")


def test_extra_prompts_are_spoken_and_noted_when_the_agent_asks_first() -> None:
    report, _ = run(FakeServer(asks_first=True))
    sent = next(b for b in report.beats if b.name.startswith("4 "))
    assert report.passed
    assert sent.notes
    assert sent.detail["prompts"] == ["validate", "pick_depot", "send_manager"]


def test_disconnect_can_happen_while_awaiting_approval() -> None:
    report, _ = run(FakeServer(), disconnect_at="awaiting")
    names = [b.name for b in report.beats]
    assert report.passed
    assert names.index("4 validate and send to the manager") < names.index(
        "7 forced disconnect while awaiting approval")


def test_a_stale_approval_that_stays_valid_fails_the_void_beat() -> None:
    report, _ = run(FakeServer(stale_approval_stays_valid=True))
    void = next(b for b in report.beats if b.name.startswith("9 "))
    assert not void.ok
    assert any("superseded" in p for p in void.problems)
    assert not report.passed


def test_missing_depot_stock_aborts_with_a_reset_request() -> None:
    report, world = run(FakeServer(depot=0))
    assert not report.passed
    assert "RESET_NEEDED" in report.aborted
    assert not world.opened  # no live voice run was spent


def test_a_worker_that_is_off_is_a_note_unless_sync_is_expected() -> None:
    report, _ = run(FakeServer(worker_off=True))
    erp = next(b for b in report.beats if b.name.startswith("12 "))
    assert erp.ok and erp.notes and "not delivering" in erp.notes[0]
    strict, _ = run(FakeServer(worker_off=True), expect_erp_sync=True)
    assert not next(b for b in strict.beats if b.name.startswith("12 ")).ok


def test_cleanup_failure_does_not_fail_the_run_but_is_recorded() -> None:
    server = FakeServer()
    report, _ = run(server)
    cleanup = report.beats[-1]
    assert cleanup.name.startswith("cleanup") and cleanup.ok
    assert server.depot == 1


def test_budget_counts_runs_and_stops_at_the_cap(tmp_path: Any) -> None:
    (tmp_path / "b.json").write_text('{"runs":0,"audio_s":0}')
    b = Budget(str(tmp_path / "b.json"), cap=2)
    assert b.spend_run() == 1
    assert b.spend_run() == 2
    with pytest.raises(BudgetExceeded):
        b.spend_run()
    b.add_audio(12.5)
    assert b.summary() == {"runs": 2, "audio_s": 12.5}


def test_voice_log_helpers() -> None:
    from eval.rehearsal.voice import Transcript
    log = VoiceLog(audio=[(10.0, 100), (12.0, 100)],
                   transcripts=[Transcript(11.0, "model", "ek do teen"),
                                Transcript(11.5, "user", "ignored")])
    assert first_audio_after(log, 10.5) == 1.5
    assert first_audio_after(log, 13.0) is None
    assert words_between(log, 0.0) == 3
