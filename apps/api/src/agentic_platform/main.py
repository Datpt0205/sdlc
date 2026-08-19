"""FastAPI entrypoint — local control plane API."""

from __future__ import annotations

import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from agentic_platform.adapters.inbound.http.routes import router
from agentic_platform.infrastructure.composition_root import Container
from agentic_platform.infrastructure.config import Settings

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


def create_app(settings: Settings | None = None) -> FastAPI:
    app = FastAPI(title="Local Agentic Coding Control Plane", version="0.1.0")
    container = Container(settings)
    app.state.container = container
    app.add_middleware(
        CORSMiddleware,
        allow_origins=container.settings.cors_origins.split(","),
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(router)
    return app


app = create_app()
