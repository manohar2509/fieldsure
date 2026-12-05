"""Offline size of everything Core puts into the Live context, without calling Gemini.

    FIELDSURE_TEST_PG_ADMIN_URL=postgresql+psycopg://USER@HOST:PORT/postgres \
        python -m eval.context_diet [--json]

It creates and drops its own throwaway database, replays the tool sequence of the rehearsal
scenario (resolve three parts, patch, validate, choose a source, approval, read-back, commit,
cancel) through the real voice tool functions, and prints the size of each reply, of the system
prompt, of the tool schemas and of the first turn of a new session. Tokens are estimated as
characters divided by 4: the measured prompt (2,977 characters) was billed as 744 tokens.
The estimate ranks things and shows a change; the real saving is measured with the usage log.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import uuid
from typing import Any

from google.adk.tools import FunctionTool
from sqlalchemy import create_engine, select, text

from services.core.db import seed
from services.core.db.engine import migrate
from services.core.db.repo import sessions, store
from services.core.db.repo.sessions import PgFences
from services.core.db.tables import confirmations
from services.core.domain.contracts import ToolError
from services.core.domain.results import ApprovalDecisionRequest, ConfirmRequest
from services.core.voice.model_reply import compact
from services.core.voice.prompt import INSTRUCTION
from services.core.voice.tools import LeanFunctionTool, LineIn, SessionRuntime, make_tools
from services.core.workflows import approvals, commit, confirmation

CHARS_PER_TOKEN = 4


def est_tokens(text_: str) -> int:
    return round(len(text_) / CHARS_PER_TOKEN)


def size(reply: Any) -> tuple[int, int]:
    body = json.dumps(reply, separators=(",", ":"), ensure_ascii=False)
    return len(body), est_tokens(body)


def schema_sizes(lean: bool = True) -> dict[str, int]:
    rt = SessionRuntime("T-17", "WO-4412", "VRF-02", "s1", begin=lambda: None,  # type: ignore
                        make_fences=lambda c: None)  # type: ignore
    out = {}
    for fn in make_tools(rt):
        decl = (LeanFunctionTool if lean else FunctionTool)(fn)._get_declaration()
        assert decl is not None
        body = json.dumps(decl.model_dump(exclude_none=True, mode="json"), separators=(",", ":"))
        out[fn.__name__] = len(body)
    return out


async def scenario(engine: Any, old_flow: bool = False) -> list[dict[str, Any]]:
    """Replies in the order the model sees them. `beat` is the rehearsal beat they belong to."""
    with engine.begin() as conn:
        seed.reset(conn)
        sessions.open_session(conn, "T-17", "s1")
    rt = SessionRuntime("T-17", "WO-4412", "VRF-02", "s1", engine.begin, PgFences)
    by = {fn.__name__: fn for fn in make_tools(rt)}
    log: list[dict[str, Any]] = []
    shown: dict[str, Any] = {"allowed": None}

    async def call(beat: str, name: str, **kw: Any) -> dict[str, Any]:
        reply = await by[name](**kw)
        chars, tokens = size(reply)
        seen = compact(reply, shown["allowed"])
        if reply.get("allowed_tools"):
            shown["allowed"] = list(reply["allowed_tools"])
        m_chars, m_tokens = size(seen)
        log.append({"beat": beat, "tool": name, "full_chars": chars, "full_tokens": tokens,
                    "chars": m_chars, "tokens": m_tokens, "reply": seen})
        return reply

    if old_flow:
        await call("1 request", "get_job_context")
        for spoken in ("expansion valve", "pressure sensor", "R410A gas"):
            await call("1 request", "resolve_part", spoken_name=spoken, expected_version=0)
    else:
        await call("1 request", "resolve_part", spoken_name="expansion valve",
                   expected_version=0, also=["pressure sensor", "R410A gas"])
    v1 = await call("1 request", "apply_draft_patch", expected_version=0, add=[
        LineIn(part_id="EV-01", qty=1, warehouse_id="PROCUREMENT"),
        LineIn(part_id="PT-01", qty=1, warehouse_id="DEPOT-MADHAPUR"),
        LineIn(part_id="RF-410A", qty=2000, warehouse_id="V-17")])
    ver = v1["version"]
    val = v1
    if old_flow:
        val = await call("1 request", "validate_draft", expected_version=ver)
    chosen = await call("1 request", "choose_option", expected_version=ver,
                        part_id="RF-410A", warehouse_id="V-17")
    ver = chosen.get("version", ver)
    v2 = await call("2 correction", "apply_draft_patch", expected_version=ver,
                    remove_part_ids=["EV-01"])
    ver = v2["version"]
    if old_flow:
        await call("2 correction", "validate_draft", expected_version=ver)
    ra = await call("4 approval", "request_approval", expected_version=ver)
    assert ra.get("ok"), (ra, val)
    with engine.begin() as conn:
        cur = store.current_draft(conn, "WO-4412")
        assert cur is not None
        draft_id, draft_version = cur.id, cur.state.version
        dec = approvals.decide(conn, "M-03", draft_id, ApprovalDecisionRequest(
            version=draft_version, hash=cur.state.canonical_hash, decision="approved"))
        assert not isinstance(dec, ToolError), dec
    if old_flow:
        await call("11 read-back", "get_operation_status")
    prep = await call("11 read-back", "prepare_confirmation", expected_version=ver)
    with engine.begin() as conn:
        win = conn.execute(select(confirmations).where(
            confirmations.c.draft_id == draft_id,
            confirmations.c.closed.is_(False))).mappings().one()
        assert confirmation.arm_window(conn, "T-17", win["nonce"], 0, PgFences(conn))["ok"]
        turn = sessions.advance_turn(conn, "s1")
    receipt = commit.confirm_and_commit(engine.begin, "T-17", ConfirmRequest(
        draft_id=draft_id, version=draft_version, nonce=win["nonce"],
        channel="voice", session_id="s1", turn=turn))
    assert not isinstance(receipt, ToolError), receipt
    rt.turn = rt.response_turn = turn
    rt.response_open = True
    await call("14 cancel", "get_job_context")
    await call("14 cancel", "resolve_part", spoken_name="gas", expected_version=ver)
    rt.last_utterance = "dedh kilo"
    await call("14 cancel", "propose_cancellation", expected_version=ver,
               original_operation_id=receipt.receipt.operation_id, expected_work_order_version=2,
               part_ids=["RF-410A"], quantities={"RF-410A": 1500})
    log.append({"beat": "11 read-back", "tool": "(read-back text)", "tokens": est_tokens(
        prep.get("readback_text", "")), "chars": len(prep.get("readback_text", "")),
                "full_tokens": est_tokens(prep.get("readback_text", ""))})
    return log


def report(log: list[dict[str, Any]]) -> dict[str, Any]:
    sch = schema_sizes()
    plain = schema_sizes(lean=False)
    return {
        "schema_chars_plain": plain,
        "prompt_chars": len(INSTRUCTION), "prompt_tokens": est_tokens(INSTRUCTION),
        "schema_chars": sch, "schema_tokens": est_tokens("x" * sum(sch.values())),
        "replies": [{k: v for k, v in e.items() if k != "reply"} for e in log],
        "reply_tokens_total": sum(e["tokens"] for e in log if e["tool"] != "(read-back text)"),
        "reply_tokens_full_total": sum(
            e["full_tokens"] for e in log if e["tool"] != "(read-back text)"),
    }


def rebill_weights(path: str) -> dict[str, dict[str, int]]:
    """From a usage trace: per tool, how many calls and how many later model turns re-billed
    each call's reply (usage events after the call in the same Live session)."""
    out: dict[str, dict[str, int]] = {}
    with open(path) as fh:
        for line in fh:
            if not line.startswith("fieldsure.usage "):
                continue
            for session in json.loads(line.split(" ", 1)[1])["sessions"]:
                rows = session.get("trace", [])
                for i, row in enumerate(rows):
                    if row["k"] != "tool":
                        continue
                    later = sum(1 for r in rows[i + 1:] if r["k"] == "usage")
                    e = out.setdefault(row["name"], {"calls": 0, "rebilled_turns": 0})
                    e["calls"] += 1
                    e["rebilled_turns"] += later
    return out


