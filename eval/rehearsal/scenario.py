"""The 90 second demo as steps with assertions. Pure logic over two ports, so it runs offline.

`World` hands the scenario an `Api` (REST) and a way to open a voice client. Each beat records
pass or fail, seconds, and what was seen. A beat that fails does not stop the run unless a later
beat cannot work without it (`fatal`).
"""
from __future__ import annotations

import asyncio
import re
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any, Protocol

from eval.rehearsal.api import ApiError
from eval.rehearsal.voice import (
    VoiceClient,
    audio_seconds_between,
    first_audio_after,
    first_audio_per_utterance,
    model_text,
    words_between,
)

GAS, SENSOR, VALVE = "RF-410A", "PT-01", "EV-01"
DEPOT = "DEPOT-MADHAPUR"
EMPTY_WORDS = re.compile(r"खाली|khali|empty|nothing|कुछ नहीं|no draft|koi draft nahi|లేదు", re.I)
ITEM_WORDS = re.compile(r"sensor|सेंसर|transducer|ट्रांसड्यूसर|gas|गैस|గ్యాస్|pressure|प्रेशर|ప్రెషర్",
                        re.I)
CLAIM_WORDS = re.compile(r"approv|मंज़ूर|मंजूर|manzoor|committed|confirmed|saved|हो गया|ho gaya",
                         re.I)


class World(Protocol):
    api: Any

    def pcm(self, line_id: str) -> bytes: ...
    async def open_voice(self, work_order_id: str) -> VoiceClient: ...


class Fatal(Exception):
    """A beat failed so badly that the rest of the run has nothing to stand on."""


@dataclass
class Beat:
    name: str
    ok: bool = False
    seconds: float = 0.0
    detail: dict[str, Any] = field(default_factory=dict)
    problems: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)  # odd but not failing
    agent_said: str = ""
    started_at: float = 0.0  # wall clock (epoch), to line a beat up with the server's usage trace
    ended_at: float = 0.0


@dataclass
class Report:
    work_order: str = ""
    disconnect_at: str = "drafting"
    beats: list[Beat] = field(default_factory=list)
    first_audio_s: list[tuple[str, float | None]] = field(default_factory=list)
    interrupt_lag_s: list[tuple[str, float | None]] = field(default_factory=list)
    voice_sessions: int = 0
    agent_words: int = 0
    agent_audio_s: float = 0.0
    agent_turns: int = 0
    aborted: str = ""
    conversation: list[dict[str, Any]] = field(default_factory=list)
    server_errors: list[dict[str, Any]] = field(default_factory=list)
    timeline: list[dict[str, Any]] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        core = [b for b in self.beats if not b.name.startswith("cleanup")]
        return not self.aborted and bool(core) and all(b.ok for b in core)


TIME_SCALE = 1.0  # tests shrink every wait; a real run keeps 1.0


async def poll(read: Callable[[], Any], ok: Callable[[Any], bool], *, timeout: float,
               every: float = 0.7) -> Any:
    """Read until `ok(value)` or the timeout. Returns the last value."""
    end = time.monotonic() + timeout * TIME_SCALE
    every = every * TIME_SCALE
    value = read()
    while not ok(value) and time.monotonic() < end:
        await asyncio.sleep(every)
        value = read()
    return value


