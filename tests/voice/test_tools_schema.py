"""What the model is shown: three tools, no commit tool, no way to send context or money."""
import asyncio
import inspect
from contextlib import nullcontext

import pytest
from google.adk.tools import FunctionTool
from pydantic import ValidationError

from services.core.domain.contracts import TOOL_NAMES
from services.core.domain.state.gate import GATE
from services.core.voice.tools import LineIn, SessionRuntime, make_tools

FORBIDDEN = {
    "actor", "actor_id", "user_id", "work_order_id", "wo", "serial_no", "session_id", "turn_id",
    "turn", "draft_id", "billable", "coverage", "rate_paise", "amount_paise", "price", "total",
    "approved", "approval", "confirm", "commit",
}


def runtime() -> SessionRuntime:
    return SessionRuntime("T-17", "WO-4412", "VRF-02", "s1",
                          begin=lambda: None,  # type: ignore[arg-type,return-value]
                          make_fences=lambda c: None)  # type: ignore[arg-type,return-value]


def declarations() -> dict:
    out = {}
    for fn in make_tools(runtime()):
        decl = FunctionTool(fn)._get_declaration()
        out[fn.__name__] = decl.parameters_json_schema
    return out


def test_all_twelve_tools_exist_and_all_are_gated():
    names = {fn.__name__ for fn in make_tools(runtime())}
    assert names == set(TOOL_NAMES)
    assert names <= set(GATE)


def test_there_is_no_commit_tool_anywhere():
    assert not [n for n in TOOL_NAMES if "commit" in n]
    assert not [fn.__name__ for fn in make_tools(runtime()) if "commit" in fn.__name__]


def test_no_parameter_lets_the_model_supply_context_or_money():
    for name, schema in declarations().items():
        assert not (set(schema.get("properties", {})) & FORBIDDEN), name
        for sub in schema.get("$defs", {}).values():
            assert not (set(sub.get("properties", {})) & FORBIDDEN), name


def test_every_domain_tool_takes_expected_version():
    for name, schema in declarations().items():
        if name != "get_operation_status":
            assert "expected_version" in schema["properties"], name


def test_apply_draft_patch_requires_the_version_and_takes_only_domain_arguments():
    schema = declarations()["apply_draft_patch"]
    assert schema["required"] == ["expected_version"]
    assert set(schema["properties"]) == {
        "expected_version", "add", "remove_part_ids", "set_qty", "notes"}


def test_the_signature_matches_what_the_model_sees():
    for fn in make_tools(runtime()):
        assert not (set(inspect.signature(fn).parameters) & FORBIDDEN)


@pytest.mark.parametrize("extra", ["billable", "rate_paise", "amount_paise", "coverage"])
def test_a_line_with_a_money_field_is_refused(extra):
    with pytest.raises(ValidationError):
        LineIn.model_validate({"part_id": "PT-01", "qty": 1, extra: 1})


@pytest.mark.asyncio
async def test_opening_cannot_prepare_confirmation_without_fresh_input():
    rt = runtime()
    rt.opening_wait = True
    prepare = next(fn for fn in make_tools(rt) if fn.__name__ == "prepare_confirmation")
    # This runtime has no database: rejection must happen before any save or playback.
    reply = await prepare(expected_version=1)
    assert reply["code"] == "ILLEGAL_STATE"
    assert "Wait for fresh technician speech" in reply["message"]


@pytest.mark.asyncio
async def test_playback_setup_timeout_is_reported_to_the_voice_reducer(monkeypatch):
    from services.core.domain.results import ConfirmationReply
    from services.core.domain.state.phase import Phase
    from services.core.voice import tools as voice_tools

    rt = runtime()
    rt.begin = lambda: nullcontext(None)  # type: ignore[assignment]
    monkeypatch.setattr(voice_tools, "PLAYBACK_SETUP_TIMEOUT_S", 0.001)
    monkeypatch.setattr(
        voice_tools,
        "_phase_and_version",
        lambda *_: (Phase.APPROVED, 3, "draft-1", "authorise"),
    )
    monkeypatch.setattr(
        voice_tools.tools,
        "prepare_confirmation",
        lambda *_: ConfirmationReply(
            version=3,
            canonical_hash="a" * 64,
            readback_text="Final order",
            phase=Phase.READING_BACK.value,
            allowed_tools=[],
        ),
    )
    failures: list[str] = []

    async def failed():
        failures.append("setup timeout")

    rt.playback_barrier = lambda: asyncio.get_running_loop().create_future()
    rt.playback_setup_failed = failed
    prepare = next(fn for fn in make_tools(rt) if fn.__name__ == "prepare_confirmation")

    reply = await prepare(expected_version=3)

    assert reply["code"] == "CONFIRMATION_REQUIRED"
    assert failures == ["setup timeout"]
