"""FastAPI application factory for Asunción Mesh Lab."""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from asuncion_mesh import config
from asuncion_mesh.api.routers import (
    analytics,
    geo,
    hardware,
    nodes,
    planning,
    presets,
    projects,
    scenarios,
    tiles,
)
from asuncion_mesh.store import MeshStore

API_VERSION = "0.1.0"

_store: MeshStore | None = None


def get_store() -> MeshStore:
    global _store
    if _store is None:
        _store = MeshStore()
    return _store


def set_store(store: MeshStore | None) -> None:
    """Inject/replace the store (tests); None reverts to lazy default init."""
    global _store
    _store = store


@asynccontextmanager
async def lifespan(app: FastAPI):
    config.ensure_dirs()
    get_store()
    yield
    if _store is not None:
        _store.close()
        set_store(None)


def create_app() -> FastAPI:
    app = FastAPI(
        title="Asunción Mesh Lab API",
        version=API_VERSION,
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:3000"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/api/health")
    def health() -> dict:
        from pathlib import Path

        return {
            "status": "ok",
            "version": API_VERSION,
            "dataRootExists": Path(config.DATA_ROOT).exists(),
            "counts": get_store().counts(),
        }

    app.include_router(projects.router, prefix="/api")
    app.include_router(nodes.router, prefix="/api")
    app.include_router(scenarios.router, prefix="/api")
    app.include_router(hardware.router, prefix="/api")
    app.include_router(geo.router, prefix="/api")
    app.include_router(analytics.router, prefix="/api")
    app.include_router(planning.router, prefix="/api")
    app.include_router(presets.router, prefix="/api")
    app.include_router(tiles.router)  # tiles served un-prefixed

    return app


app = create_app()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("asuncion_mesh.main:app", port=8000)
