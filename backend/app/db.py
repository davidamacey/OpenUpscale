"""Database engine and session factory."""

from __future__ import annotations

from sqlalchemy import create_engine, event
from sqlalchemy.exc import InterfaceError, OperationalError
from sqlalchemy.exc import TimeoutError as PoolTimeout
from sqlalchemy.orm import Session, sessionmaker

from app.config import Settings

# The database cannot be reached or is too busy. The same request may work a moment later.
AWAY = (OperationalError, InterfaceError, PoolTimeout)


def make_sessions(settings: Settings) -> sessionmaker[Session]:
    """A bounded pool: a request that cannot get a connection soon fails instead of queueing."""
    url = settings.sqlalchemy_url()
    if url.startswith("sqlite"):
        engine = create_engine(url, connect_args={"check_same_thread": False, "timeout": 10})
        event.listen(engine, "connect", _sqlite_foreign_keys)
    else:
        engine = create_engine(
            url,
            pool_size=settings.db_pool_size,
            max_overflow=0,
            pool_timeout=settings.db_pool_timeout_s,
            pool_pre_ping=True,
            connect_args={
                "connect_timeout": 5,
                "options": f"-c statement_timeout={settings.db_statement_timeout_ms}",
            },
        )
    return sessionmaker(engine, expire_on_commit=False)


def _sqlite_foreign_keys(connection, _record) -> None:
    connection.execute("PRAGMA foreign_keys=ON")
