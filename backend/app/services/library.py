"""Search in the index of the media folders, and the names that Plex gives its files.

The worker makes the index (worker/library.py) and works without Plex. Only the API talks to Plex, so it adds
the names, each time it has loaded Plex's library.
"""

from __future__ import annotations

import logging
from pathlib import PurePosixPath
from typing import Protocol

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from app import schemas
from app.repositories import library as repo
from app.services import gallery, names
from app.services.errors import Invalid
from app.services.plex_index import Art

LOG = logging.getLogger("openupscale.library")
BATCH = 500


class Titles(Protocol):
    def file(self, path: str) -> Art | None: ...


def search(
    session: Session, plex: Titles, asked: schemas.MediaQuery
) -> schemas.Page[schemas.MediaHit]:
    after = None
    if asked.cursor:
        after = repo.position(session, asked.cursor)
        if after is None:
            raise Invalid("the list has changed, search again")
    rows = repo.page(
        session,
        q=asked.q,
        root=asked.root,
        resolution=asked.resolution,
        upscaled=asked.upscaled,
        after=after,
        limit=asked.limit + 1,
    )
    items = []
    for row in rows[: asked.limit]:
        art = plex.file(row.path)
        items.append(
            schemas.MediaHit(
                id=row.public_id,
                root=row.root,
                name=PurePosixPath(row.path).name,
                path=row.path,
                is_dir=False,
                size_bytes=row.size_bytes,
                thumb_url=gallery.thumb_url(row.root, row.path, art, row.mtime_ns),
                title=row.title,
                subtitle=names.code(row.season, row.episode),
                summary=art.summary if art else None,
                poster=bool(art and art.poster),
                show=row.show,
                season=row.season,
                height=row.height,
                upscaled=row.upscaled,
            )
        )
    more = len(rows) > asked.limit
    return schemas.Page[schemas.MediaHit](
        items=items, next_cursor=str(items[-1].id) if more else None
    )


def name_from_plex(sessions: sessionmaker[Session], plex: Titles) -> None:
    """Files that Plex does not know, or no longer knows, keep the names they have."""
    after = 0
    try:
        while True:
            with sessions.begin() as session:
                rows = repo.names(session, after, BATCH)
                if not rows:
                    return
                after = rows[-1].id
                changed = []
                for row in rows:
                    if art := plex.file(row.path):
                        named = names.from_art(row.path, art)
                        if named["search"] != row.search:
                            changed.append({"id": row.id, **named})
                if changed:
                    repo.rename(session, changed)
    except SQLAlchemyError as error:
        # The next load of Plex's library tries again.
        LOG.warning("titles from Plex could not be stored: %s", type(error).__name__)
