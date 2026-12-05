"""Session controls require explicit words and fresh finalized foreground speech."""
from dataclasses import replace

import pytest

from services.core.understanding.session_commands import session_command
from services.core.voice import messages as m
from services.core.voice.reducer import SESSION_COMMAND_MAX_S, VoiceState, on_event


@pytest.mark.parametrize("text, expected", [
    ("stop", "pause"), ("pause", "pause"), ("stop listening", "pause"),
    ("please stop", "pause"), ("aapu", "pause"), ("ఆపు", "pause"),
    ("रुको", "pause"), ("stop talking", "pause"),
    ("Pause listening!", "pause"), ("pause voice", "pause"),
    ("sunna band karo", "pause"), ("सुनना बंद करो।", "pause"),
    ("vinadam aapu", "pause"), ("వినడం ఆపు", "pause"),
    ("Voice pause cheyi.", "pause"),
    ("end voice session", "end"), ("end session", "end"),
    ("voice session band karo", "end"), ("वॉइस सेशन बंद करो", "end"),
    ("voice session aapey", "end"), ("వాయిస్ సెషన్ ముగించు", "end"),
])
def test_explicit_whole_localized_commands(text, expected):
    assert session_command(text) == expected


@pytest.mark.parametrize("text", [
    "end", "cancel", "cancel gas", "stop gas", "gas aapu", "stop repair", "cancel repair", "stop and cancel gas",
    "do not stop", "ఆపు వద్దు", "stop?",
    "don't pause listening", "do not end session", "session band mat karo",
    "వినడం ఆపు వద్దు", "say pause listening", "what does end session mean",
    '"pause listening"', "‘end session’", "pause listening?", "end session and cancel gas",
    "pause listening haan confirm", "haan confirm", "", "no end session",
])
def test_ambiguous_negated_quoted_or_business_words_are_not_session_controls(text):
    assert session_command(text) is None


def say(state, text, *, finished=True, at=3):
    return on_event(state, m.InputTranscript(text, finished, at))


def start(state, at=2):
    return on_event(state, m.VoiceActivity(True, at=at))[0]


@pytest.mark.parametrize("text,action", [("stop", "pause"), ("pause listening", "pause"), ("end session", "end")])
def test_fresh_final_closes_playback_and_session_then_ignores_further_inputs(text, action):
    state = start(VoiceState.start(1))
    state, actions = say(state, text)
    assert state.closed and not state.connected
    assert actions == (m.FlushPlayback(), m.SessionControl(action), m.CloseSession("voice_" + action))
    assert on_event(state, m.MicAudio(b"late", at=4)) == (state, ())
    assert on_event(state, m.GoAway(1, at=4)) == (state, ())


def test_partial_no_speech_and_delayed_transcripts_cannot_end_session():
    initial = VoiceState.start(1)
    assert not say(initial, "end session")[0].closed
    speaking = start(initial)
    assert not say(speaking, "end session", finished=False)[0].closed
    assert not say(speaking, "end session", at=2 + SESSION_COMMAND_MAX_S + .01)[0].closed
    assert not say(speaking, "end session", at=1)[0].closed


def test_earlier_burst_command_cannot_close_a_newer_turn():
    state = start(VoiceState.start(1))
    state = on_event(state, m.VoiceActivity(False, at=2.1))[0]
    state = start(state, at=3)
    state, actions = say(state, "end session", at=4)
    assert not state.closed and not any(isinstance(a, m.SessionControl) for a in actions)
    assert not say(state, "replace valve", at=4.1)[0].closed


def test_session_control_closes_armed_window_without_submitting_a_confirmation():
    from services.core.voice.reducer import Window

    window = Window("nonce", "draft", 2, ("valve",), armed=True, deadline=30)
    state = start(replace(VoiceState.start(1), window=window))
    state, actions = say(state, "pause listening")
    assert state.closed and state.window is None
    assert actions[0] == m.CloseWindow("nonce", "connection_ending")
    assert not any(isinstance(a, m.SubmitConfirmation) for a in actions)


def test_disconnect_clears_speech_proof_and_old_transcript_cannot_control_new_session():
    state = start(VoiceState.start(1))
    state = on_event(state, m.LiveDisconnected(at=2.1))[0]
    assert not say(state, "end session", at=2.2)[0].closed
    state = on_event(state, m.LiveReconnected(at=2.3))[0]
    assert not say(state, "end session", at=2.4)[0].closed
