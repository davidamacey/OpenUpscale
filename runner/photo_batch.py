"""The photos of one `openupscale.sh photo`: what each result is called, which are done already, and what is said."""

from __future__ import annotations

import argparse
import os
import sys
import threading
from collections import Counter
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path, PurePath
from typing import Any

from photo_jobs import CLEANERS, SCALES, Job

from photos.formats import (
    DEFAULT_PHOTO_ENGINE,
    HEAD_BYTES,
    OUTPUT_FORMATS,
    PHOTO_EXTENSIONS,
    SUFFIXES,
    sniff,
)
from photos.metadata import Enhancement, MetadataError, enhancement_of

# Calls of ExifTool at once, which reads the history of each finished result.
LOOKERS = 8


def add_options(parser: argparse.ArgumentParser) -> None:
    group = parser.add_argument_group("with --list")
    group.add_argument("--list", type=Path, help="a file with three texts for each photo, each with a NUL after "
                       "it: its path here, its name below --output, and its path for people")  # fmt: skip
    group.add_argument("--output", type=Path)
    group.add_argument("--engine", default=DEFAULT_PHOTO_ENGINE)
    group.add_argument("--scale", type=int, choices=SCALES, default=2)
    group.add_argument("--clean", choices=tuple(CLEANERS))
    group.add_argument("--format", choices=OUTPUT_FORMATS, default="same")
    group.add_argument("--quality", type=int, default=95)
    group.add_argument("--no-location", action="store_true")
    group.add_argument("--dry-run", action="store_true")


@dataclass(frozen=True)
class Item:
    source: Path
    name: PurePath  # below the output folder, still with the extension of the source
    shown: str


def read_list(path: Path) -> list[Item]:
    texts = [os.fsdecode(text) for text in path.read_bytes().split(b"\0")[:-1]]
    items = (
        Item(Path(source), PurePath(name), shown)
        for source, name, shown in zip(texts[::3], texts[1::3], texts[2::3], strict=True)
    )
    # The same file can be given twice.
    return list(dict.fromkeys(items))


def stems(items: list[Item]) -> list[PurePath]:
    """The name of each result without what is added to all. Photos of one folder that differ only in their extension
    keep it, whether or not both are asked for now: the name of a result must not depend on that."""
    asked = Counter(item.name.with_suffix("") for item in items if is_photo(item.name))
    beside: dict[Path, Counter[str]] = {}
    found = []
    for item in items:
        folder = item.source.parent
        if folder not in beside:
            files = os.listdir(folder) if folder.is_dir() else []
            beside[folder] = Counter(
                PurePath(file).stem for file in files if file[0] != "." and is_photo(PurePath(file))
            )
        plain = item.name.with_suffix("")
        shared = asked[plain] > 1 or beside[folder][item.source.stem] > 1
        found.append(item.name if shared or not is_photo(item.name) else plain)
    return found


def is_photo(name: PurePath) -> bool:
    return name.suffix.lower() in PHOTO_EXTENSIONS


def for_people(text: str) -> str:
    """One line, whatever is in a file's name."""
    return "".join(
        char if char.isprintable() or "\udc80" <= char <= "\udcff" else "?" for char in text
    )


