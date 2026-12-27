"""Queries on the index of the media folders."""

from __future__ import annotations

from collections.abc import Sequence
from uuid import UUID

from sqlalchemy import Row, Select, delete, select, tuple_, update
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.orm import Session

from app.models import MediaFile
from app.repositories.text import has, words

# Lines of the picture up to which it is standard definition, and up to which it is HD.
SD_LINES, HD_LINES = 576, 1080
# What reading a file again can change. Its names come from its path or from Plex.
_READ_AGAIN = ("size_bytes", "mtime_ns", "height", "upscaled")


def position(session: Session, public_id: UUID) -> tuple[str, int] | None:
    """Where a file stands in the order of the list. Index: uq_media_files_public_id."""
    query = select(MediaFile.sort, MediaFile.id).where(MediaFile.public_id == public_id)
    row = session.execute(query).first()
    return tuple(row) if row else None


def page_query(
    *,
    q: str,
    root: str | None,
    resolution: str | None,
    upscaled: bool | None,
    after: tuple[str, int] | None,
    limit: int,
) -> Select:
    """Index: ix_media_files_search for words of three letters or more, else ix_media_files_sort_id, or
    ix_media_files_upscaled for those with an upscale."""
    query = select(
        MediaFile.public_id,
        MediaFile.root,
        MediaFile.path,
        MediaFile.size_bytes,
        MediaFile.mtime_ns,
        MediaFile.show,
        MediaFile.title,
        MediaFile.season,
        MediaFile.episode,
        MediaFile.height,
        MediaFile.upscaled,
    ).where(*(has(MediaFile.search, word) for word in words(q)))
    if root:
        query = query.where(MediaFile.root == root)
    if resolution == "sd":
        query = query.where(MediaFile.height <= SD_LINES)
    elif resolution == "hd":
        query = query.where(MediaFile.height > SD_LINES, MediaFile.height <= HD_LINES)
    elif resolution == "uhd":
        query = query.where(MediaFile.height > HD_LINES)
    if upscaled is not None:
        query = query.where(MediaFile.upscaled if upscaled else ~MediaFile.upscaled)
    if after:
        query = query.where(tuple_(MediaFile.sort, MediaFile.id) > after)
    return query.order_by(MediaFile.sort, MediaFile.id).limit(limit)


def page(session: Session, **asked: object) -> Sequence[Row]:
    return session.execute(page_query(**asked)).all()


def show_of(session: Session, root: str, path: str) -> Row | None:
    """(show, season) of a file. Index: uq_media_files_root_path."""
    query = select(MediaFile.show, MediaFile.season)
    return session.execute(query.where(MediaFile.root == root, MediaFile.path == path)).first()


def videos_of(
    session: Session, root: str, show: str, season: int | None, limit: int
) -> Sequence[str]:
    """The paths of a season, or without one of the whole show, in the order of the episodes. Index:
    ix_media_files_root_show_season."""
    query = select(MediaFile.path).where(MediaFile.root == root, MediaFile.show == show)
    if season is not None:
        query = query.where(MediaFile.season == season)
    return session.scalars(query.order_by(MediaFile.sort, MediaFile.id).limit(limit)).all()


def states(session: Session, root: str, paths: list[str]) -> Sequence[Row]:
    """(path, height, upscaled) of those in the index. Index: uq_media_files_root_path."""
    query = select(MediaFile.path, MediaFile.height, MediaFile.upscaled)
    return session.execute(query.where(MediaFile.root == root, MediaFile.path.in_(paths))).all()


def known(session: Session, root: str, after: str, limit: int) -> Sequence[Row]:
    """The indexed files of a root, by path. Index: uq_media_files_root_path."""
    query = (
        select(
            MediaFile.id,
            MediaFile.path,
            MediaFile.size_bytes,
            MediaFile.mtime_ns,
            MediaFile.upscaled,
        )
        .where(MediaFile.root == root, MediaFile.path > after)
        .order_by(MediaFile.path)
        .limit(limit)
    )
    return session.execute(query).all()


def save(session: Session, rows: list[dict]) -> None:
    """New files, and what changed in known ones. Index: uq_media_files_root_path."""
    dialect = sqlite if session.get_bind().dialect.name == "sqlite" else postgresql
    query = dialect.insert(MediaFile).values(rows)
    changed = {name: query.excluded[name] for name in _READ_AGAIN}
    session.execute(
        query.on_conflict_do_update(index_elements=[MediaFile.root, MediaFile.path], set_=changed)
    )


def remove(session: Session, keys: list[int]) -> None:
    """Index: pk_media_files."""
    session.execute(
        delete(MediaFile).where(MediaFile.id.in_(keys)).execution_options(synchronize_session=False)
    )


def set_upscaled(session: Session, keys: list[int], upscaled: bool) -> None:
    """Index: pk_media_files."""
    session.execute(
        update(MediaFile)
        .where(MediaFile.id.in_(keys))
        .values(upscaled=upscaled)
        .execution_options(synchronize_session=False)
    )


def was_upscaled(session: Session, root: str, path: str) -> None:
    """Index: uq_media_files_root_path."""
    session.execute(
        update(MediaFile)
        .where(MediaFile.root == root, MediaFile.path == path)
        .values(upscaled=True)
        .execution_options(synchronize_session=False)
    )


def names(session: Session, after: int, limit: int) -> Sequence[Row]:
    """Index: pk_media_files."""
    query = (
        select(MediaFile.id, MediaFile.root, MediaFile.path, MediaFile.search)
        .where(MediaFile.id > after)
        .order_by(MediaFile.id)
        .limit(limit)
    )
    return session.execute(query).all()


def rename(session: Session, rows: list[dict]) -> None:
    """Each row has the id and the new names. Index: pk_media_files.

    https://docs.sqlalchemy.org/en/20/orm/queryguide/dml.html#orm-bulk-update-by-primary-key
    """
    session.execute(update(MediaFile), rows)
