"""What an indexed video is called, how it is found and where it stands in the list."""

from __future__ import annotations

from pathlib import PurePosixPath

from guessit import guessit

from app.services.plex_index import Art

# Folders whose file names follow the habits of film and television releases.
_GUESSED = {"tv": {"type": "episode"}, "movies": {"type": "movie"}}
MAX_NAME, MAX_SORT = 500, 1000


def _first(value: object) -> int | None:
    """A file with two episodes is listed under the first."""
    if isinstance(value, list):
        value = value[0] if value else None
    return value if isinstance(value, int) else None


def code(season: int | None, episode: int | None) -> str | None:
    if season is None or episode is None:
        return None
    return f"S{season} E{episode}"


def from_path(root: str, path: str) -> dict:
    """Read from the file's name and folders. https://guessit-io.github.io/guessit/"""
    options = _GUESSED.get(root)
    if options is None:
        return _row(path, None, None, None, None)
    guess = guessit(path, options)
    name = str(guess["title"]) if guess.get("title") else None
    if root == "movies":
        return _row(path, None, name, None, None)
    title = guess.get("episode_title")
    return _row(
        path,
        name,
        str(title) if title else None,
        _first(guess.get("season")),
        _first(guess.get("episode")),
    )


def from_art(path: str, art: Art) -> dict:
    return _row(path, art.show, art.title, art.season, art.episode)


def _row(
    path: str, show: str | None, title: str | None, season: int | None, episode: int | None
) -> dict:
    show, title = show and show[:MAX_NAME], title and title[:MAX_NAME]
    codes = []
    if season is not None and episode is not None:
        codes = [f"s{season}e{episode}", f"s{season:02}e{episode:02}", f"{season}x{episode:02}"]
    # A season without a number, such as the year of a cartoon, still sorts.
    number = f"{season or 0:05} {episode or 0:05}"
    first = show or title or PurePosixPath(path).name
    return {
        "show": show,
        "title": title,
        "season": season,
        "episode": episode,
        "search": " ".join(filter(None, [show, title, *codes, path])).lower(),
        "sort": f"{first} {number} {path}".lower()[:MAX_SORT],
    }
