"""SQLAlchemy Core repository for work-order voice conversation continuity."""
from __future__ import annotations

from typing import Any

from sqlalchemy import Connection, insert, select

from services.core.db import tables as t


def record_turn(
    conn: Connection | None,
    *,
    work_order_id: str,
    actor_id: str | None,
    speaker: str,
    text: str,
) -> None:
    if conn is None:
        return
    cleaned = text.strip()
    if not cleaned or speaker not in ("user", "model"):
        return
    conn.execute(
        insert(t.work_order_turns).values(
            work_order_id=work_order_id,
            actor_id=actor_id,
            speaker=speaker,
            text=cleaned,
        )
    )


def recent_turns(
    conn: Connection | None, work_order_id: str, *, limit: int = 12
) -> list[dict[str, Any]]:
    if conn is None:
        return []
    rows = conn.execute(
        select(
            t.work_order_turns.c.id,
            t.work_order_turns.c.speaker,
            t.work_order_turns.c.text,
            t.work_order_turns.c.created_at,
        )
        .where(t.work_order_turns.c.work_order_id == work_order_id)
        .order_by(t.work_order_turns.c.seq.desc())
        .limit(limit)
    ).mappings().all()
    return [
        {
            "id": str(r["id"]),
            "speaker": r["speaker"],
            "text": r["text"],
            "created_at": r["created_at"].isoformat(),
        }
        for r in reversed(rows)
    ]
