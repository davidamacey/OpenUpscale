"""Parse episode filenames across all naming conventions used in Sample Programme.

Supported formats (discovered from actual NAS data):
    1. "Sample Programme - 101 - Pilot.avi"                  (S1-3, flat SXX YY)
    2. "Sample.Programme.S06E01.DVDRip.XviD-GROUP.avi"      (S6, dotted scene SxxExx)
    3. "S7E18 - Episode Title.avi"                        (S7, compact SxExx)
    4. "Sample Programme - 4x01 - Episode Title.avi"     (S4, SxNN with dashes)
    5. "Sample Programme - 8x01 - Episode Title.DVD.XviD.avi"   (S8, SxNN + scene tags)
    6. "Sample Programme 5-01 Episode Title.avi"   (S5, S-NN no dashes)
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path


@dataclass
class EpisodeInfo:
    path: Path
    season: int
    episode: int
    title: str
    show_name: str = ""

    @property
    def season_episode_str(self) -> str:
        return f"S{self.season:02d}E{self.episode:02d}"

    @property
    def sort_key(self) -> tuple[int, int]:
        return (self.season, self.episode)

    def __str__(self) -> str:
        title_part = f" - {self.title}" if self.title else ""
        return f"{self.season_episode_str}{title_part}"


# Pattern 1: "Sample Programme - 101 - Pilot"  (S1-3: flat SXX YY numeric, no x separator)
_PATTERN_FLAT = re.compile(
    r"(?P<show>.+?)\s*-\s*(?P<season>\d)(?P<episode>\d{2})\s*-\s*(?P<title>.+?)$",
    re.IGNORECASE,
)

# Pattern 2: "Sample.Programme.S06E01.DVDRip.XviD-GROUP" (S6: dotted scene SxxExx)
_PATTERN_SCENE = re.compile(
    r"(?P<show>.+?)[.\s]S(?P<season>\d{1,2})E(?P<episode>\d{1,2})(?:[.\s](?P<title>.+?))?$",
    re.IGNORECASE,
)

# Pattern 3: "S7E18 - Episode Title" (S7: compact SxExx)
_PATTERN_COMPACT = re.compile(
    r"S(?P<season>\d{1,2})E(?P<episode>\d{1,2})\s*-\s*(?P<title>.+?)$",
    re.IGNORECASE,
)

# Pattern 4: "Sample Programme - 4x01 - Title" or "Sample Programme - 8x01 - Title.DVD.XviD"
# Also handles double episodes: "Sample Programme - 4x22 & 23 - Title" (takes first episode number)
# (S4, S8: SxNN format with show name and dashes, optionally followed by scene tags)
_PATTERN_SxNN_DASHED = re.compile(
    r"(?P<show>.+?)\s*-\s*(?P<season>\d{1,2})x(?P<episode>\d{1,2})(?:\s*&\s*\d+)?\s*-\s*(?P<title>.+?)$",
    re.IGNORECASE,
)

# Pattern 5: "Sample Programme 5-01 Episode Title" (S5: S-NN no dashes)
_PATTERN_S_DASH_NN = re.compile(
    r"(?P<show>.+?)\s+(?P<season>\d{1,2})-(?P<episode>\d{2})\s+(?P<title>.+?)$",
    re.IGNORECASE,
)


def parse_episode(path: Path | str) -> EpisodeInfo | None:
    """Parse episode info from a filename.

    Returns None if the file does not match any known episode naming pattern.
    Tries patterns in order from most specific to least specific.
    """
    path = Path(path)
    stem = path.stem

    # Pattern 3: "S7E18 - Episode Title" — most unambiguous, try first
    m = _PATTERN_COMPACT.match(stem)
    if m:
        return EpisodeInfo(
            path=path,
            season=int(m.group("season")),
            episode=int(m.group("episode")),
            title=_clean_title(m.group("title") or ""),
        )

    # Pattern 2: "Sample.Programme.S06E01.DVDRip.XviD-GROUP" (dotted SxxExx)
    m = _PATTERN_SCENE.match(stem)
    if m:
        show = m.group("show").replace(".", " ").strip()
        title_raw = m.group("title") or ""
        title = _clean_scene_title(title_raw)
        return EpisodeInfo(
            path=path,
            season=int(m.group("season")),
            episode=int(m.group("episode")),
            title=title,
            show_name=show,
        )

    # Pattern 4: "Sample Programme - 4x01 - Title" / "Show - 8x01 - Title.DVD.XviD"
    m = _PATTERN_SxNN_DASHED.match(stem)
    if m:
        title_raw = m.group("title") or ""
        return EpisodeInfo(
            path=path,
            season=int(m.group("season")),
            episode=int(m.group("episode")),
            title=_clean_scene_title(title_raw),
            show_name=_clean_title(m.group("show")),
        )

    # Pattern 5: "Sample Programme 5-01 Episode Title"
    m = _PATTERN_S_DASH_NN.match(stem)
    if m:
        return EpisodeInfo(
            path=path,
            season=int(m.group("season")),
            episode=int(m.group("episode")),
            title=_clean_title(m.group("title") or ""),
            show_name=_clean_title(m.group("show")),
        )

    # Pattern 1: "Sample Programme - 101 - Pilot" (flat SXX YY, no x separator)
    m = _PATTERN_FLAT.match(stem)
    if m:
        return EpisodeInfo(
            path=path,
            season=int(m.group("season")),
            episode=int(m.group("episode")),
            title=_clean_title(m.group("title") or ""),
            show_name=_clean_title(m.group("show")),
        )

    return None


def _clean_title(s: str) -> str:
    return s.strip().strip("-").strip()


def _clean_scene_title(s: str) -> str:
    """Remove scene release tags from a title string.

    E.g. "DVDRip.XviD-GROUP" → ""
    """
    # Strip common scene tags
    scene_tags = re.compile(
        r"\b(DVDRip|BDRip|BluRay|XviD|x264|x265|HEVC|AAC|AC3|MP3"
        r"|GROUP|FQM|LOL|DIMENSION|PROPER|REPACK|INTERNAL"
        r"|720p|1080p|480p|576p)\b.*",
        re.IGNORECASE,
    )
    cleaned = scene_tags.sub("", s).replace(".", " ").strip().strip("-").strip()
    return cleaned


def discover_episodes(
    source_dir: Path | str,
    extensions: tuple[str, ...] = (".avi", ".mkv", ".mp4", ".ts", ".mov"),
    recursive: bool = True,
) -> list[EpisodeInfo]:
    """Walk source_dir and return all parseable episode files, sorted naturally.

    Files that cannot be parsed (no pattern match) are logged as warnings
    but included with season=0, episode=0 so they can still be processed.
    """
    import logging
    from natsort import natsorted

    log = logging.getLogger("upscaler.episode_parser")
    source_dir = Path(source_dir)

    if recursive:
        all_files = [
            f for f in source_dir.rglob("*") if f.suffix.lower() in extensions
        ]
    else:
        all_files = [
            f for f in source_dir.iterdir() if f.suffix.lower() in extensions
        ]

    # Natural sort by full path so seasons/episodes come out in order
    all_files = natsorted(all_files, key=str)

    episodes: list[EpisodeInfo] = []
    for f in all_files:
        info = parse_episode(f)
        if info is None:
            log.warning("Could not parse episode info from: %s — will process with no metadata", f.name)
            info = EpisodeInfo(path=f, season=0, episode=0, title=f.stem)
        episodes.append(info)

    log.info("Discovered %d episode files in %s", len(episodes), source_dir)
    return episodes
