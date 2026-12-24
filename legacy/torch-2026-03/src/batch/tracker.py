"""SQLite-based progress tracker for batch episode processing.

Provides resumability: on restart, 'processing' episodes are reset to 'pending'
and 'done' episodes are skipped. Failed episodes can be retried with --retry-failed.

Schema
------
episodes table:
    id              INTEGER PRIMARY KEY
    input_path      TEXT UNIQUE         -- absolute path to source file
    output_path     TEXT                -- absolute path to output file
    status          TEXT                -- pending|processing|done|failed|skipped
    started_at      TEXT                -- ISO 8601 timestamp
    completed_at    TEXT                -- ISO 8601 timestamp
    duration_s      REAL                -- processing time in seconds
    error_msg       TEXT                -- error message if failed
    frame_count     INTEGER             -- frames in source
    input_resolution TEXT               -- e.g. "640x480"
    output_resolution TEXT              -- e.g. "1920x1080"
    season          INTEGER
    episode         INTEGER
    show_name       TEXT
"""

from __future__ import annotations

import logging
import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator

logger = logging.getLogger("upscaler.batch.tracker")

_SCHEMA = """
CREATE TABLE IF NOT EXISTS episodes (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    input_path        TEXT UNIQUE NOT NULL,
    output_path       TEXT,
    status            TEXT NOT NULL DEFAULT 'pending',
    started_at        TEXT,
    completed_at      TEXT,
    duration_s        REAL,
    error_msg         TEXT,
    frame_count       INTEGER,
    input_resolution  TEXT,
    output_resolution TEXT,
    season            INTEGER,
    episode           INTEGER,
    show_name         TEXT
);

CREATE INDEX IF NOT EXISTS idx_status ON episodes (status);
CREATE INDEX IF NOT EXISTS idx_show ON episodes (show_name, season, episode);
"""

STATUS_PENDING = "pending"
STATUS_PROCESSING = "processing"
STATUS_DONE = "done"
STATUS_FAILED = "failed"
STATUS_SKIPPED = "skipped"


@dataclass
class EpisodeRecord:
    id: int
    input_path: str
    output_path: str | None
    status: str
    started_at: str | None
    completed_at: str | None
    duration_s: float | None
    error_msg: str | None
    frame_count: int | None
    input_resolution: str | None
    output_resolution: str | None
    season: int | None
    episode: int | None
    show_name: str | None

    @property
    def input(self) -> Path:
        return Path(self.input_path)

    @property
    def season_episode(self) -> str:
        if self.season and self.episode:
            return f"S{self.season:02d}E{self.episode:02d}"
        return "UNKNOWN"


