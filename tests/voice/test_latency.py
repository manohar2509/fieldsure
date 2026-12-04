"""Response latency: end of speech to first model audio, once per turn."""
from __future__ import annotations

import pytest

from services.core.voice import messages as m
from services.core.voice.latency import LatencyMeter
from tests.voice.test_gateway import Rig, settle

pytestmark = pytest.mark.asyncio


def test_listening_turn_measures_from_speech_end_to_first_audio():
    meter = LatencyMeter()
    assert meter.observe(m.VoiceActivity(start=True, at=10.0)) is None
    assert meter.observe(m.VoiceActivity(start=False, at=11.0)) is None
    assert meter.observe(m.ModelAudio(b"a", at=12.8)) == 1800


def test_push_to_talk_turn_measures_from_release():
    meter = LatencyMeter()
    meter.observe(m.PttStart(at=1.0))
    meter.observe(m.PttStop(at=3.0))
    assert meter.observe(m.ModelAudio(b"a", at=3.5)) == 500


def test_only_the_first_audio_of_a_turn_counts():
    meter = LatencyMeter()
    meter.observe(m.PttStop(at=3.0))
    assert meter.observe(m.ModelAudio(b"a", at=3.5)) == 500
    assert meter.observe(m.ModelAudio(b"b", at=3.6)) is None


def test_audio_without_a_spoken_turn_is_not_a_sample():
    assert LatencyMeter().observe(m.ModelAudio(b"a", at=5.0)) is None


@pytest.mark.parametrize("cut", [m.Interrupted(at=4.0), m.BrowserInterrupt(at=4.0),
                                 m.PttStart(at=4.0), m.VoiceActivity(start=True, at=4.0)])
def test_a_turn_the_technician_cut_short_is_dropped(cut):
    meter = LatencyMeter()
    meter.observe(m.PttStop(at=3.0))
    meter.observe(cut)
    assert meter.observe(m.ModelAudio(b"a", at=5.0)) is None


async def test_gateway_reports_one_sample_per_turn():
    async with Rig() as rig:
        await rig.model(m.VoiceActivity(start=True))
        rig.clock.now += 0.4
        await rig.model(m.VoiceActivity(start=False))
        rig.clock.now += 1.5
        await rig.model(m.ModelAudio(b"a"), m.ModelAudio(b"b"))
        await settle()
        assert rig.ports.latencies == [1500]


async def test_gateway_reports_nothing_when_the_agent_speaks_first():
    async with Rig() as rig:
        await rig.model(m.ModelAudio(b"hello"))
        assert rig.ports.latencies == []
