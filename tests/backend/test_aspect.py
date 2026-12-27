"""The shape of the picture, for files that have it wrong: from the form to the script."""

from __future__ import annotations

from pathlib import Path

import pytest
from app.worker import library, previews, process, upscale
from conftest import job_body, queue_videos
from test_previews import ask, get
from test_worker_render import streams

WIDE = {"preset_id": "plain-resize", "overrides": {"height": 480, "aspect": "16:9"}}


def told(monkeypatch) -> list[list[str]]:
    """The commands of the script. Each one fails."""
    commands: list[list[str]] = []

    def run(command, **_options):
        commands.append(command)
        return process.Done(1, "error: no")

    monkeypatch.setattr(process, "run", run)
    return commands


def test_a_job_tells_the_script_its_shape_and_keeps_it(client, context, monkeypatch):
    (job,) = queue_videos(client, aspect="4:3")
    assert job["aspect"] == "4:3"
    commands = told(monkeypatch)
    upscale.run_next(context)
    client.post(f"/api/jobs/{job['id']}/retry").raise_for_status()
    upscale.run_next(context)
    assert [command[command.index("--aspect") + 1] for command in commands] == ["4:3", "4:3"]


def test_the_file_decides_unless_told_otherwise_and_other_shapes_are_refused(client):
    (job,) = queue_videos(client)
    assert job["aspect"] == "source"
    shapes = {
        item["value"]: item["default"] for item in client.get("/api/options").json()["aspects"]
    }
    assert shapes == {"source": True, "4:3": False, "16:9": False}
    assert client.post("/api/jobs", json=job_body("Show/one.mkv", aspect="5:4")).status_code == 422


def test_another_shape_is_another_file_that_the_index_knows_as_an_upscale(client, fake):
    context, _ = fake
    queue_videos(client)
    (wide,) = queue_videos(client, aspect="16:9", motion="bob")
    for _ in range(2):
        upscale.run_next(context)
    done = client.get(f"/api/jobs/{wide['id']}").json()
    assert done["output"] == "tv/Show/one.1080p.lanczos.bob.16x9.mkv"
    found = library.MADE.match(Path(done["output"]).name)
    assert found and found[1] == "one"


def test_a_preset_keeps_the_shape(client):
    own = {"name": "Reruns", "source_kind": "live-action", "engine": "lanczos", "aspect": "4:3"}
    made = client.post("/api/presets", json=own).json()
    assert (made["aspect"], "4:3" in made["summary"]) == ("4:3", True)
    (job,) = queue_videos(client, preset_id=made["id"])
    assert job["aspect"] == "4:3"


def test_a_preview_shows_the_shape_and_queues_it(client, context, monkeypatch):
    monkeypatch.setenv("OPENUPSCALE_ENCODER", "x265")
    asked = ask(client, WIDE)
    assert asked.status_code == 200, asked.text
    previews.run_waiting(context)
    shown = get(client, asked.json())
    assert (shown["status"], [o["aspect"] for o in shown["outputs"]]) == ("done", ["16:9"] * 2)
    path = context.settings.work_dir / "check.mp4"
    path.write_bytes(client.get(shown["outputs"][1]["video_url"]).content)
    assert streams(path)["video"]["width"] == pytest.approx(480 * 16 / 9, abs=2)
    url = f"/api/previews/{shown['id']}/outputs/{shown['outputs'][1]['id']}/queue"
    client.post(url, json={}).raise_for_status()
    assert client.get("/api/jobs").json()["items"][0]["aspect"] == "16:9"
