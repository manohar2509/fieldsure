"""A listed fitted part must resolve and patch on the same job, including after a reconnect."""
from contextlib import nullcontext

import pytest
from sqlalchemy import select

from services.core.db import seed_dashboard
from services.core.db.repo import sessions, store
from services.core.db.repo.sessions import PgFences
from services.core.db.tables import equipment
from services.core.domain.rules.parts import match_part
from services.core.voice.model_reply import compact
from services.core.voice.tools import LineIn, SessionRuntime, make_tools, scope_job_context

pytestmark = [pytest.mark.integrity, pytest.mark.asyncio]


@pytest.fixture()
def rt(conn):
    seed_dashboard.load(conn)  # Adds the other assets' parts that caused the live false list.
    sessions.open_session(conn, "T-17", "parts-1")
    return SessionRuntime("T-17", "WO-4420", "VRF-05", "parts-1",
                          lambda: nullcontext(conn), PgFences)


def functions(rt):
    return {fn.__name__: fn for fn in make_tools(rt)}


async def test_every_asset_catalogue_name_round_trips_without_cross_asset_leakage(conn, rt):
    parts, aliases = store.load_parts(conn), store.load_aliases(conn)
    for serial in conn.execute(select(equipment.c.serial_no)).scalars():
        context = {"stock": [r.model_dump() for r in store.stock_lines(conn)]}
        scope_job_context(conn, serial, context)
        fitted = store.fitted_parts(conn, serial)
        assert {p["part_id"] for p in context["fitted_parts"]} == fitted
        for offered in context["fitted_parts"]:
            found = match_part(offered["name"], parts, aliases, fitted)
            assert found.status == "resolved" and found.candidates[0].part_id == offered["part_id"]
        for pid in parts.keys() - fitted:
            assert match_part(pid, parts, aliases, fitted).status == "unknown"


async def test_only_fitted_parts_are_offered_and_every_offered_name_resolves(rt):
    tools = functions(rt)
    context = await tools["get_job_context"]()
    fitted = {p["part_id"] for p in context["fitted_parts"]}
    assert fitted == {"PT-S", "PT-D", "RF-410A"}
    for key in ("stock", "coverage"):
        assert all(row["part_id"] in fitted for row in context[key])
    shown = compact(context, None)
    assert shown["fitted_parts"] == context["fitted_parts"]
    for offered in shown["fitted_parts"]:
        result = await tools["resolve_part"](offered["name"])
        assert result["status"] == "resolved", (offered, result)
        assert result["candidates"][0]["part_id"] == offered["part_id"]
    assert "Filter drier" not in str(shown) and "Fan motor" not in str(shown)


async def test_wrong_part_recovery_generic_sensor_choice_and_patch_use_one_registry(conn, rt):
    tools = functions(rt)
    for name in ("expansion valve", "Filter drier", "Compressor contactor", "Fan motor"):
        refused = await tools["resolve_part"](name)
        assert refused["status"] == "unknown" and not refused["candidates"]
        assert {p["part_id"] for p in refused["fitted_parts"]} == {"PT-S", "PT-D", "RF-410A"}
        assert store.current_draft(conn, "WO-4420") is None

    ambiguous = await tools["resolve_part"]("pressure transducer")
    assert ambiguous["status"] == "ambiguous"
    assert {p["part_id"] for p in ambiguous["candidates"]} == {"PT-S", "PT-D"}
    chosen = next(p for p in ambiguous["candidates"] if p["part_id"] == "PT-S")
    resolved = await tools["resolve_part"](chosen["name"])
    assert resolved["status"] == "resolved"
    rt.last_utterance = "one suction sensor"
    draft = await tools["apply_draft_patch"](0, add=[
        LineIn(part_id=resolved["candidates"][0]["part_id"], qty=1, warehouse_id="PROCUREMENT")])
    assert draft["ok"] and draft["lines"][0]["part_id"] == "PT-S"
    checked = await tools["validate_draft"](draft["version"])
    assert not any(f["rule"] == "R02" for f in checked["findings"])

    # Reconnect: retain the actual IDs and sources for edits, not just display names.
    sessions.open_session(conn, "T-17", "parts-2")
    rt.session_id = "parts-2"
    context = await functions(rt)["get_job_context"]()
    line = compact(context, None)["draft"]["lines"][0]
    assert line["part_id"] == "PT-S" and line["warehouse_id"] == "PROCUREMENT"
    rt.last_utterance = "two suction sensors"
    revised = await functions(rt)["apply_draft_patch"](
        draft["version"], set_qty={line["part_id"]: 2})
    assert revised["ok"] and revised["version"] == draft["version"] + 1


async def test_explicit_nonfitted_sensor_id_cannot_be_patched(conn, rt):
    tools = functions(rt)
    result = await tools["resolve_part"]("PT-01")
    assert result["status"] == "unknown"
    rejected = await tools["apply_draft_patch"](0, add=[LineIn(part_id="PT-01", qty=1)])
    assert rejected["code"] == "UNKNOWN_PART"
    assert store.current_draft(conn, "WO-4420") is None
