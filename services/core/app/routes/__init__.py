"""One module per resource in docs/api.md. `routers` is what main.py mounts."""
from services.core.app.routes import (
    admin,
    auth,
    dashboard,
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
    dashboard.router,
    dispatch.router,
    health.router,
    jobs.router,
    drafts.router,
    events.router,
    pending.router,
    reports.router,
    reports.admin_router,
    reports.public_router,
    voice_router,
]
