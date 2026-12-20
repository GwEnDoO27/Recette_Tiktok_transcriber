"""
Application FastAPI

Lancement : uvicorn --factory main:create_app
"""

import os
from contextlib import asynccontextmanager
from typing import Optional

from fastapi import FastAPI

from internals.jobs.store import JobStore
from internals.jobs.worker import Worker
from internals.pipeline import process
from routers.health import health
from routers.inbox import inbox
from routers.recipes import recipes


def create_app(store: Optional[JobStore] = None, start_worker: bool = True) -> FastAPI:
    api_key = os.getenv("API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("API_KEY doit être définie dans Backend/.env")
    store = store or JobStore(os.getenv("DB_PATH", "/data/recettes.db"))

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        store.recover()
        worker = Worker(store, process)
        if start_worker:
            worker.start()
        yield
        worker.stop()

    app = FastAPI(
        title=os.getenv("APP_CONFIG_TITLE", "Recettes"),
        version=os.getenv("APP_CONFIG_VERSION", "0.2.0"),
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        lifespan=lifespan,
    )
    app.state.api_key = api_key
    app.state.store = store
    for router in (health, inbox, recipes):
        app.include_router(router, prefix="/api")
    return app
