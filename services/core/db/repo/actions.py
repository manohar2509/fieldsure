"""The agent action timeline: one `audit_log` row per step, written in the same transaction as
the change it describes and published on the bus when that transaction commits.

Rows hold short plain-words summaries only. Never audio, tokens, secrets or contact details.
"""
from __future__ import annotations

from enum import Enum
from typing import Any

from sqlalchemy import Connection, insert, select

from services.core.db.repo import bus
from services.core.db.tables import audit_log
from services.core.domain.contracts import ErrorCode
from services.core.domain.events import Event
from services.core.domain.reasons import plain_reason

MAX_SUMMARY = 240


class Kind(str, Enum):
    HEARD = "heard"
    TOOL_CALL = "tool_call"
    DECISION = "decision"
    HUMAN = "human"
    CONFIRMATION = "confirmation"
    COMMIT = "commit"
    ERP = "erp"


class Outcome(str, Enum):
    INFO = "info"
    ALLOWED = "allowed"
    REFUSED = "refused"


def record(
    conn: Connection,
    *,
    work_order_id: str,
    actor: str,
    kind: Kind,
    summary: str,
    outcome: Outcome = Outcome.INFO,
    code: ErrorCode | None = None,
    draft_id: str | None = None,
    version: int | None = None,
    correlation_id: str | None = None,
) -> int:
    """Write the row and publish it. Returns the row id, which orders the timeline."""
    corr = correlation_id or draft_id or work_order_id
    reason = plain_reason(code) if code is not None else None
    detail: dict[str, Any] = {
        "work_order_id": work_order_id, "kind": kind.value, "outcome": outcome.value,
        "summary": summary[:MAX_SUMMARY],
    }
    if code is not None:
        detail["code"] = code.value
        detail["reason"] = reason
    if draft_id:
        detail["draft_id"] = draft_id
    if version is not None:
        detail["version"] = version
    row_id = conn.execute(insert(audit_log).values(
        correlation_id=corr, actor=actor, action=Event.AGENT_ACTION.value, detail=detail,
    ).returning(audit_log.c.id)).scalar_one()
    bus.publish(conn, Event.AGENT_ACTION, work_order_id=work_order_id, correlation_id=corr,
                draft_id=draft_id, version=version, data={"seq": row_id, **{
                    k: v for k, v in detail.items()
                    if k in ("kind", "outcome", "summary", "code", "reason")}})
    return int(row_id)


def for_work_order(conn: Connection, work_order_id: str, *, limit: int = 200) -> list[dict]:
    rows = conn.execute(
        select(audit_log.c.id, audit_log.c.at, audit_log.c.detail)
        .where(audit_log.c.action == Event.AGENT_ACTION.value,
               audit_log.c.detail["work_order_id"].as_string() == work_order_id)
        .order_by(audit_log.c.id.desc()).limit(limit)
    ).all()
    return [
        {"seq": r.id, "at": r.at.isoformat(), "kind": r.detail["kind"],
         "outcome": r.detail["outcome"], "summary": r.detail["summary"],
         "code": r.detail.get("code"), "reason": r.detail.get("reason"),
         "version": r.detail.get("version")}
        for r in reversed(rows)
    ]
