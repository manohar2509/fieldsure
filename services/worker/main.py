"""fieldsure-worker entry point (Cloud Tasks and Scheduler only). Routes follow docs/api.md."""
from fastapi import FastAPI

from services.worker.lifespan import lifespan
from services.worker.routes import routers


def create_app() -> FastAPI:
    app = FastAPI(title="fieldsure-worker", lifespan=lifespan)
    for router in routers:
        app.include_router(router)
    return app


app = create_app()
