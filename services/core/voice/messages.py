"""What goes into the session reducer (events) and what comes out (actions).

Plain frozen data, no ADK and no Google imports. Every event carries `at`, the time in seconds
from a monotonic clock, stamped by whoever feeds the reducer. The reducer never reads a clock,
so timers are just `Tick` events and tests can replay any order of events.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Literal


class Mode(str, Enum):
    LISTENING = "listening"  # server-side voice detection
    PTT = "ptt"  # push to talk, activity signals sent by us


# ---- events from the Live model (translated from ADK events by the adapter) ---------------

@dataclass(frozen=True)
class ModelAudio:
    data: bytes
    at: float = 0.0


@dataclass(frozen=True)
class OutputTranscript:
    text: str
    finished: bool
    at: float = 0.0


@dataclass(frozen=True)
class InputTranscript:
    text: str
    finished: bool
    at: float = 0.0


@dataclass(frozen=True)
class VoiceActivity:
    start: bool  # True for ACTIVITY_START, False for ACTIVITY_END
    audio_offset_s: float | None = None
    at: float = 0.0


@dataclass(frozen=True)
class Interrupted:
    at: float = 0.0


@dataclass(frozen=True)
class TurnComplete:
    # "idle" or "in_progress" when the model reports it, else None (gemini-3.8-live does not)
    status: str | None = None
    at: float = 0.0


@dataclass(frozen=True)
class ToolCallRequested:
    call_id: str
    name: str
    turn: int  # the turn generation the call was made under
    at: float = 0.0


@dataclass(frozen=True)
class ToolCallFinished:
    call_id: str
    phase: str | None = None  # the phase the tool reply reported, mirrored by the reducer
    at: float = 0.0
    name: str = ""
    error_code: str | None = None
    say_aloud: str | None = None


@dataclass(frozen=True)
class GoAway:
    time_left_s: float
    at: float = 0.0


@dataclass(frozen=True)
class Usage:
    prompt_audio: int = 0
    prompt_text: int = 0
    output_audio: int = 0
    output_text: int = 0
    thoughts: int = 0
    cached: int = 0  # prompt tokens served from the context cache (part of the prompt counts)
    at: float = 0.0


@dataclass(frozen=True)
class LiveDisconnected:
    reason: str = ""
    at: float = 0.0


@dataclass(frozen=True)
class LiveReconnected:
    """A new Live session is up (after a renewal or a drop). `mode` is what it was opened in."""
    mode: Mode = Mode.LISTENING
    at: float = 0.0


# ---- events from the browser --------------------------------------------------------------

@dataclass(frozen=True)
class MicAudio:
    data: bytes
    at: float = 0.0


@dataclass(frozen=True)
class PttStart:
    at: float = 0.0


@dataclass(frozen=True)
class PttStop:
    at: float = 0.0


@dataclass(frozen=True)
class PlaybackDone:
    id: str | None = None
    at: float = 0.0


@dataclass(frozen=True)
class PlaybackFailed:
    id: str | None = None
    reason: str = "overflow"
    at: float = 0.0


@dataclass(frozen=True)
class TapConfirm:
    at: float = 0.0


@dataclass(frozen=True)
class BrowserInterrupt:
    at: float = 0.0


@dataclass(frozen=True)
class ModeSwitchRequested:
    mode: Mode
    at: float = 0.0


# ---- events from the domain (the names are those in domain/events.py) ---------------------

@dataclass(frozen=True)
class DomainSignal:
    """One domain event. `kind` is a value of `domain.events.Event`, for example "commit.done".

    `confirmation.window` with data state="opened" starts a read-back window. It carries
    `nonce` and `critical`, the strings (parts, quantities, amounts, operation) that the spoken
    read-back must contain.
    """
    kind: str
    draft_id: str | None = None
    version: int | None = None
    data: dict = field(default_factory=dict)
    at: float = 0.0


@dataclass(frozen=True)
class PhaseObserved:
    """The phase a tool reply reported. Postgres is the authority, the reducer only mirrors it."""
    phase: str
    at: float = 0.0


@dataclass(frozen=True)
class Tick:
    at: float = 0.0


Event = (
    ModelAudio | OutputTranscript | InputTranscript | VoiceActivity | Interrupted | TurnComplete
    | ToolCallRequested | ToolCallFinished | GoAway | Usage | LiveDisconnected | LiveReconnected
    | MicAudio | PttStart | PttStop | PlaybackDone | PlaybackFailed | TapConfirm | BrowserInterrupt
    | ModeSwitchRequested | DomainSignal | PhaseObserved | Tick
)


# ---- actions ------------------------------------------------------------------------------

@dataclass(frozen=True)
class SendAudio:  # microphone audio to the model
    data: bytes


@dataclass(frozen=True)
class PlayAudio:  # model audio to the browser
    data: bytes


@dataclass(frozen=True)
class FlushPlayback:  # tell the browser to drop queued audio now
    pass


@dataclass(frozen=True)
class SendActivityStart:
    pass


@dataclass(frozen=True)
class SendActivityEnd:
    pass


@dataclass(frozen=True)
class AdvanceTurn:  # the technician spoke: the executor advances the fence in Postgres
    turn: int


@dataclass(frozen=True)
class InjectText:  # a server text turn, for example "[system] approval granted for draft v7"
    text: str
    key: str  # dedupe key, one injection per key


@dataclass(frozen=True)
class BeginPlayback:
    id: str
    tap_only: bool = False


@dataclass(frozen=True)
class ArmWindow:
    nonce: str
    draft_id: str
    version: int
    deadline: float


@dataclass(frozen=True)
class CloseWindow:
    nonce: str
    reason: str


@dataclass(frozen=True)
class SubmitConfirmation:  # the executor writes the confirmation and commits
    nonce: str
    draft_id: str
    version: int
    turn: int
    source: Literal["voice", "tap", "push_to_talk"]


@dataclass(frozen=True)
class ShowTapConfirm:  # fall back to the tap button
    reason: str


@dataclass(frozen=True)
class RejectToolCall:
    call_id: str
    code: str  # an ErrorCode value
    allowed_tools: tuple[str, ...] = ()


@dataclass(frozen=True)
class RenewLive:  # open a fresh Live session, starting with a server summary
    reason: str
    mode: Mode


@dataclass(frozen=True)
class SessionControl:
    action: Literal["pause", "end"]
    reason: str | None = None


@dataclass(frozen=True)
class CloseSession:
    reason: str


@dataclass(frozen=True)
class Log:
    message: str


Action = (
    SendAudio | PlayAudio | FlushPlayback | SendActivityStart | SendActivityEnd | AdvanceTurn
    | InjectText | BeginPlayback | ArmWindow | CloseWindow | SubmitConfirmation | ShowTapConfirm
    | RejectToolCall
    | RenewLive | SessionControl | CloseSession | Log
)
