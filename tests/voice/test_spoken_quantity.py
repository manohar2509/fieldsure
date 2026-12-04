"""A draft patch is checked against what the technician just said, but only on a clear conflict."""
from contextlib import nullcontext
from types import SimpleNamespace

import pytest

from services.core.voice.tools import SessionRuntime, _spoken_quantity_conflict


@pytest.fixture()
def rt(monkeypatch):
    monkeypatch.setattr("services.core.voice.tools.store.load_parts", lambda conn: {
        "RF-410A": SimpleNamespace(unit="g"), "PT-01": SimpleNamespace(unit="pc")})
    return SessionRuntime("T-17", "WO-4412", "VRF-02", "s1", lambda: nullcontext(None),
                          lambda conn: None)


@pytest.mark.parametrize("phrase,quantities", [
    ("VRF 05 par 3 kilo gas", {"RF-410A": 3000}),
    ("gas 2.5 kilo", {"RF-410A": 2500}),
    ("ఈ యూనిట్ కి రెండున్నర కిలోల గ్యాస్ కావాలి", {"RF-410A": 2500}),
    ("ek pressure sensor aur 3 kilo gas", {"PT-01": 1}),  # the number belongs to another part
    ("ek pressure sensor aur 3 kilo gas", {"PT-01": 1, "RF-410A": 3000}),
    ("sensor lagao", {"PT-01": 1}),  # no quantity spoken: left to the read-back
    ("", {"RF-410A": 3000}),  # nothing captured yet
    ("gas 3 kilo", {}),
])
def test_matching_or_unrelated_speech_is_not_refused(rt, phrase, quantities):
    rt.last_utterance = phrase
    assert _spoken_quantity_conflict(rt, None, quantities) is None


@pytest.mark.parametrize("phrase,quantities", [
    ("gas 2 kilo", {"RF-410A": 3000}),
    ("gas 2.5 kilo", {"RF-410A": 25000}),
    ("teen kilo gas", {"RF-410A": 300}),
])
def test_a_quantity_that_disagrees_with_the_speech_asks_for_clarification(rt, phrase, quantities):
    rt.last_utterance = phrase
    message = _spoken_quantity_conflict(rt, None, quantities)
    assert message is not None and "RF-410A" in message