def main(argv: list[str]) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--json", action="store_true")
    p.add_argument("--old-flow", action="store_true",
                   help="replay the call sequence of the baseline (one call per step)")
    p.add_argument("--trace", help="Core log with fieldsure.usage trace lines")
    p.add_argument("--show", help="print the full reply of the first call to this tool")
    a = p.parse_args(argv)
    admin_url = os.environ["FIELDSURE_TEST_PG_ADMIN_URL"]
    name = "ctxdiet_" + uuid.uuid4().hex[:8]
    admin = create_engine(admin_url, isolation_level="AUTOCOMMIT")
    with admin.connect() as c:
        c.execute(text(f'CREATE DATABASE "{name}"'))
    url = admin_url.rsplit("/", 1)[0] + "/" + name
    try:
        migrate(url)
        engine = create_engine(url)
        log = asyncio.run(scenario(engine, a.old_flow))
        engine.dispose()
    finally:
        with admin.connect() as c:
            c.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
    if a.show:
        print(json.dumps(next(e["reply"] for e in log if e["tool"] == a.show), indent=1))
        return 0
    rep = report(log)
    if a.json:
        print(json.dumps(rep, indent=1))
        return 0
    print(f"prompt: {rep['prompt_chars']} chars, about {rep['prompt_tokens']} tokens")
    print(f"tool schemas: {sum(rep['schema_chars'].values())} chars, about "
          f"{rep['schema_tokens']} tokens (without LeanFunctionTool: "
          f"{sum(rep['schema_chars_plain'].values())} chars)")
    for n, c in sorted(rep["schema_chars"].items(), key=lambda kv: -kv[1]):
        print(f"  {n}: {c} chars")
    print("| Beat | Tool | full tokens | model sees (tokens) |\n|---|---|---|---|")
    for e in sorted(rep["replies"], key=lambda e: -e["tokens"]):
        print(f"| {e['beat']} | {e['tool']} | {e['full_tokens']} | {e['tokens']} |")
    print(f"tool calls in one pass: {sum(1 for e in rep['replies'] if e['tool'][0] != '(')}")
    print(f"total reply tokens in one pass: full {rep['reply_tokens_full_total']}, "
          f"model sees {rep['reply_tokens_total']}")
    if a.trace:
        per_tool: dict[str, list[int]] = {}
        for e in rep["replies"]:
            per_tool.setdefault(e["tool"], []).append(e["tokens"])
        print("\n| Tool | calls | mean reply tokens | later turns re-billing its replies "
              "| tokens billed because of its replies |\n|---|---|---|---|---|")
        rows = []
        for name, w in rebill_weights(a.trace).items():
            mean = sum(per_tool.get(name, [0])) / len(per_tool.get(name, [0]))
            rows.append((mean * w["rebilled_turns"] / w["calls"] * w["calls"], name, w, mean))
        for billed, name, w, mean in sorted(rows, reverse=True):
            print(f"| {name} | {w['calls']} | {mean:.0f} | {w['rebilled_turns']} | {billed:,.0f} |")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
