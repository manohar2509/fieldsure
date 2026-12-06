"""Staging end-to-end smoke: authorise and complete one job and wait for both ERP deliveries.

No Gemini and no voice. It builds a draft with the real workflow code, then confirms it through
the deployed core service (the tap path), so the real commit transaction, the outbox and the
worker's delivery to the ERP all run. It writes to the STAGING database and to the ERP, so it
needs the owner's go-ahead on the command line and it refuses anything but staging.

    python -m eval.staging_smoke --i-have-owner-approval

It reads the staging database URL from Secret Manager (gcloud must be signed in and this
computer's address allowed on the Cloud SQL instance). Nothing secret is printed.
Afterwards cancel the invoice and stock entry in the ERP and run `make seed-staging`
(docs/runbook.md, "Staging end-to-end smoke").
"""
from __future__ import annotations

import argparse
import subprocess
import sys
import time
import urllib.parse

import httpx
from sqlalchemy import create_engine

from services.core.db.repo import sessions
from services.core.db.repo.sessions import PgFences
from services.core.domain.contracts import (
    ApplyDraftPatch,
    DraftLine,
    PrepareConfirmation,
    ProposeCompletion,
    ToolContext,
)
from services.core.workflows import tools

PROJECT = "vaani-field-copilot-2026"
CORE = "https://fieldsure-core-staging-323103140527.asia-south1.run.app"
DATABASE_IP = "8.234.107.106"
WORK_ORDER = "WO-4412"
TECHNICIAN = "T-17"
GAS = DraftLine(part_id="RF-410A", qty=800, warehouse_id="V-17")
WAIT_SECONDS = 300


def _engine():
    raw = subprocess.check_output(
        ["gcloud", "secrets", "versions", "access", "latest", "--secret",
         "fieldsure-database-url-staging", "--project", PROJECT]).decode().strip()
    password = urllib.parse.urlsplit(raw.replace("postgresql+psycopg", "http", 1)).password or ""
    quoted = urllib.parse.quote(password, safe="")
    return create_engine(f"postgresql+psycopg://fieldsure:{quoted}@{DATABASE_IP}:5432/"
                         "fieldsure_staging?sslmode=require")


def _ctx(session: str, draft_id: str | None = None, version: int | None = None) -> ToolContext:
    return ToolContext(session_id=session, turn_id=0, draft_id=draft_id, expected_version=version)


def _confirm_and_wait(label: str, draft, headers: dict) -> str:
    answer = httpx.post(f"{CORE}/v1/drafts/{draft.draft_id}/confirm", headers=headers, timeout=60,
                        json={"version": draft.version, "hash": draft.canonical_hash})
    answer.raise_for_status()
    operation = answer.json()["receipt"]["operation_id"]
    deadline = time.monotonic() + WAIT_SECONDS
    while time.monotonic() < deadline:
        erp = httpx.get(f"{CORE}/v1/receipts/{operation}", headers=headers).json()["erp"]
        print(f"{label} {operation}: {erp['status']} (attempts {erp.get('attempts')})")
        if erp["status"] in ("SYNCED", "FAILED"):
            if erp["status"] == "FAILED":
                print(f"  error: {erp.get('last_error')}")
            return erp["status"]
        time.sleep(10)
    return "TIMEOUT"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--i-have-owner-approval", action="store_true", dest="approved")
    if not parser.parse_args().approved:
        print("This writes to staging and to the ERP. Pass --i-have-owner-approval.")
        return 2
    engine = _engine()
    token = httpx.post(f"{CORE}/v1/auth/demo", json={"user_id": TECHNICIAN}).json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    stamp = str(int(time.time()))
    with engine.begin() as conn:
        sessions.open_session(conn, TECHNICIAN, f"smoke-a-{stamp}")
        draft = tools.apply_draft_patch(conn, TECHNICIAN, WORK_ORDER, ApplyDraftPatch(
            ctx=_ctx(f"smoke-a-{stamp}"), add=[GAS]), PgFences(conn))
        assert draft.ok, draft
        prompt = tools.prepare_confirmation(conn, TECHNICIAN, WORK_ORDER, PrepareConfirmation(
            ctx=_ctx(f"smoke-a-{stamp}", draft.draft_id, draft.version)), PgFences(conn))
        assert prompt.ok, prompt
    first = _confirm_and_wait("authorise", draft, headers)
    with engine.begin() as conn:
        sessions.open_session(conn, TECHNICIAN, f"smoke-b-{stamp}")
        done = tools.propose_completion(conn, TECHNICIAN, WORK_ORDER, ProposeCompletion(
            ctx=_ctx(f"smoke-b-{stamp}"), actual_lines=[GAS]), PgFences(conn))
        assert done.ok, done
        prompt = tools.prepare_confirmation(conn, TECHNICIAN, WORK_ORDER, PrepareConfirmation(
            ctx=_ctx(f"smoke-b-{stamp}", done.draft_id, done.version)), PgFences(conn))
        assert prompt.ok, prompt
    second = _confirm_and_wait("complete", done, headers)
    ok = first == second == "SYNCED"
    print("result:", "OK" if ok else f"FAIL ({first}, {second})")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
