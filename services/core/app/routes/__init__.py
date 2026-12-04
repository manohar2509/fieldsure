"""One module per resource in docs/api.md. `routers` is what main.py mounts."""
from services.core.app.routes import (
    admin,
    auth,
    dispatch,
    drafts,
    events,
    health,
    jobs,
    pending,
    reports,
)
from services.core.voice.socket import router as voice_router

routers = [
    admin.router,
    auth.router,
    dispatch.router,
    health.router,
    jobs.router,
    drafts.router,
    events.router,
    pending.router,
    reports.router,
    voice_router,
]
