"""Budgeted local-branch Vertex acceptance, isolated Postgres, synthetic speech only.

Run with --budget-file pointing at the owner's existing ledger and --cap at the
explicitly approved total. No deployment, business commit, ERP or physical mic.
"""
from __future__ import annotations

import argparse
import asyncio
import dataclasses
import json
import logging
import os
import subprocess
import tempfile
import uuid
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import create_engine, select, update

from eval.rehearsal.budget import Budget
from eval.rehearsal.speech import LINES, chunks, seconds, synth
from services.core.db import seed
from services.core.db.engine import migrate
from services.core.db.repo import conversations, sessions
from services.core.db.tables import drafts, operations, voice_conversations
from services.core.voice import messages as m
from services.core.voice.conversation import PersistentAdkAdapter
from services.core.voice.language import language_instruction
from services.core.voice.messages import Mode
from services.core.voice.platform.gcp.live import make_live_model
from services.core.voice.prompt import INSTRUCTION
from services.core.voice.session_store import session_namespace
from services.core.voice.tools import LineIn, SessionRuntime, make_tools


def utc():
    return datetime.now(UTC).isoformat()


async def run(args, report):
    budget = Budget(args.budget_file, args.cap)
    report.update(start=utc(), before=budget.summary(), attempts=[], cases=[])
    if report["before"]["runs"] != args.expected_used:
        raise RuntimeError("Ledger changed: a new run plan is required")
    audio_sent = 0.0

    def reserve(resumed):
        number = budget.spend_run()
        report["attempts"].append({"number": number, "supplied_handle": resumed, "at": utc()})
        Path(args.out).write_text(json.dumps(report, indent=2))
        print(f"Reserved provider attempt {number}; handle supplied={resumed}", flush=True)

    admin_url = os.environ.get("FIELDSURE_TEST_PG_ADMIN_URL", "")
    if not admin_url:
        raise RuntimeError("Set the local Postgres admin URL")
    suffix = uuid.uuid4().hex[:10]
    names = ["fs_accept_" + suffix, "adk_accept_" + suffix]
    admin = create_engine(admin_url, isolation_level="AUTOCOMMIT")
    engine = None
    opened = []
    old_env = {key: os.environ.get(key) for key in (
        "DATABASE_URL", "FIELDSURE_ADK_DATABASE_URL", "FIELDSURE_AGENT_ENGINE_ID")}
    try:
        with admin.connect() as db:
            for name in names:
                db.exec_driver_sql(f'CREATE DATABASE "{name}"')
        base = admin_url.rsplit("/", 1)[0]
        os.environ["DATABASE_URL"] = base + "/" + names[0]
        os.environ["FIELDSURE_ADK_DATABASE_URL"] = base + "/" + names[1]
        os.environ.pop("FIELDSURE_AGENT_ENGINE_ID", None)
        migrate(os.environ["DATABASE_URL"])
        engine = create_engine(os.environ["DATABASE_URL"])
        namespace = session_namespace()
        with engine.begin() as db:
            seed.reset(db)
            sessions.open_session(db, "T-17", "live-1")
            identity = conversations.bind(db, actor_id="T-17", work_order_id="WO-4412",
                                          session_id="live-1", namespace=namespace)
        runtime = SessionRuntime("T-17", "WO-4412", "VRF-02", "live-1", engine.begin,
                                 sessions.PgFences, conversation_id=identity)
        tools = {tool.__name__: tool for tool in make_tools(runtime)}
        assert (await tools["apply_draft_patch"](0, add=[
            LineIn(part_id="RF-410A", qty=500, warehouse_id="V-17")]))["ok"]
        runtime.opening_wait = True
        model = make_live_model(args.model, before_connect=reserve)
        report.update(logical_conversation_id=identity, model=args.model,
                      project=os.environ.get("GOOGLE_CLOUD_PROJECT", "vaani-field-copilot-2026"),
                      location=os.environ.get("GOOGLE_CLOUD_LOCATION", "asia-south1"),
                      actor="T-17", job="WO-4412", source=subprocess.check_output(
                          ["git", "rev-parse", "HEAD"], text=True).strip())

        def snapshot():
            with engine.begin() as db:
                value = conversations.checkpoint(db, identity, runtime.session_id)
                return {key: value[key] for key in ("adk_session_id", "generation", "drained")
                        } | {"has_handle": bool(value["provider_handle"])}

        def bind(number, clean=True):
            with engine.begin() as db:
                if clean:
                    sessions.close_session(db, runtime.session_id)
                    conversations.release(db, runtime.session_id)
                session_id = f"live-{number}"
                sessions.open_session(db, "T-17", session_id)
                assert conversations.bind(db, actor_id="T-17", work_order_id="WO-4412",
                                          session_id=session_id, namespace=namespace) == identity
            runtime.session_id = session_id
            runtime.opening_wait = True

        async def open_case(name, mode=Mode.LISTENING, speech=False):
            nonlocal audio_sent
            case = {"name": name, "start": utc(), "before": snapshot(), "events": []}
            report["cases"].append(case)
            adapter = PersistentAdkAdapter(runtime, model, INSTRUCTION)
            connection = await adapter.open(user_id="T-17", session_id=runtime.session_id,
                mode=mode, first_turn=(language_instruction(runtime.profile_language)
                    + "[server checkpoint] Current job WO-4412 has draft version "
                    "1, R410A refrigerant gas 500 grams from V-17. Say the current drafting "
                    "status briefly in English and wait. No validation or mutation."))
            done = asyncio.Event()
            finished_output = False

            async def consume():
                nonlocal finished_output
                async for event in connection.events():
                    if isinstance(event, m.ModelAudio):
                        case["output_audio_bytes"] = (
                            case.get("output_audio_bytes", 0) + len(event.data))
                    elif isinstance(event, (m.InputTranscript, m.OutputTranscript, m.Usage,
                                            m.ToolCallFinished, m.LiveDisconnected)):
                        case["events"].append({"type": type(event).__name__,
                                               **dataclasses.asdict(event)})
                    if isinstance(event, m.OutputTranscript) and event.finished:
                        finished_output = True
                    if isinstance(event, m.TurnComplete) and finished_output:
                        done.set()
                        finished_output = False
            task = asyncio.create_task(consume())
            opened.append((connection, task))
            await connection.wait_ready()
            case["ready"] = True
            await asyncio.wait_for(done.wait(), 35)
            if speech:
                done.clear()
                pcm = await asyncio.to_thread(synth, LINES["what_is_in_draft"],
                                              tempfile.gettempdir() + "/fs-live-clips")
                duration = seconds(pcm)
                if audio_sent + duration + 2 > 120:
                    raise RuntimeError("Audio allowance exhausted")
                # Charge the entire clip before sending; conservative if interrupted.
                budget.add_audio(duration + 2)
                audio_sent += duration + 2
                runtime.capture_seen = True
                runtime.opening_wait = False
                for chunk in chunks(pcm):
                    await connection.send_audio(chunk)
                    await asyncio.sleep(0.1)
                for _ in range(20):
                    await connection.send_audio(bytes(3200))
                    await asyncio.sleep(0.1)
                await asyncio.wait_for(done.wait(), 35)
            case["after"] = snapshot()
            case["adapter_resumed"] = connection.resumed
            case["end"] = utc()
            print(f"Completed {name}: {case['after']}", flush=True)
            return connection, task, case

        async def close(pair):
            connection, task = pair[:2]
            await connection.close()
            await asyncio.wait_for(task, 5)
            opened.remove((connection, task))

        first = await open_case("fresh", speech=True)
        await close(first)
        report["clean_checkpoint"] = snapshot()
        assert report["clean_checkpoint"]["drained"]
        assert report["clean_checkpoint"]["has_handle"]
        bind(2)
        resumed = await open_case("clean_reconnect", speech=True)
        assert resumed[2]["before"]["adk_session_id"] == first[2]["before"]["adk_session_id"]
        assert resumed[2]["adapter_resumed"]
        await close(resumed)
        bind(3)
        changed = await open_case("mode_change", Mode.PTT)
        assert not changed[2]["adapter_resumed"]
        await close(changed)
        with engine.begin() as db:
            # Provider fault injection only: no business data is altered.
            db.execute(update(voice_conversations).where(voice_conversations.c.id == identity
                ).values(provider_handle="acceptance-invalid-handle"))
        bind(4)
        fallback = await open_case("invalid_handle_fallback", Mode.PTT)
        assert not fallback[2]["adapter_resumed"]
        bind(5, clean=False)
        takeover = await open_case("unclean_takeover", Mode.PTT)
        assert takeover[2]["before"]["adk_session_id"] != fallback[2]["before"]["adk_session_id"]
        await close(fallback)
        await close(takeover)
        with engine.begin() as db:
            count = len(db.execute(select(operations.c.id).join(
                drafts, drafts.c.id == operations.c.draft_id).where(
                drafts.c.work_order_id == "WO-4412")).all())
        report["probe_job_operations"] = count
        assert count == 0
        report["verdict"] = "PASS (local adapter/Vertex; not physical browser or staging)"
    finally:
        for connection, task in opened:
            try:
                await connection.close()
                await asyncio.wait_for(task, 5)
            except Exception:
                task.cancel()
        if engine is not None:
            engine.dispose()
        with admin.connect() as db:
            for name in names:
                db.exec_driver_sql(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')
        admin.dispose()
        for key, value in old_env.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        report.update(after=budget.summary(), audio_seconds_charged=audio_sent, end=utc(),
                      cleanup="connections closed; disposable databases dropped")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--budget-file", required=True)
    parser.add_argument("--cap", type=int, required=True)
    parser.add_argument("--expected-used", type=int, required=True)
    parser.add_argument("--model", default="gemini-3.8-live")
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    logging.basicConfig(level=logging.WARNING)
    report = {"scope": "local branch, real ADK Runner and Vertex, dedicated local ADK Postgres"}
    try:
        asyncio.run(run(args, report))
    except Exception as exc:
        # Never persist provider exception text, which can contain resumption handles.
        report.update(verdict="FAIL", error_type=type(exc).__name__)
        raise SystemExit(f"Acceptance stopped: {type(exc).__name__}") from None
    finally:
        Path(args.out).write_text(json.dumps(report, indent=2, default=str))


if __name__ == "__main__":
    main()
