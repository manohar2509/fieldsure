"""Current captured speech, never a model-supplied raw phrase, controls quantity verification."""
from contextlib import nullcontext
from types import SimpleNamespace

import pytest

from services.core.voice.tools import SessionRuntime, verify_quantities


@pytest.fixture()
def rt(monkeypatch):
    monkeypatch.setattr("services.core.voice.tools.store.load_parts", lambda conn: {
        "gas": SimpleNamespace(unit="g"), "sensor": SimpleNamespace(unit="pc")})
    runtime = SessionRuntime("T-17", "WO-4412", "VRF-02", "s1", lambda: nullcontext(None),
                             lambda conn: None)
    runtime.user_spoke(1)
    runtime.model_event()
    return runtime


@pytest.mark.parametrize("phrase,part,quantity", [
    ("gas rendunnara kilo, three kaadu", "gas", 2500),
    ("gas teen nahi, do kilo", "gas", 2000),
    ("gas 2.5kg", "gas", 2500), ("gas २५०० grams", "gas", 2500),
    ("sensor one piece", "sensor", 1),
])
def test_completed_current_utterance_matches_normalized_qty_and_catalogue_unit(rt, phrase, part, quantity):
    rt.capture_input(phrase, 1)
    assert verify_quantities(rt, None, {part: quantity}) is None


@pytest.mark.parametrize("phrase,quantities", [
    ("gas 2 kg", {"gas": 3000}), ("gas 2 pieces", {"gas": 2}),
    ("gas 2 kg and sensor 1 piece", {"gas": 2000}),
    ("gas 2 kg and sensor 1 piece", {"gas": 2000, "sensor": 1}),
    ("sensor", {"sensor": 1}), ("gas twenty kilos", {"gas": True}),
    ("gas 2 kg", {"gas": 2000.0}),
])
def test_ambiguity_unit_or_model_quantity_disagreement_clarifies_without_write(rt, phrase, quantities):
    rt.capture_input(phrase, 1)
    assert verify_quantities(rt, None, quantities).code.value == "CLARIFY"


def test_new_speech_clears_evidence_and_late_old_transcript_cannot_restore_it(rt):
    rt.capture_input("gas 2 kg", 1)
    rt.user_spoke(2)
    rt.model_event()
    rt.capture_input("gas 2 kg", 1)
    assert rt.completed_input is None
    assert verify_quantities(rt, None, {"gas": 2000}).code.value == "CLARIFY"
    rt.capture_input("gas 3 kg", 2)
    assert verify_quantities(rt, None, {"gas": 3000}) is None


def test_omitted_cancellation_quantity_means_all_remaining_only_without_a_spoken_number(rt):
    rt.capture_input("R410A gas cancel karo", 1)
    assert verify_quantities(rt, None, {}, ["gas"]) is None
    rt.capture_input("2 kg gas cancel karo", 1)
    assert verify_quantities(rt, None, {}, ["gas"]).code.value == "CLARIFY"
    rt.capture_input("1 piece sensor and gas cancel", 1)
    assert verify_quantities(rt, None, {"gas": 2000}, ["gas", "sensor"]).code.value == "CLARIFY"


def test_overlapping_transcript_order_is_quarantined_until_fresh_speech(rt):
    rt.user_spoke(2)
    rt.model_event()
    rt.capture_input("gas 2 kg", 1, ambiguous=True)
    rt.capture_input("gas 3 kg", 2)
    assert rt.completed_input is None
    assert verify_quantities(rt, None, {"gas": 3000}).code.value == "CLARIFY"
    rt.user_spoke(3)
    rt.model_event()
    rt.capture_input("gas 3 kg", 3)
    assert verify_quantities(rt, None, {"gas": 3000}) is None


@pytest.mark.asyncio
async def test_cancellation_wrapper_copies_both_revisions_and_server_context_without_mutating_on_clarify(rt, monkeypatch):
    from services.core.domain.results import PatchResult
    from services.core.domain.state.fences import InMemoryFences
    from services.core.domain.state.phase import Phase
    from services.core.voice.tools import make_tools

    fences = InMemoryFences()
    fences.open_session(rt.actor_id, rt.session_id)
    fences.advance_turn(rt.session_id)
    rt.make_fences = lambda conn: fences
    monkeypatch.setattr("services.core.voice.tools._phase_and_version",
                        lambda runtime, conn: (Phase.COMMITTED, 4, "server-draft"))
    requests = []

    def propose(conn, actor, job, request, fence):
        requests.append((actor, job, request))
        return PatchResult(ok=True, changed=True, draft_id="cancel", version=1,
                           canonical_hash="a" * 64, lines=[], phase="DRAFTING",
                           allowed_tools=["prepare_confirmation"])
    monkeypatch.setattr("services.core.voice.tools.tools.propose_cancellation", propose, raising=False)
    tool = {function.__name__: function for function in make_tools(rt)}["propose_cancellation"]
    rt.capture_input("gas 2 kg cancel", 1)
    refused = await tool(4, ["gas"], "OP-source", 2, quantities={"gas": 3000})
    assert refused["code"] == "CLARIFY" and not requests
    accepted = await tool(4, ["gas"], "OP-source", 2, quantities={"gas": 2000})
    assert accepted["ok"] and len(requests) == 1
    actor, job, request = requests[0]
    assert (actor, job, request.ctx.draft_id, request.ctx.session_id, request.ctx.turn_id) == (
        "T-17", "WO-4412", "server-draft", "s1", 1)
    assert (request.ctx.expected_version, request.expected_work_order_version,
            request.original_operation_id, request.quantities) == (4, 2, "OP-source", {"gas": 2000})
    stale = await tool(3, ["gas"], "OP-source", 2, quantities={"gas": 2000})
    assert stale["code"] == "STALE_VERSION" and len(requests) == 1
    fences.advance_turn(rt.session_id)
    stale_turn = await tool(4, ["gas"], "OP-source", 2, quantities={"gas": 2000})
    assert stale_turn["code"] == "STALE_TURN" and len(requests) == 1
