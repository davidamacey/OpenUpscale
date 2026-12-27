"""Search in text columns."""

from __future__ import annotations

from sqlalchemy import ColumnElement
from sqlalchemy.orm import InstrumentedAttribute

MAX_WORDS = 8


def words(text: str) -> list[str]:
    return text.split()[:MAX_WORDS]


def has(column: InstrumentedAttribute[str], word: str) -> ColumnElement[bool]:
    """The word anywhere in the column, case ignored, with nothing in it taken as a wildcard.

    Not icontains(): that compares lower(column), which the trigram index does not cover.
    https://www.postgresql.org/docs/18/pgtrgm.html#PGTRGM-INDEX
    """
    literal = word.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return column.ilike(f"%{literal}%", escape="\\")
