"""Start and stop what the app owns: the check for who may call the task routes."""
from __future__ import annotations

import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from services.core.db.engine import make_engine
from services.worker.erp.factory import make_adapter
from services.worker.outbox.poller import Poller
from services.worker.platform.gcp.jobs import CloudTasksQueue
from services.worker.platform.gcp.oidc import GoogleOidcVerifier


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    audience = os.environ.get("TASKS_OIDC_AUDIENCE")
    invoker = os.environ.get("TASKS_INVOKER_EMAIL")
    core_invoker = os.environ.get("CORE_INVOKER_EMAIL", "").strip()
    app.state.verifier = (
        GoogleOidcVerifier(audience, (invoker, core_invoker) if core_invoker else invoker)
        if audience and invoker else None
    )
    app.state.engine = None
    app.state.erp = None
    app.state.queue = None
    poller = None
    if os.environ.get("DATABASE_URL"):
        app.state.engine = make_engine()
        app.state.erp = make_adapter()
        queue_path = os.environ.get("TASKS_QUEUE_PATH")
        if queue_path:
            worker_url = os.environ["WORKER_URL"]
            app.state.queue = CloudTasksQueue(queue_path, worker_url,
                                              os.environ["TASKS_INVOKER_EMAIL"])
        poller = Poller(app.state.engine, app.state.erp, app.state.queue)
        if os.environ.get("OUTBOX_POLLER_ENABLED", "true").lower() == "true":
            poller.start()
    try:
        yield
    finally:
        if poller:
            poller.close()
        for resource in (app.state.erp, app.state.queue):
            if resource is not None and hasattr(resource, "close"):
                resource.close()
        if app.state.engine:
            app.state.engine.dispose()
