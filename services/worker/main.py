"""fieldsure-worker entry point (Cloud Tasks and Scheduler only). Routes follow docs/api.md."""
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy.exc import TimeoutError as PoolTimeout

from services.worker.lifespan import lifespan
from services.worker.routes import routers


def create_app() -> FastAPI:
    app = FastAPI(title="fieldsure-worker", lifespan=lifespan)
    @app.exception_handler(PoolTimeout)
    async def pool_timeout(request: Request, exc: PoolTimeout) -> JSONResponse:
        return JSONResponse(
            status_code=503, headers={"Retry-After": "2"},
            content={"detail": "Database is busy. Please try again shortly."})

    for router in routers:
        app.include_router(router)
    return app


app = create_app()
