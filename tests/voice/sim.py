"""A tiny driver for reducer tests: feed events at chosen times, look at the actions."""
from __future__ import annotations

from dataclasses import replace

from services.core.domain.state.phase import Phase
from services.core.voice import messages as m
from services.core.voice.idle import DEFAULT_IDLE, IdlePolicy
from services.core.voice.messages import Action, Event, Mode
from services.core.voice.reducer import VoiceState, on_event


class Sim:
    def __init__(self, mode: Mode = Mode.LISTENING, phase: Phase = Phase.DRAFTING,
                 t0: float = 1000.0, idle: IdlePolicy | None = None) -> None:
        self.t = t0
        self.state = replace(VoiceState.start(t0, mode, idle or DEFAULT_IDLE), phase=phase,
                             version=3)
        self.log: list[Action] = []

    def send(self, event: Event, dt: float = 0.0) -> list[Action]:
        """Feed one event `dt` seconds after the previous one. Returns the actions it caused."""
        self.t += dt
        self.state, acts = on_event(self.state, replace(event, at=self.t))
        self.log.extend(acts)
        return list(acts)

    def run(self, *events: Event, dt: float = 0.0) -> list[Action]:
        out: list[Action] = []
        for e in events:
            out += self.send(e, dt)
        return out

    def wait(self, seconds: float) -> list[Action]:
        return self.send(m.Tick(), dt=seconds)

    def mic(self) -> list[Action]:
        """One frame of microphone audio. A live phone sends these all the time."""
        return self.send(m.MicAudio(b"\x00\x00"))

    def wait_with_mic(self, seconds: float, step: float = 1.0) -> list[Action]:
        """Wait with a microphone that keeps delivering frames (silence, but a live mic)."""
        out: list[Action] = []
        left = seconds
        while left > 0:
            out += self.mic()
            out += self.send(m.Tick(), dt=min(step, left))
            left -= step
        return out

    # ---- common sequences ---------------------------------------------------------------

    def model_speaks(self, text: str = "ok", audio: bytes = b"a") -> list[Action]:
        return self.run(m.ModelAudio(audio), m.OutputTranscript(text, finished=True))

    def model_done(self) -> list[Action]:
        return self.send(m.TurnComplete())

    def open_window(self, critical=("r410a", "3 kg"), nonce="n1", draft="D1",
                    version=3) -> list[Action]:
        return self.send(m.DomainSignal(
            "confirmation.window", draft, version,
            {"state": "opened", "nonce": nonce, "critical": list(critical)}))

    def read_back(self, text="R410A, 3 kilos, no charge", dt=0.5) -> list[Action]:
        """The model speaks the read-back, finishes, and the browser reports playback done."""
        acts = self.model_speaks(text)
        acts += self.model_done()
        acts += self.send(m.PlaybackDone(self.state.window.nonce if self.state.window else None), dt=dt)
        return acts

    def armed_window(self, **kw) -> None:
        self.open_window(**kw)
        acts = self.read_back()
        assert any(isinstance(a, m.ArmWindow) for a in acts), acts

    def user_says(self, text: str, dt: float = 0.2) -> list[Action]:
        """A whole utterance: speech starts, ends, and the transcript arrives."""
        acts = self.send(m.VoiceActivity(start=True), dt=dt)
        acts += self.send(m.VoiceActivity(start=False), dt=1.0)
        acts += self.send(m.InputTranscript(text, finished=True))
        return acts


def kinds(actions: list[Action]) -> list[type]:
    return [type(a) for a in actions]


def of(actions: list[Action], cls: type):
    return [a for a in actions if isinstance(a, cls)]
