"""Which file each source becomes, and what is there or being made already: the same for videos and photos."""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass
from itertools import batched, count
from pathlib import Path, PurePosixPath

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import Settings
from app.models import Job
from app.repositories import jobs as repo
from app.services.errors import Conflict

LOOKED_UP_AT_ONCE = 500
# What a file system holds in one name, in bytes.
MAX_NAME_BYTES = 255


@dataclass(frozen=True)
class Target:
    """A finished file, relative to the output folder. A second one gets a number before the ending."""

    name: str
    # With its dot.
    ending: str

    def numbered(self, number: int) -> str:
        return f"{self.name}{f' ({number})' if number > 1 else ''}{self.ending}"

    @property
    def fits(self) -> bool:
        """With room for the number of a second file of the same source."""
        return len(PurePosixPath(self.numbered(99)).name.encode()) <= MAX_NAME_BYTES


def stems(base: Path, found: list[str], kind: re.Pattern[str]) -> dict[str, str]:
    """The name of each source without its extension. Those of one folder that differ only in it keep it, so that they
    do not overwrite each other."""
    shared: Counter[str] = Counter()
    for folder in {PurePosixPath(path).parent for path in found}:
        shared.update(
            str(folder / PurePosixPath(sibling.name).stem)
            for sibling in (base / folder).iterdir()
            if kind.search(sibling.name)
        )
    result = {}
    for path in found:
        source = PurePosixPath(path)
        alone = shared[str(source.parent / source.stem)] < 2
        result[path] = source.stem if alone else source.name
    return result


def _live(session: Session, targets: list[str]) -> dict[str, Job]:
    found = {}
    for some in batched(targets, LOOKED_UP_AT_ONCE):
        found |= repo.live_by_targets(session, list(some))
    return found


def placed[S](
    session: Session,
    settings: Settings,
    targets: Mapping[S, Target],
    keep_both: bool,
    same: Callable[[Job], bool],
) -> Iterator[tuple[S, str, Job | None]]:
    """(source, output file, the job that is making it already). A source whose finished file is there is left out, or
    with keep_both gets the first name that is free. Same: whether a job makes what is asked for now."""
    for number in count(1):
        live = _live(session, [target.numbered(number) for target in targets.values()])
        again = {}
        for source, wanted in targets.items():
            target = wanted.numbered(number)
            job = live.get(target)
            if keep_both and job and not same(job):
                again[source] = wanted
            elif job or not (settings.output_dir / target).exists():
                yield source, target, job
            elif keep_both:
                again[source] = wanted
        if not again:
            return
        targets = again


def commit(session: Session) -> None:
    """Of new jobs: two requests at once can want the same file."""
    try:
        session.commit()
    except IntegrityError as error:
        session.rollback()
        raise Conflict("the same file was queued at the same moment, try again") from error
