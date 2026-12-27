"""Titles and pictures from a Plex server, through python-plexapi.

The library index is loaded in a background thread and kept for an hour, so a request never waits
for it. The token goes to Plex in a header only; nothing here logs a URL or an error's text.
https://python-plexapi.readthedocs.io/en/latest/modules/server.html
"""

from __future__ import annotations

import logging
import os
import re
import threading
import time
from collections.abc import Callable
from dataclasses import replace
from typing import Literal
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from xml.etree.ElementTree import ParseError

import requests
from plexapi.exceptions import PlexApiException
from plexapi.server import PlexServer

from app.services.names import code
from app.services.plex_index import Art, SuffixIndex, split

# A missing attribute must not fetch each item again, one request per video.
# https://python-plexapi.readthedocs.io/en/latest/configuration.html
os.environ.setdefault("PLEXAPI_PLEXAPI_AUTORELOAD", "false")

log = logging.getLogger(__name__)

LIFETIME_S = 3600
RETRY_S = 60
TIMEOUT_S = 10
PAGE_SIZE = 500
MAX_IMAGE_BYTES = 5_000_000
SEASON_FOLDER = re.compile(r"(season|series)[ ._-]*\d+|^s\d+$|^specials$", re.IGNORECASE)
PLEX_ERRORS = (
    requests.RequestException,
    PlexApiException,
    ParseError,
    # What plexapi raises on an answer that is not from a Plex server.
    AttributeError,
    KeyError,
    TypeError,
    ValueError,
)
Status = Literal["off", "connected", "error"]


def _art(item, subtitle: str | None, *, poster: bool) -> Art:
    return Art(item.title or "", subtitle, item.summary or None, item.thumb or None, poster)


def _year(item) -> str | None:
    return str(item.year) if item.year else None


def _episode_art(item, show: Art) -> Art:
    season, episode = item.parentIndex, item.index
    art = _art(item, code(season, episode), poster=False)
    return replace(art, show=show.title, season=season, episode=episode)


def _season_art(episode, show: Art) -> Art:
    """A season's folder, so that the seasons of one show can be told apart."""
    name = "Specials" if episode.parentIndex == 0 else f"Season {episode.parentIndex}"
    thumb = episode.parentThumb or show.thumb
    return Art(name, show.title, show.summary, thumb, poster=True)


class PlexLibrary:
    def __init__(
        self,
        url: str,
        token: str,
        clock: Callable[[], float] = time.monotonic,
        on_loaded: Callable[[PlexLibrary], None] | None = None,
    ) -> None:
        self._url, self._token, self._clock = url, token, clock
        self._on_loaded = on_loaded
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._server: PlexServer | None = None
        self._connected = False
        self._due = 0.0
        self._files = SuffixIndex()
        self._folders = SuffixIndex()

    @property
    def configured(self) -> bool:
        return bool(self._url and self._token)

    def status(self) -> Status:
        if not self.configured:
            return "off"
        self.refresh()
        return "connected" if self._connected else "error"

    def refresh(self) -> None:
        """Start loading the library if it is old, without waiting for it."""
        with self._lock:
            running = self._thread is not None and self._thread.is_alive()
            if not self.configured or running or self._clock() < self._due:
                return
            self._thread = threading.Thread(target=self._load, name="plex-index", daemon=True)
            self._thread.start()

    def wait(self, timeout: float) -> None:
        """Wait for a load that is running."""
        if self._thread is not None:
            self._thread.join(timeout)

    def file(self, path: str) -> Art | None:
        self.refresh()
        return self._files.match(split(path))

    def folder(self, path: str) -> Art | None:
        self.refresh()
        return self._folders.match(split(path))

    def image(self, thumb: str, width: int, height: int) -> bytes | None:
        """The picture resized by Plex, or None when it cannot be had within the limits."""
        server = self._server
        # A key on this server only: never fetch an address that the answer names.
        if server is None or not thumb.startswith("/"):
            return None
        parts = urlsplit(server.transcodeImage(thumb, height, width))
        query = [(k, v) for k, v in parse_qsl(parts.query) if k != "X-Plex-Token"]
        url = urlunsplit(parts._replace(query=urlencode(query)))
        deadline = self._clock() + TIMEOUT_S
        try:
            with requests.get(
                url,
                headers={"X-Plex-Token": self._token},
                timeout=TIMEOUT_S,
                stream=True,
                # requests would carry the token header on to wherever it was sent.
                allow_redirects=False,
            ) as response:
                kind = response.headers.get("Content-Type", "")
                if response.status_code != 200 or not kind.startswith("image/jpeg"):
                    return None
                data = bytearray()
                for chunk in response.iter_content(65536):
                    data += chunk
                    if len(data) > MAX_IMAGE_BYTES or self._clock() > deadline:
                        return None
                return bytes(data) or None
        except requests.RequestException as error:
            log.warning("no picture from Plex: %s", type(error).__name__)
            return None

    def _load(self) -> None:
        loaded = False
        try:
            server = PlexServer(self._url, self._token, timeout=TIMEOUT_S)
            self._server, self._connected = server, True
            self._files, self._folders = self._index(server)
            loaded = True
        except PLEX_ERRORS as error:
            log.warning("Plex cannot be read: %s", type(error).__name__)
        finally:
            self._connected = loaded
            self._due = self._clock() + (LIFETIME_S if loaded else RETRY_S)
        if loaded and self._on_loaded:
            self._on_loaded(self)

    def _index(self, server: PlexServer) -> tuple[SuffixIndex, SuffixIndex]:
        files, folders = SuffixIndex(), SuffixIndex()

        def add(path: str, video: Art, owner: Art, season: Art | None = None) -> None:
            parts = split(path)
            files.add(parts, video)
            for depth in range(1, len(parts)):
                own = season and depth == len(parts) - 1 and SEASON_FOLDER.search(parts[-2])
                folders.add(parts[:depth], season if own else owner)

        for section in server.library.sections():
            if section.type == "movie":
                for movie in section.all(container_size=PAGE_SIZE):
                    art = _art(movie, _year(movie), poster=True)
                    for path in filter(None, movie.locations):
                        add(path, art, art)
            elif section.type == "show":
                shows = {
                    show.ratingKey: _art(show, _year(show), poster=True)
                    for show in section.all(container_size=PAGE_SIZE)
                }
                for episode in section.all(libtype="episode", container_size=PAGE_SIZE):
                    show = shows.get(episode.grandparentRatingKey)
                    if show is None:
                        continue
                    art = _episode_art(episode, show)
                    season = None
                    if episode.parentIndex is not None:
                        season = _season_art(episode, show)
                    for path in filter(None, episode.locations):
                        add(path, art, show, season)
        return files, folders
