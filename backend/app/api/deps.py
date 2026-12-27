"""What handlers receive."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from app.config import Settings
from app.services.dispatch import Dispatcher
from app.services.plex import PlexLibrary
from app.services.signin import Household


def _session(request: Request) -> Iterator[Session]:
    with request.app.state.sessions() as session:
        yield session


def _settings(request: Request) -> Settings:
    return request.app.state.settings


def _dispatcher(request: Request) -> Dispatcher:
    return request.app.state.dispatcher


def _plex(request: Request) -> PlexLibrary:
    return request.app.state.plex


def _household(request: Request) -> Household | None:
    return request.app.state.household


# "function": closed when the handler returns. By default it stays open until the answer has been sent, so
# every playing video would hold a connection.
# https://fastapi.tiangolo.com/tutorial/dependencies/dependencies-with-yield/#early-exit-and-scope
Db = Annotated[Session, Depends(_session, scope="function")]
Config = Annotated[Settings, Depends(_settings)]
Queue = Annotated[Dispatcher, Depends(_dispatcher)]
Plex = Annotated[PlexLibrary, Depends(_plex)]
SignIn = Annotated[Household | None, Depends(_household)]
