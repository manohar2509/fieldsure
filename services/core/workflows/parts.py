"""resolve_part: load the catalogue, then match the spoken name."""
from __future__ import annotations

from sqlalchemy import Connection

from services.core.db.repo import store
from services.core.domain.contracts import ResolvePart
from services.core.domain.results import ResolveResult
from services.core.domain.rules.parts import match_part


def resolve_part(
    conn: Connection, call: ResolvePart, serial_no: str | None = None
) -> ResolveResult:
    """`serial_no` comes from the job, never from the model."""
    fitted = None if serial_no is None else store.fitted_parts(conn, serial_no)
    return match_part(call.spoken_name, store.load_parts(conn), store.load_aliases(conn), fitted)
