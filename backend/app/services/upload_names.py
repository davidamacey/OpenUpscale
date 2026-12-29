"""Where an uploaded file goes in the folder of its set. The browser's name is only text, and may be anything."""

from __future__ import annotations

import unicodedata
from pathlib import PurePosixPath

MAX_PART_BYTES = 180
MAX_LEVELS = 6
NAMELESS = "file"
# Invisible, but part of how some languages and emoji are written.
JOINERS = "\u200c\u200d"


def _plain(char: str) -> str:
    """A space is the only blank, and nothing is hidden or a control character."""
    kind = unicodedata.category(char)
    if kind == "Zs":
        return " "
    return char if char in JOINERS or (char != "\\" and kind[0] not in "CZ") else "_"


def _part(name: str) -> str:
    """One folder or file name."""
    text = "".join(map(_plain, name)).strip()
    if text.startswith("."):
        text = "_" + text.lstrip(".")
    suffix = PurePosixPath(text).suffix
    if len(text.encode()) <= MAX_PART_BYTES:
        return text
    # A very long ending is not one.
    suffix = suffix if len(suffix.encode()) <= 16 else ""
    stem = text.removesuffix(suffix).encode()[: MAX_PART_BYTES - len(suffix.encode())]
    return stem.decode(errors="ignore").rstrip() + suffix


def safe_path(name: str) -> PurePosixPath:
    """Below the folder of the set, at most MAX_LEVELS deep, whatever the name was."""
    parts: list[str] = []
    for part in unicodedata.normalize("NFC", name).split("/"):
        if part == "..":
            parts = parts[:-1]
        elif part not in ("", ".") and (cleaned := _part(part)):
            parts.append(cleaned)
    parts = parts or [NAMELESS]
    return PurePosixPath(*parts[: MAX_LEVELS - 1][: len(parts) - 1], parts[-1])


def numbered(path: PurePosixPath, number: int | str) -> str:
    """For a second file of the same name."""
    return str(path.with_name(f"{path.stem} ({number}){path.suffix}"))
