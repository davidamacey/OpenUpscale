"""Alembic environment. The database is the app's, unless the caller sets sqlalchemy.url."""

from __future__ import annotations

from alembic import context
from app.config import load_settings
from app.models import Base
from sqlalchemy import create_engine, pool

url = context.config.get_main_option("sqlalchemy.url") or load_settings().sqlalchemy_url()
engine = create_engine(url, poolclass=pool.NullPool)
with engine.connect() as connection:
    context.configure(connection=connection, target_metadata=Base.metadata)
    with context.begin_transaction():
        context.run_migrations()