class ProgressTracker:
    """Thread-safe SQLite tracker for episode processing progress."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path)
        self._init_db()
        self._reset_interrupted()

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.executescript(_SCHEMA)
        logger.debug("Tracker DB: %s", self.db_path)

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(
            self.db_path,
            timeout=30,
            isolation_level=None,  # autocommit for WAL mode
        )
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")
        try:
            yield conn
        finally:
            conn.close()

    def _reset_interrupted(self) -> None:
        """Reset episodes that were 'processing' when the last run was interrupted."""
        with self._connect() as conn:
            conn.execute("BEGIN")
            result = conn.execute(
                "UPDATE episodes SET status=? WHERE status=?",
                (STATUS_PENDING, STATUS_PROCESSING),
            )
            if result.rowcount > 0:
                logger.warning(
                    "Reset %d interrupted episodes back to 'pending'",
                    result.rowcount,
                )
            conn.execute("COMMIT")

    # ── Registration ─────────────────────────────────────────────────────────

    def register(
        self,
        input_path: Path,
        output_path: Path | None = None,
        *,
        season: int | None = None,
        episode: int | None = None,
        show_name: str | None = None,
        skip_if_exists: bool = True,
    ) -> None:
        """Register an episode in the tracker (idempotent)."""
        with self._connect() as conn:
            conn.execute("BEGIN")
            existing = conn.execute(
                "SELECT id, status FROM episodes WHERE input_path=?",
                (str(input_path),),
            ).fetchone()

            if existing and skip_if_exists:
                return  # Already registered, don't overwrite

            conn.execute(
                """INSERT INTO episodes
                   (input_path, output_path, status, season, episode, show_name)
                   VALUES (?, ?, ?, ?, ?, ?)
                   ON CONFLICT(input_path) DO NOTHING""",
                (
                    str(input_path),
                    str(output_path) if output_path else None,
                    STATUS_PENDING,
                    season,
                    episode,
                    show_name,
                ),
            )
            conn.execute("COMMIT")

    def register_batch(self, episodes: list[dict]) -> int:
        """Register many episodes at once. Returns count of newly registered."""
        with self._connect() as conn:
            conn.execute("BEGIN")
            count = 0
            for ep in episodes:
                result = conn.execute(
                    """INSERT OR IGNORE INTO episodes
                       (input_path, output_path, status, season, episode, show_name)
                       VALUES (?, ?, ?, ?, ?, ?)""",
                    (
                        str(ep["input_path"]),
                        str(ep.get("output_path", "")),
                        STATUS_PENDING,
                        ep.get("season"),
                        ep.get("episode"),
                        ep.get("show_name"),
                    ),
                )
                count += result.rowcount
            conn.execute("COMMIT")
        logger.info("Registered %d new episodes (of %d total)", count, len(episodes))
        return count

    # ── Status updates ───────────────────────────────────────────────────────

    def mark_processing(self, input_path: Path) -> None:
        now = _now()
        with self._connect() as conn:
            conn.execute("BEGIN")
            conn.execute(
                "UPDATE episodes SET status=?, started_at=? WHERE input_path=?",
                (STATUS_PROCESSING, now, str(input_path)),
            )
            conn.execute("COMMIT")

    def mark_done(
        self,
        input_path: Path,
        *,
        output_path: Path | None = None,
        duration_s: float | None = None,
        frame_count: int | None = None,
        input_resolution: str | None = None,
        output_resolution: str | None = None,
    ) -> None:
        now = _now()
        with self._connect() as conn:
            conn.execute("BEGIN")
            conn.execute(
                """UPDATE episodes SET
                   status=?, completed_at=?, duration_s=?,
                   output_path=?, frame_count=?,
                   input_resolution=?, output_resolution=?,
                   error_msg=NULL
                   WHERE input_path=?""",
                (
                    STATUS_DONE, now, duration_s,
                    str(output_path) if output_path else None,
                    frame_count, input_resolution, output_resolution,
                    str(input_path),
                ),
            )
            conn.execute("COMMIT")

    def mark_failed(self, input_path: Path, error: str) -> None:
        now = _now()
        with self._connect() as conn:
            conn.execute("BEGIN")
            conn.execute(
                "UPDATE episodes SET status=?, completed_at=?, error_msg=? WHERE input_path=?",
                (STATUS_FAILED, now, error[:2000], str(input_path)),
            )
            conn.execute("COMMIT")

    def mark_skipped(self, input_path: Path, reason: str = "") -> None:
        with self._connect() as conn:
            conn.execute("BEGIN")
            conn.execute(
                "UPDATE episodes SET status=?, error_msg=? WHERE input_path=?",
                (STATUS_SKIPPED, reason, str(input_path)),
            )
            conn.execute("COMMIT")

    # ── Queries ───────────────────────────────────────────────────────────────

    def get_pending(self) -> list[EpisodeRecord]:
        """Return all pending episodes, ordered by season and episode."""
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM episodes WHERE status=? ORDER BY show_name, season, episode, id",
                (STATUS_PENDING,),
            ).fetchall()
        return [_row_to_record(r) for r in rows]

    def get_failed(self) -> list[EpisodeRecord]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM episodes WHERE status=? ORDER BY id",
                (STATUS_FAILED,),
            ).fetchall()
        return [_row_to_record(r) for r in rows]

    def retry_failed(self) -> int:
        """Reset all failed episodes to pending. Returns count reset."""
        with self._connect() as conn:
            conn.execute("BEGIN")
            result = conn.execute(
                "UPDATE episodes SET status=?, error_msg=NULL WHERE status=?",
                (STATUS_PENDING, STATUS_FAILED),
            )
            conn.execute("COMMIT")
        return result.rowcount

    def summary(self) -> dict[str, int]:
        """Return status counts."""
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT status, COUNT(*) as count FROM episodes GROUP BY status"
            ).fetchall()
        return {r["status"]: r["count"] for r in rows}

    def print_summary(self) -> None:
        """Print a rich summary table."""
        from rich.console import Console
        from rich.table import Table

        totals = self.summary()
        total = sum(totals.values())

        console = Console()
        table = Table(title="Batch Progress", show_header=True)
        table.add_column("Status", style="bold")
        table.add_column("Count", justify="right")
        table.add_column("Pct", justify="right")

        status_colors = {
            STATUS_DONE: "green",
            STATUS_PENDING: "yellow",
            STATUS_PROCESSING: "blue",
            STATUS_FAILED: "red",
            STATUS_SKIPPED: "dim",
        }

        for status in [STATUS_DONE, STATUS_PENDING, STATUS_FAILED, STATUS_SKIPPED]:
            count = totals.get(status, 0)
            pct = f"{count/total*100:.1f}%" if total > 0 else "—"
            color = status_colors.get(status, "white")
            table.add_row(f"[{color}]{status}[/{color}]", str(count), pct)

        table.add_section()
        table.add_row("[bold]Total[/bold]", str(total), "100%")

        console.print(table)

        # Print failed episodes with errors
        failed = self.get_failed()
        if failed:
            console.print(f"\n[red]Failed episodes ({len(failed)}):[/red]")
            for ep in failed:
                console.print(f"  {ep.season_episode} — {Path(ep.input_path).name}")
                if ep.error_msg:
                    console.print(f"    [dim]{ep.error_msg[:120]}[/dim]")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _row_to_record(row: sqlite3.Row) -> EpisodeRecord:
    return EpisodeRecord(**dict(row))
