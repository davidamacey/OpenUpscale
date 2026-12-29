"""The web API."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from functools import partial

from fastapi import FastAPI
from sqlalchemy.orm import Session, sessionmaker

from app.api import (
    downloads,
    errors,
    jobs,
    media,
    photos,
    preferences,
    presets,
    previews,
    queue,
    rounds,
    session,
    system,
    uploads,
)
from app.api.guard import Guard
from app.config import Settings, load_settings
from app.db import make_sessions
from app.services import library
from app.services.dispatch import CeleryDispatcher, Dispatcher
from app.services.plex import PlexLibrary
from app.services.presets import built_in
from app.services.signin import Household, household
from app.worker.celery_app import make_celery


@asynccontextmanager
async def _lifespan(app: FastAPI) -> AsyncIterator[None]:
    app.state.plex.refresh()
    yield


def create_app(
    settings: Settings | None = None,
    sessions: sessionmaker[Session] | None = None,
    dispatcher: Dispatcher | None = None,
    sign_in: Household | None = None,
) -> FastAPI:
    settings = settings or load_settings()
    built_in()
    app = FastAPI(
        title="OpenUpscale",
        version=(settings.repo_root / "VERSION").read_text().strip(),
        docs_url="/api/docs",
        openapi_url="/api/openapi.json",
        lifespan=_lifespan,
    )
    app.state.settings = settings
    app.state.sessions = sessions or make_sessions(settings)
    app.state.dispatcher = dispatcher or CeleryDispatcher(make_celery(settings.broker_url))
    app.state.plex = PlexLibrary(
        settings.plex_url,
        settings.plex_token.get_secret_value(),
        on_loaded=partial(library.name_from_plex, app.state.sessions),
    )
    app.state.household = sign_in or household(settings)
    app.add_middleware(
        Guard,
        household=app.state.household,
        gate=settings.gate_secret(),
        hosts=settings.allowed_host_names(),
    )
    errors.install(app)
    for module in (
        system, session, media, photos, presets, preferences, rounds, previews, jobs, queue,
        uploads, downloads,
    ):  # fmt: skip
        app.include_router(module.router, prefix="/api", responses=errors.RESPONSES)
    app.include_router(uploads.transfers(settings), prefix="/api")
    return app
