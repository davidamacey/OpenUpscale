"""Settings suggested for a video from what was measured of it, always with the reason and never applied."""

from __future__ import annotations

import json
import os
from datetime import timedelta

import pytest
from app.models import MediaScan, utcnow
from app.services import suggestions
from app.worker import process, recover, source_scan
from sqlalchemy import select

VIDEO = {"root": "tv", "path": "Show/one.mkv"}
FINE = {"motion": "progressive", "blockiness": 1.2, "noise": 0.4, "colour": 9.0}


def look(client) -> dict:
    return client.get("/api/media/scan", params=VIDEO).json()


def ask(client) -> dict:
    answer = client.post("/api/media/scan", json=VIDEO)
    assert answer.status_code == 200, answer.text
    return answer.json()


@pytest.fixture
def measured(monkeypatch):
    """Commands that answer at once, and what they were."""
    commands = []

    def run(command, **_options):
        commands.append(command)
        if "grader.source" in command:
            numbers = {name: FINE[name] for name in ("blockiness", "noise", "colour")}
            return process.Done(0, json.dumps(numbers | {"blockiness": 3.1}))
        return process.Done(0, "note: something\nprogressive tff\n")

    monkeypatch.setattr(process, "run", run)
    return commands


def test_it_is_asked_for_read_by_the_worker_and_shown(client, context, queue):
    assert look(client) == {"status": "idle", "note": None, "suggestion": None}
    assert ask(client)["status"] == "queued"
    assert ask(client)["status"] == "queued"
    assert queue.sent == [("scans",)]
    source_scan.run_waiting(context)
    shown = look(client)
    assert (shown["status"], shown["note"]) == ("done", None)
    assert shown["suggestion"]["preset_id"] == "live-action"
    assert shown["suggestion"]["reasons"]
    assert client.get("/api/jobs").json()["items"] == []


def test_a_video_is_read_again_only_when_it_has_changed(client, context, queue, measured):
    ask(client)
    source_scan.run_waiting(context)
    assert ask(client)["suggestion"]["cleanup"] == ["deblock"]
    assert len(queue.sent) == 1
    os.utime(context.settings.media_dir / "tv/Show/one.mkv", (1, 1))
    assert look(client)["status"] == "idle"
    assert ask(client)["status"] == "queued"
    assert len(measured) == 2


def test_one_that_cannot_be_read_says_so_and_can_be_tried_again(client, context, monkeypatch):
    monkeypatch.setattr(process, "run", lambda *_, **__: process.Done(1, "boom"))
    ask(client)
    source_scan.run_waiting(context)
    shown = look(client)
    assert (shown["status"], shown["suggestion"]) == ("failed", None)
    assert "could not be read" in shown["note"]
    assert ask(client)["status"] == "queued"


def test_a_scan_that_lost_its_worker_or_its_message_is_found(client, context, queue):
    ask(client)
    with context.sessions.begin() as session:
        row = session.scalars(select(MediaScan)).one()
        row.status, row.heartbeat_at = "running", utcnow() - timedelta(hours=1)
    queue.sent.clear()
    recover.downloader(context, queue, utcnow() - timedelta(minutes=2))
    assert look(client)["status"] == "queued"
    assert ("scans",) in queue.sent


def test_only_videos_of_the_media_folders_are_read(client):
    for path in ("../../secret.mkv", "Show"):
        assert client.post("/api/media/scan", json=VIDEO | {"path": path}).status_code == 400
        assert client.get("/api/media/scan", params=VIDEO | {"path": path}).status_code == 400


@pytest.mark.parametrize(
    ("root", "found", "preset", "cleanup"),
    [
        ("tv", {}, "live-action", []),
        ("movies", {}, "film", []),
        ("home", {}, "home-video", []),
        ("tv", {"motion": "bob"}, "interlaced", []),
        ("tv", {"motion": "ivtc"}, "live-action", []),
        # A camcorder is interlaced too, and its preset is made for it.
        ("home", {"motion": "bob"}, "home-video", []),
        ("tv", {"colour": 0.2}, "black-and-white", []),
        ("tv", {"blockiness": 2.8}, "live-action", ["deblock"]),
        ("tv", {"noise": 0.95}, "live-action", ["denoise"]),
        ("movies", {"noise": 0.95, "blockiness": 2.8, "colour": 0.0}, "black-and-white",
         ["deblock", "denoise"]),
        ("tv", {"noise": None, "blockiness": None, "colour": None}, "live-action", []),
    ],
)  # fmt: skip
def test_what_is_suggested(root, found, preset, cleanup):
    made = suggestions.suggest(root, FINE | found)
    assert (made.preset_id, made.cleanup) == (preset, cleanup)
    # One reason for the preset, one for each step, and what cannot be told.
    assert len(made.reasons) >= 2 + len(cleanup)
    assert any("cartoon" in reason for reason in made.reasons)
