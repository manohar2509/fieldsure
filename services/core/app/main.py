"""fieldsure-core entry point. Routes follow docs/api.md; see routes/ for the list."""
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy.exc import TimeoutError as PoolTimeout

from services.core.app.lifespan import lifespan
from services.core.app.routes import routers


def create_app() -> FastAPI:
    app = FastAPI(title="fieldsure-core", lifespan=lifespan)
    @app.exception_handler(PoolTimeout)
    async def pool_timeout(request: Request, exc: PoolTimeout) -> JSONResponse:
        return JSONResponse(
            status_code=503, headers={"Retry-After": "2"},
            content={"detail": "Database is busy. Please try again shortly."})

    for router in routers:
        app.include_router(router)
    return app


app = create_app()
