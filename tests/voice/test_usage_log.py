"""Usage accounting: sums per Live session, one record per socket, no transcript text."""
from __future__ import annotations

import json

import pytest

from services.core.voice import messages as m
from services.core.voice.usage_log import LogSink, UsageTally


class ListSink:
    def __init__(self) -> None:
        self.records: list[dict[str, object]] = []

    def write(self, record: dict[str, object]) -> None:
        self.records.append(record)


def _tally(times: list[float]):
    sink = ListSink()
    it = iter(times)
    return UsageTally("WO-1", lambda: next(it), sink), sink


def test_sums_and_last_per_session() -> None:
    tally, sink = _tally([10.0, 70.5])
    tally.open("s1")
    tally.observe(m.Usage(prompt_audio=100, output_audio=40, thoughts=5))
    tally.observe(m.Usage(prompt_audio=160, output_audio=90, thoughts=7))
    tally.observe(m.ToolCallRequested("c1", "validate_draft", 1))
    tally.observe(m.TurnComplete())
    tally.close()
    (record,) = sink.records
    (session,) = record["sessions"]  # type: ignore[misc]
    assert record["work_order_id"] == "WO-1"
    assert session["seconds"] == 60.5
    assert session["tokens_summed"]["prompt_audio"] == 260
    assert session["tokens_last_event"]["prompt_audio"] == 160
    assert (session["usage_events"], session["tool_calls"], session["agent_turns"]) == (2, 1, 1)


def test_a_new_live_session_is_counted_apart() -> None:
    tally, sink = _tally([0.0, 30.0, 30.0, 45.0])
    tally.open("s1")
    tally.observe(m.Usage(prompt_text=10))
    tally.open("s2")
    tally.observe(m.Usage(prompt_text=4))
    tally.close()
    ids = [s["session_id"] for s in sink.records[0]["sessions"]]  # type: ignore[index]
    assert ids == ["s1", "s2"]
    assert [s["tokens_summed"]["prompt_text"] for s in sink.records[0]["sessions"]] == [10, 4]  # type: ignore[index]


def test_close_twice_writes_once_and_events_before_open_are_ignored() -> None:
    tally, sink = _tally([1.0, 2.0])
    tally.observe(m.Usage(prompt_audio=5))
    tally.open("s1")
    tally.close()
    tally.close()
    assert len(sink.records) == 1
    assert sink.records[0]["sessions"][0]["tokens_summed"]["prompt_audio"] == 0  # type: ignore[index]


def test_log_sink_writes_one_json_line_without_text(caplog) -> None:
    import logging
    with caplog.at_level(logging.INFO, logger="fieldsure.usage"):
        LogSink().write({"event": "voice_usage", "work_order_id": "WO-9", "sessions": []})
    assert json.loads(caplog.records[0].message)["work_order_id"] == "WO-9"


@pytest.mark.asyncio
async def test_gateway_writes_one_usage_record_when_it_stops() -> None:
    from tests.voice.test_gateway import Rig, settle
    sink = ListSink()
    async with Rig() as rig:
        rig.gw.usage._sink = sink  # the production default is the log sink
        await rig.model(m.Usage(prompt_audio=50, output_audio=20), m.TurnComplete())
        await rig.gw.stop()
        await settle()
    (record,) = sink.records
    assert record["work_order_id"] == "WO-4412"
    assert record["sessions"][0]["tokens_summed"]["output_audio"] == 20  # type: ignore[index]


def test_trace_rows_carry_counts_and_tool_names_only() -> None:
    sink = ListSink()
    tally = UsageTally("WO-1", iter([0.0, 5.0]).__next__, sink, trace=True, wall=lambda: 1000.0)
    tally.open("s1")
    tally.observe(m.Usage(prompt_text=7, cached=3))
    tally.observe(m.ToolCallRequested("c1", "validate_draft", 1))
    tally.observe(m.TurnComplete())
    tally.observe(m.InputTranscript("secret words", finished=True))
    tally.close()
    trace = sink.records[0]["sessions"][0]["trace"]  # type: ignore[index]
    assert [r["k"] for r in trace] == ["usage", "tool", "turn"]
    assert trace[0]["cached"] == 3 and trace[1]["name"] == "validate_draft"
    assert "secret" not in json.dumps(sink.records)


def test_trace_is_off_by_default() -> None:
    tally, sink = _tally([0.0, 1.0])
    tally.open("s1")
    tally.observe(m.Usage(prompt_text=1))
    tally.close()
    assert "trace" not in sink.records[0]["sessions"][0]  # type: ignore[index]