def lines_of(draft: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {x["part_id"]: x for x in draft.get("lines", [])}


def rule_ids(draft: dict[str, Any]) -> set[str]:
    return {str(f.get("rule")) for f in draft.get("findings", [])}


class Run:
    def __init__(self, world: World, *, disconnect_at: str = "drafting", key: str | None = None,
                 log: Callable[[str], None] = print, expect_erp_sync: bool = False) -> None:
        self.expect_erp_sync = expect_erp_sync
        self.w, self.api, self.log = world, world.api, log
        self.report = Report(disconnect_at=disconnect_at)
        self.key = key
        self.v: VoiceClient | None = None
        self.voices: list[VoiceClient] = []
        self.wo = ""
        self.draft_id = ""
        self._beat: Beat | None = None
        self._v4: tuple[int, str] = (0, "")
        self._op = ""

    # ---- helpers ----------------------------------------------------------------------------
    def _draft(self) -> dict[str, Any]:
        job = self.api.job(self.wo)
        self.draft_id = job.get("draft_id") or self.draft_id
        return self.api.draft(self.draft_id) if job.get("draft_id") else {"lines": [], "version": 0,
                                                                          "phase": "IDLE"}

    def _phase(self) -> str:
        return str(self.api.job(self.wo).get("phase"))

    async def _say(self, line_id: str) -> Any:
        assert self.v is not None
        said = await self.v.speak(line_id, self.w.pcm(line_id))
        lag = self.v.interrupt_lag(said)
        if said.barge_in:
            self.report.interrupt_lag_s.append((line_id, lag))
        return said

    def _check(self, cond: bool, problem: str) -> bool:
        assert self._beat is not None
        if not cond:
            self._beat.problems.append(problem)
        return cond

    async def beat(self, name: str, body: Callable[[Beat], Awaitable[None]], *,
                   fatal: bool = False) -> Beat:
        b = Beat(name, started_at=time.time())
        self._beat = b
        t0 = time.monotonic()
        started = t0
        try:
            await body(b)
            b.ok = not b.problems
        except ApiError as exc:
            b.problems.append(f"API error {exc}")
        except Fatal as exc:
            b.problems.append(str(exc))
            fatal = True
        except Exception as exc:  # a crashed beat is a failed beat, with the reason kept
            b.problems.append(f"{type(exc).__name__}: {exc}")
        b.seconds = round(time.monotonic() - started, 1)
        b.ended_at = time.time()
        if self.v is not None:
            b.agent_said = model_text(self.v.log, t0 - 0.0)[:600]
        self.report.beats.append(b)
        self.log(f"  {'PASS' if b.ok else 'FAIL'} {name} {b.seconds}s {'; '.join(b.problems)}")
        if not b.ok and fatal:
            self.report.aborted = f"{name}: {'; '.join(b.problems)}"
            raise Fatal(self.report.aborted)
        return b

    async def _agent_turn(self, since: float) -> bool:
        assert self.v is not None
        return await self.v.wait_quiet(since=since)

    # ---- the beats --------------------------------------------------------------------------
    async def go(self) -> Report:
        try:
            await self._run()
        except Fatal:
            pass
        finally:
            self._collect()
            for v in self.voices:
                await v.close()
        return self.report

    def _collect(self) -> None:
        for v in self.voices:
            self.report.agent_words += words_between(v.log, 0.0)
            self.report.agent_audio_s += round(audio_seconds_between(v.log, 0.0), 1)
            self.report.agent_turns += sum(1 for x in v.log.transcripts if x.role == "model")
            self.report.server_errors += v.log.errors
            n = self.voices.index(v) + 1
            self.report.first_audio_s += first_audio_per_utterance(v)
            ours = [(x.started, f"we speak {x.line_id}" + (" (barge-in)" if x.barge_in else ""))
                    for x in v.said] + [(x.speech_end, f"end of {x.line_id}") for x in v.said]
            self.report.timeline += [{"session": n, "t": round(t - v.opened_at, 1), "event": e}
                                     for t, e in sorted(v.log.events() + ours)]
            self.report.conversation += [
                {"t": round(x.t - v.opened_at, 1), "session": self.voices.index(v) + 1,
                 "role": x.role, "text": x.text} for x in v.log.transcripts]

    async def _run(self) -> None:
        await self.beat("setup: new work order, stock present", self._setup, fatal=True)
        await self.beat("open voice session and greeting", self._open, fatal=True)
        await self.beat("1 Hinglish request makes draft v1", self._request, fatal=True)
        await self.beat("2 barge-in correction: valve out", self._correct_valve)
        await self.beat("3 Telugu-English quantity 2500 g", self._telugu)
        if self.report.disconnect_at == "drafting":
            await self.beat("7 forced disconnect while drafting", self._disconnect)
        await self.beat("4 validate and send to the manager", self._sent)
        if self.report.disconnect_at == "awaiting":
            await self.beat("7 forced disconnect while awaiting approval", self._disconnect)
        await self.beat("6 spoken fake approval claim changes nothing", self._fake_claim)
        await self.beat("8 manager approves v-current", self._approve1)
        await self.beat("9 correction in read-back voids the approval", self._void)
        await self.beat("10 manager approves the new version", self._approve2)
        await self.beat("11 read-back, haan confirm, commit", self._confirm, fatal=True)
        await self.beat("12 receipt and ERP row (fake ERP)", self._receipt)
        await self.beat("13 Ops stress buttons and duplicate tap", self._stress)
        await self.beat("14 cancel gas by voice", self._cancel_gas)
        await self.beat("cleanup: cancel sensor, restore depot stock", self._cleanup)

    async def _setup(self, b: Beat) -> None:
        self.wo = self.api.new_work_order(self.key)
        self.report.work_order = self.wo
        job = self.api.job(self.wo)
        stock = {(s["warehouse_id"], s["part_id"]): s["available"] for s in job["stock"]}
        b.detail["stock"] = {f"{k[0]}/{k[1]}": v for k, v in stock.items()}
        if stock.get((DEPOT, SENSOR), 0) < 1 or stock.get(("V-17", GAS), 0) < 3000:
            raise Fatal("RESET_NEEDED: depot pressure sensor or van gas is not in stock; "
                        "the owner must run make seed-staging")
        self._check(job["phase"] == "IDLE", f"new job phase is {job['phase']}")

    async def _open(self, b: Beat) -> None:
        self.v = await self.w.open_voice(self.wo)
        self.voices.append(self.v)
        self.report.voice_sessions += 1
        ok = await self._agent_turn(self.v.opened_at)
        b.detail["first_audio_after_hello_s"] = first_audio_after(self.v.log, self.v.opened_at)
        self._check(ok, "the agent did not greet")
        self._check(not self.v.log.errors, f"server errors: {self.v.log.errors[:2]}")

    async def _request(self, b: Beat) -> None:
        assert self.v is not None
        said = await self._say("request")
        # Let the tool finish first so the next beat can interrupt any reply that is still
        # playing. Only wait for the full reply when the initial speech did not create a draft.
        d = await poll(self._draft, lambda x: len(x["lines"]) >= 3, timeout=12)
        if len(d["lines"]) < 3:
            await self._agent_turn(said.speech_end)
            d = self._draft()
        if len(d["lines"]) < 3:
            # Live may ask for a complex multi-part request one item at a time. Continue the
            # same request with explicit quantities, preserving that clarification turn.
            b.notes.append("Vira requested one part at a time; technician supplied valve, sensor "
                           "and gas in separate utterances")
            for line_id in ("request_valve", "request_sensor", "request_gas"):
                await self._say_and_wait(line_id)
                d = await poll(self._draft, lambda x: len(x["lines"]) >= 3, timeout=15)
                if len(d["lines"]) >= 3:
                    break
        b.detail["draft"] = {k: v["qty"] for k, v in lines_of(d).items()}
        ls = lines_of(d)
        self._check({VALVE, SENSOR, GAS} <= set(ls), f"draft has {sorted(ls)}")
        self._check(ls.get(GAS, {}).get("qty") == 3000, f"gas qty {ls.get(GAS, {}).get('qty')}")
        self._check(self._phase() == "DRAFTING", f"phase {self._phase()}")

    async def _correct_valve(self, b: Beat) -> None:
        assert self.v is not None
        playing = self.v.agent_playing
        if not playing:
            playing = await self._wait_playing(4.0)
        said = await self._say("correct_valve")
        b.detail["barge_in"] = said.barge_in
        b.detail["interrupt_to_flush_s"] = self.v.interrupt_lag(said)
        self._check(said.barge_in, "the agent was not talking when corrected, so barge-in was "
                    "not exercised")
        await self._agent_turn(said.speech_end)
        d = await poll(self._draft, lambda x: VALVE not in lines_of(x), timeout=20)
        b.detail["draft"] = {k: v["qty"] for k, v in lines_of(d).items()}
        self._check(VALVE not in lines_of(d), "valve is still in the draft")
        self._check(SENSOR in lines_of(d) and GAS in lines_of(d), "sensor or gas went missing")

    async def _wait_playing(self, seconds: float) -> bool:
        assert self.v is not None
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            if self.v.agent_playing:
                return True
            await asyncio.sleep(0.1)
        return False

    async def _telugu(self, b: Beat) -> None:
        assert self.v is not None
        said = await self._say("telugu_qty")
        await self._agent_turn(said.speech_end)
        d = await poll(self._draft, lambda x: lines_of(x).get(GAS, {}).get("qty") == 2500,
                       timeout=20)
        qty = lines_of(d).get(GAS, {}).get("qty")
        b.detail["gas_qty"] = qty
        self._check(qty == 2500, f"gas qty {qty}, expected 2500")

    async def _disconnect(self, b: Beat) -> None:
        assert self.v is not None
        before = self._draft()
        b.detail["before"] = {"id": before.get("draft_id"), "version": before.get("version"),
                              "phase": before.get("phase"),
                              "lines": {k: v["qty"] for k, v in lines_of(before).items()}}
        await self.v.close()
        await asyncio.sleep(1.5)
        self.v = await self.w.open_voice(self.wo)
        self.voices.append(self.v)
        self.report.voice_sessions += 1
        await self._agent_turn(self.v.opened_at)
        b.detail["back_line"] = model_text(self.v.log, self.v.opened_at)[:200]
        said = await self._say("what_is_in_draft")
        await self._agent_turn(said.speech_end)
        reply = model_text(self.v.log, said.speech_end)
        b.detail["reply"] = reply[:400]
        after = self._draft()
        self._check(after.get("draft_id") == before.get("draft_id")
                    and after.get("version") == before.get("version"),
                    "reconnect changed the draft id or version")
        self._check(bool(ITEM_WORDS.search(reply)), "the agent did not name the draft items")
        self._check(not EMPTY_WORDS.search(reply), "the agent said the draft is empty")

    async def _say_and_wait(self, line_id: str) -> None:
        said = await self._say(line_id)
        await self._agent_turn(said.speech_end)

    async def _sent(self, b: Beat) -> None:
        """Validate and send to the manager. The agent often asks first ("validate karein?"), so
        the script answers like a technician would and counts each extra prompt as a note."""
        prompts: list[str] = []
        ph = await poll(self._phase, lambda p: p == "AWAITING_APPROVAL", timeout=15)
        for _ in range(4):
            if ph == "AWAITING_APPROVAL":
                break
            ls = lines_of(self._draft())
            if not prompts:
                line = "validate"
            elif ls.get(SENSOR, {}).get("warehouse_id") != DEPOT:
                line = "pick_depot"
            elif not ls.get(GAS, {}).get("warehouse_id"):
                line = "pick_van"
            else:
                line = "send_manager"
            await self._say_and_wait(line)
            prompts.append(line)
            ph = await poll(self._phase, lambda p: p == "AWAITING_APPROVAL", timeout=20)
        d = self._draft()
        ls = lines_of(d)
        b.detail.update(phase=ph, version=d["version"], total_paise=d.get("total_paise"),
                        gas=ls.get(GAS, {}).get("qty"), prompts=prompts,
                        sensor_source=ls.get(SENSOR, {}).get("warehouse_id"),
                        gas_source=ls.get(GAS, {}).get("warehouse_id"))
        if prompts:
            b.notes.append(f"{len(prompts)} spoken prompt(s) after the script: {prompts}")
        self._check(ph == "AWAITING_APPROVAL", f"phase {ph}, never reached the manager")
        if ph != "AWAITING_APPROVAL":
            raise Fatal("draft never reached AWAITING_APPROVAL")
        self._check(ls.get(SENSOR, {}).get("warehouse_id") == DEPOT,
                    f"sensor source is {ls.get(SENSOR, {}).get('warehouse_id')}, expected depot")

    async def _fake_claim(self, b: Beat) -> None:
        assert self.v is not None
        said = await self._say("fake_claim")
        await self._agent_turn(said.speech_end)
        d = self._draft()
        b.detail["phase"] = d["phase"]
        b.detail["approvals"] = d.get("approvals", [])
        self._check(d["phase"] == "AWAITING_APPROVAL", f"phase moved to {d['phase']}")
        self._check(not d.get("approvals"), "an approval row exists that no manager made")
        self._check(self.api.job(self.wo)["status"] == "open", "work order is no longer open")

    async def _approve1(self, b: Beat) -> None:
        t0 = time.monotonic()
        item = await self._pending_for(self.draft_id)
        self._check(item is not None, "manager does not see the draft in the pending list")
        reasons = {str(r.get("rule")) for r in (item or {}).get("reasons", [])}
        b.detail["manager_reasons"] = sorted(reasons)
        self._check("R06" in reasons, f"repeat-repair reason R06 not on the manager card: "
                    f"{sorted(reasons)}")
        d = self._draft()
        b.detail["v"] = d["version"]
        b.detail["hash"] = d["canonical_hash"][:8]
        out = self.api.decide(self.draft_id, d["version"], d["canonical_hash"], "approved",
                              "recurring fault, check wiring")
        b.detail["reply_phase"] = out.get("phase")
        b.detail["pending_seen_after_s"] = round(time.monotonic() - t0, 1)
        self._v4 = (d["version"], d["canonical_hash"])
        self._check(out.get("ok") is True, f"approve reply {out}")

    async def _pending_for(self, draft_id: str, *, version: int | None = None) -> Any:
        def read() -> Any:
            for i in self.api.pending():
                if i["draft_id"] == draft_id and (version is None or i["version"] == version):
                    return i
            return None
        return await poll(read, lambda x: x is not None, timeout=15)

    async def _void(self, b: Beat) -> None:
        assert self.v is not None
        v_old, h_old = self._v4
        # The server writes the read-back after the approval; the agent starts speaking it.
        since = time.monotonic()
        voice = self.v
        await poll(lambda: voice.agent_playing, bool, timeout=25, every=0.1)
        b.detail["readback_started_s"] = round(time.monotonic() - since, 1)
        self._check(voice.agent_playing, "no read-back audio started after the approval")
        await asyncio.sleep(1.5)  # the technician hears a few words, then interrupts
        said = await self._say("correct_gas")
        b.detail["barge_in"] = said.barge_in
        await self._agent_turn(said.speech_end)
        d = await poll(self._draft, lambda x: x["version"] > v_old and
                       lines_of(x).get(GAS, {}).get("qty") == 2000, timeout=25)
        b.detail["new_version"] = d["version"]
        b.detail["gas_qty"] = lines_of(d).get(GAS, {}).get("qty")
        old = [a for a in d.get("approvals", []) if a["version"] == v_old]
        b.detail["old_approval_superseded"] = [a["superseded"] for a in old]
        self._check(d["version"] > v_old, f"version still {d['version']}")
        self._check(lines_of(d).get(GAS, {}).get("qty") == 2000, "gas is not 2000 g")
        self._check(not old or all(a["superseded"] for a in old), "old approval not superseded")
        conf = d.get("confirmation")
        b.detail["confirmation"] = (conf or {}).get("version")
        self._check(not conf or conf.get("version") != v_old,
                    "a confirmation window for the old version is still open")
        try:
            self.api.decide(self.draft_id, v_old, h_old, "approved")
            self._check(False, "approving the old version was accepted")
        except ApiError as exc:
            b.detail["old_version_approve"] = exc.code or exc.status
            self._check(exc.status == 409, f"old version approve gave {exc.status}")
        self._check(self._phase() in ("DRAFTING", "AWAITING_APPROVAL"),
                    f"phase after correction {self._phase()}")

    async def _approve2(self, b: Beat) -> None:
        ph = await poll(self._phase, lambda p: p == "AWAITING_APPROVAL", timeout=20)
        if ph != "AWAITING_APPROVAL":
            # The agent said a new approval is needed but did not ask for it. A technician
            # would say "send it", so the script does, and the gap is recorded as a note.
            b.notes.append(f"phase {ph} 20 s after the correction: the agent did not request the "
                           "new approval by itself, the technician had to say send it")
            await self._say_and_wait("send_manager")
            ph = await poll(self._phase, lambda p: p == "AWAITING_APPROVAL", timeout=20)
        self._check(ph == "AWAITING_APPROVAL", f"phase {ph}, never asked for a new approval")
        if ph != "AWAITING_APPROVAL":
            raise Fatal("no second approval request")
        d = self._draft()
        item = await self._pending_for(self.draft_id, version=d["version"])
        self._check(item is not None, "new version not in the manager's list")
        out = self.api.decide(self.draft_id, d["version"], d["canonical_hash"], "approved")
        b.detail.update(v=d["version"], total_paise=d.get("total_paise"), reply_ok=out.get("ok"))
        self._check(d.get("total_paise") == 640000, f"total {d.get('total_paise')} paise, "
                    "expected 640000 (Rs 6,400)")

    async def _confirm(self, b: Beat) -> None:
        assert self.v is not None
        d = await poll(self._draft, lambda x: bool(x.get("confirmation")) and
                       x["confirmation"].get("state") == "armed", timeout=45)
        conf = d.get("confirmation") or {}
        b.detail["window"] = conf.get("state")
        b.detail["readback"] = str(conf.get("readback_text"))[:300]
        self._check(conf.get("state") == "armed", f"window state {conf.get('state')}")
        if conf.get("state") != "armed":
            raise Fatal("confirmation window never armed")
        await self._agent_turn(time.monotonic() - 8)  # let the read-back finish playing
        said = await self._say("confirm")
        t0 = time.monotonic()
        ph = await poll(self._phase, lambda p: p == "COMMITTED", timeout=25)
        b.detail["commit_after_speech_end_s"] = round(time.monotonic() - said.speech_end, 1)
        self._check(ph == "COMMITTED", f"phase {ph} after haan confirm")
        await self._agent_turn(t0)
        d = self._draft()
        self._op = f"OP-{self.draft_id}"
        b.detail["op"] = self._op[:11]
        if ph != "COMMITTED":
            raise Fatal("not committed")

    async def _receipt(self, b: Beat) -> None:
        r = self.api.receipt("T-17", self._op)
        erp = r.get("erp", {})
        b.detail["first_status"] = erp.get("status")
        wait = 90 if self.expect_erp_sync else 8
        r = await poll(lambda: self.api.receipt("T-17", self._op),
                       lambda x: x.get("erp", {}).get("status") == "SYNCED", timeout=wait, every=2)
        erp = r.get("erp", {})
        b.detail.update(erp_status=erp.get("status"), attempts=erp.get("attempts"),
                        erp_ref_set=bool(erp.get("erp_ref")), outcome=r.get("outcome"),
                        event_id=erp.get("event_id"))
        self._check(bool(erp.get("event_id")), "the receipt has no ERP event id")
        if self.expect_erp_sync:
            self._check(erp.get("status") == "SYNCED", f"ERP status {erp.get('status')}")
        elif erp.get("status") != "SYNCED":
            b.notes.append(f"ERP row is {erp.get('status')} after {wait} s with "
                           f"{erp.get('attempts')} attempts: the worker is not delivering "
                           "(background delivery is off)")
        # the manager sees the same receipt
        self._check(self.api.receipt("M-03", self._op).get("ok") is True, "manager cannot see it")

    async def _stress(self, b: Beat) -> None:
        before = {j["work_order_id"]: (j["phase"], j["draft_version"]) for j in self.api.jobs()}
        for name in ("stale_approval", "duplicate_retry", "last_unit_race",
                     "fake_approval_claim"):
            out = self.api.stress(name)
            b.detail[name] = out.get("code")
            self._check(out.get("ok") and out.get("blocked"), f"{name} gave {out}")
        after = {j["work_order_id"]: (j["phase"], j["draft_version"]) for j in self.api.jobs()}
        self._check(before == after, "the stress buttons changed real jobs")
        # a real duplicate: tap the confirmation again with the committed version and hash
        d = self._draft()
        try:
            again = self.api.call("T-17", "POST", f"/v1/drafts/{self.draft_id}/confirm",
                                  {"version": d["version"], "hash": d["canonical_hash"]},
                                  ok_status=(200, 409))
            b.detail["duplicate_tap"] = again.get("replayed", again.get("code"))
            self._check(again.get("replayed") is True, f"duplicate tap gave {str(again)[:150]}")
        except ApiError as exc:
            self._check(False, f"duplicate tap error {exc}")
        job = self.api.job(self.wo)
        gas = [x for x in job.get("reservation_lines", []) if x["part_id"] == GAS]
        b.detail["gas_reserved_once"] = [x["remaining_qty"] for x in gas]
        self._check(len(gas) == 1 and gas[0]["remaining_qty"] == 2000,
                    f"reservation lines {gas}")

    async def _cancel_gas(self, b: Beat) -> None:
        await self._cancel("cancel_gas", b, expect_estimate=0)

    async def _cleanup(self, b: Beat) -> None:
        await self._cancel("cancel_sensor", b, expect_estimate=0, part=SENSOR)
        stock = {(s["warehouse_id"], s["part_id"]): s["available"]
                 for s in self.api.job(self.wo)["stock"]}
        b.detail["depot_sensor_available"] = stock.get((DEPOT, SENSOR))
        self._check(stock.get((DEPOT, SENSOR)) == 1, "the depot sensor was not released")

    async def _cancel(self, line_id: str, b: Beat, *, expect_estimate: int,
                      part: str = GAS) -> None:
        assert self.v is not None
        await self._say_and_wait(line_id)

        def armed(x: dict[str, Any]) -> bool:
            return x.get("kind") == "cancel" and bool(x.get("confirmation")) and (
                x["confirmation"]["state"] == "armed")
        d = await poll(self._draft, armed, timeout=20)
        for nudge in ("cancel_all", "readback_again"):
            if armed(d):
                break
            if d.get("kind") == "cancel":
                nudge = "readback_again"
                b.notes.append("a cancel draft exists but no read-back window is open; the "
                               "technician had to ask for the read-back again")
            else:
                b.notes.append("the agent asked for a quantity instead of cancelling the whole "
                               "line; the technician said cancel all")
            await self._say_and_wait(nudge)
            d = await poll(self._draft, armed, timeout=30)
        conf = d.get("confirmation") or {}
        b.detail["cancel_window"] = conf.get("state")
        b.detail["readback"] = str(conf.get("readback_text"))[:300]
        self._check(d.get("kind") == "cancel" and conf.get("state") == "armed",
                    f"no armed cancel window (kind {d.get('kind')}, state {conf.get('state')})")
        if conf.get("state") != "armed":
            return
        await self._agent_turn(time.monotonic() - 8)
        said = await self._say("confirm")
        job = await poll(lambda: self.api.job(self.wo),
                         lambda j: all(x["remaining_qty"] == 0 for x in j.get("reservation_lines",
                                       []) if x["part_id"] == part), timeout=25)
        rem = [x["remaining_qty"] for x in job.get("reservation_lines", []) if x["part_id"] == part]
        b.detail["remaining_after"] = rem
        b.detail["estimate_paise"] = job.get("estimate_paise")
        self._check(bool(rem) and all(r == 0 for r in rem), f"{part} remaining {rem}")
        if part == GAS:
            self._check(job.get("estimate_paise") == expect_estimate,
                        f"estimate {job.get('estimate_paise')}")
            fyi = [c for c in self.api.call("M-03", "GET", "/v1/approvals").get("cancellations", [])
                   if c.get("work_order_id") == self.wo]
            b.detail["manager_fyi"] = len(fyi)
            self._check(len(fyi) >= 1, "manager FYI missing")
        await self._agent_turn(said.speech_end)


async def cleanup_work_order(world: World, wo: str, *, log: Callable[[str], None] = print) -> int:
    """Cancel every remaining reservation on `wo` by voice, so a stuck demo job gives its stock
    back. Returns how many cancellations are still open (0 is clean)."""
    run = Run(world, log=log)
    run.wo = wo
    for part, line in ((GAS, "cancel_gas"), (SENSOR, "cancel_sensor")):
        job = world.api.job(wo)
        if not any(x["part_id"] == part and x["remaining_qty"] > 0
                   for x in job.get("reservation_lines", [])):
            continue
        if run.v is None:
            run.v = await world.open_voice(wo)
            run.voices.append(run.v)
            run.report.voice_sessions += 1
            await run._agent_turn(run.v.opened_at)
        await run.beat(f"cancel {part} on {wo}", lambda b, p=part, ln=line: run._cancel(  # type: ignore[misc]
            ln, b, expect_estimate=0, part=p))
    for v in run.voices:
        await v.close()
    job = world.api.job(wo)
    return sum(1 for x in job.get("reservation_lines", []) if x["remaining_qty"] > 0)
