"""The web API."""

from __future__ import annotations

from fastapi import FastAPI
from sqlalchemy.orm import Session, sessionmaker

from app.api import errors, jobs, media, rounds, system
from app.config import Settings, load_settings
from app.db import make_sessions
from app.services.dispatch import CeleryDispatcher, Dispatcher
from app.worker.celery_app import make_celery


def create_app(
    settings: Settings | None = None,
    sessions: sessionmaker[Session] | None = None,
    dispatcher: Dispatcher | None = None,
) -> FastAPI:
    settings = settings or load_settings()
    app = FastAPI(title="OpenUpscale", docs_url="/api/docs", openapi_url="/api/openapi.json")
    app.state.settings = settings
    app.state.sessions = sessions or make_sessions(settings.database_url)
    app.state.dispatcher = dispatcher or CeleryDispatcher(make_celery(settings.broker_url))
    errors.install(app)
    for module in (system, media, rounds, jobs):
        app.include_router(module.router, prefix="/api", responses=errors.RESPONSES)
    return app
