"""Match a path below a media root to what Plex knows, which sees the same files elsewhere."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass


@dataclass(frozen=True)
class Art:
    """What Plex says about one video, show or movie."""

    title: str
    subtitle: str | None
    summary: str | None
    thumb: str | None
    poster: bool
    show: str | None = None
    season: int | None = None
    episode: int | None = None


def split(path: str) -> tuple[str, ...]:
    """The components of a POSIX or Windows path."""
    return tuple(part for part in path.replace("\\", "/").split("/") if part)


def _shared(left: tuple[str, ...], right: tuple[str, ...]) -> int:
    count = 0
    for a, b in zip(left, right, strict=False):
        if a != b:
            break
        count += 1
    return count


class SuffixIndex:
    def __init__(self) -> None:
        # last component -> whole path, last component first -> everything known under it
        self._by_name: dict[str, dict[tuple[str, ...], set[Art]]] = defaultdict(dict)

    def add(self, parts: tuple[str, ...], art: Art) -> None:
        if parts:
            self._by_name[parts[-1]].setdefault(parts[::-1], set()).add(art)

    def match(self, parts: tuple[str, ...]) -> Art | None:
        """The one title whose path shares the longest ending with parts.

        At least two components must agree (or the whole of a single one), and a tie between
        different titles matches nothing: a folder holding several shows is none of them.
        """
        if not parts:
            return None
        wanted = parts[::-1]
        best, found = 0, set()
        for known, arts in self._by_name.get(wanted[0], {}).items():
            count = _shared(known, wanted)
            if count > best:
                best, found = count, set(arts)
            elif count == best:
                found |= arts
        if best < min(2, len(wanted)) or len({(a.title, a.subtitle) for a in found}) != 1:
            return None
        return min(found, key=lambda art: art.thumb or "")