class Batch:
    def __init__(self, args: argparse.Namespace) -> None:
        for stream in (sys.stdout, sys.stderr):
            # A name can hold bytes that are no text.
            stream.reconfigure(encoding="utf-8", errors="surrogateescape")
        self._args = args
        self._items = read_list(args.list)
        self._shown = {str(number): item.shown for number, item in enumerate(self._items)}
        self._answered = self._done = self._skipped = 0
        self._failed: list[str] = []
        # Answers come from two threads.
        self._telling = threading.RLock()

    def jobs(self) -> Iterator[Job]:
        """Those that are still to be done. The others are answered here."""
        taken: set[Path] = set()
        wanted: list[Job] = []
        for number, (item, stem) in enumerate(zip(self._items, stems(self._items), strict=True)):
            args = self._args
            job = Job(
                str(number), item.source, args.output / f"{stem}.{args.scale}x.{args.engine}",
                args.engine, args.scale, args.clean, args.format, args.quality, not args.no_location,
            )  # fmt: skip
            if job.target in taken:
                self._fail(
                    job.id, "another photo of this run gets the same name: choose another -o for it"
                )
                continue
            taken.add(job.target)
            wanted.append(job)
        # In the order of the list, and only so far ahead as there are threads.
        with ThreadPoolExecutor(LOOKERS) as pool:
            for job, (there, made) in zip(wanted, pool.map(finished, wanted), strict=True):
                if there:
                    self._report(job, there, made)
                elif self._args.dry_run:
                    self._say(f"plan: {self._shown[job.id]} -> {self._below(job.target)}.*")
                else:
                    yield job

    def tell(self, row: dict[str, Any]) -> None:
        with self._telling:
            self._tell(row)

    def _tell(self, row: dict[str, Any]) -> None:
        if row["state"] == "failed":
            self._fail(row["id"], row["note"])
        elif row["state"] == "done":
            self._done += 1
            made = self._below(Path(row["target"]))
            self._say(f"{self._count()} done in {row['seconds']:.1f} s: {made}")
            if row["note"]:
                self._say(f"note: {self._shown[row['id']]}: {row['note']}")

    def finish(self) -> int:
        """The last lines, and the exit code."""
        if self._args.dry_run:
            return 1 if self._failed else 0
        self._say(f"{self._done} done, {self._skipped} there already, {len(self._failed)} failed")
        if not self._failed:
            return 0
        sys.stderr.write(f"error: {len(self._failed)} of {len(self._items)} photos failed:\n")
        sys.stderr.writelines(f"  {line}\n" for line in self._failed)
        return 1

    def _report(self, job: Job, there: Path, made: Enhancement | None) -> None:
        """The file is there already. Say so, and say when it is not what was asked for now."""
        old = parts(made.settings) if made else {}
        try:
            new = parts(job.settings(there.suffix))
        except OSError as error:
            self._fail(job.id, str(error))
            return
        if old and old.get("source") != new["source"]:
            self._fail(
                job.id, f"{self._below(there)} was made from another photo: choose another -o"
            )
            return
        with self._telling:
            self._skipped += 1
            self._say(f"{self._count()} skip (already done): {self._below(there)}")
            if old and old != new:
                said = ", ".join(
                    f"{name} {value}" for name, value in old.items() if name != "source"
                )
                self._say(
                    f"note: it was made with other settings ({said}): move it to make it again"
                )

    def _fail(self, number: str, note: str) -> None:
        line = f"{self._shown[number]}: {note}"
        with self._telling:
            self._failed.append(for_people(line))
            self._say(f"{self._count()} failed: {line}", sys.stderr)

    def _count(self) -> str:
        self._answered += 1
        return f"[{self._answered}/{len(self._items)}]"

    def _below(self, path: Path) -> str:
        return os.fspath(path.relative_to(self._args.output))

    def _say(self, line: str, stream: Any = None) -> None:
        stream = stream or sys.stdout
        stream.write(for_people(line) + "\n")
        stream.flush()


def parts(settings: str) -> dict[str, str]:
    """Job.settings() again as names and values."""
    return dict(part.split("=", 1) for part in settings.split("; ") if "=" in part)


def finished(job: Job) -> tuple[Path | None, Enhancement | None]:
    """The result that is there under the name that this job would give it, and how it was made."""
    there = result_of(job)
    try:
        return there, enhancement_of(there) if there else None
    except MetadataError:
        return there, None


def result_of(job: Job) -> Path | None:
    suffixes = tuple(SUFFIXES.values()) if job.format == "same" else (SUFFIXES[job.format],)
    there = [suffix for suffix in suffixes if os.path.lexists(job.named(suffix))]
    if there and job.format == "same":
        try:
            with job.source.open("rb") as file:
                kept = SUFFIXES.get(sniff(file.read(HEAD_BYTES)) or "")
        except OSError:
            return None
        # HEIC, WebP and AVIF become one of two, and only their header says which.
        there = [suffix for suffix in there if suffix == kept or (not kept and suffix != ".tif")]
    return job.named(there[0]) if there else None
