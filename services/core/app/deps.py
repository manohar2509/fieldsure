"""Shared FastAPI dependencies: the database connection, the signed-in user, error mapping."""
from __future__ import annotations

from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from sqlalchemy import Connection

from services.core.app.auth import AuthUser, current_user
from services.core.app.events_sse import EventHub
from services.core.domain.contracts import ToolError


def get_conn(request: Request) -> Iterator[Connection]:
    """A read-only connection. Closing it rolls it back, so a route cannot leave changes behind."""
    engine = request.app.state.engine
    if engine is None:
        raise HTTPException(status_code=503, detail="Database is not configured")
    # Multi-query read models must observe one database snapshot. Otherwise a
    # manager decision or draft patch between queries can mix different revisions.
    with engine.connect() as conn:
        if request.method == "GET":
            conn = conn.execution_options(isolation_level="REPEATABLE READ")
        yield conn


def get_hub(request: Request) -> EventHub:
    hub = request.app.state.hub
    if hub is None:
        raise HTTPException(status_code=503, detail="Event stream is not available")
    return hub


Conn = Annotated[Connection, Depends(get_conn)]
Hub = Annotated[EventHub, Depends(get_hub)]
CurrentUser = Annotated[AuthUser, Depends(current_user)]


def not_found(err: ToolError) -> JSONResponse:
    """Not assigned and not found look the same, so ids cannot be probed."""
    return JSONResponse(status_code=404, content=err.model_dump(mode="json"))
