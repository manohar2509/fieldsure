"""fieldsure-core entry point. Routes follow docs/api.md; see routes/ for the list."""
from fastapi import FastAPI

from services.core.app.lifespan import lifespan
from services.core.app.routes import routers


def create_app() -> FastAPI:
    app = FastAPI(title="fieldsure-core", lifespan=lifespan)
    for router in routers:
        app.include_router(router)
    return app


app = create_app()
