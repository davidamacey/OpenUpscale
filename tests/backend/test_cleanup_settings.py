"""The clean-up around the model: from the form, a preset or a preview to the script."""

from __future__ import annotations

from pathlib import Path

from app.worker import library, previews, upscale
from conftest import job_body, queue_videos
from test_aspect import told
from test_previews import ask, get

MESSY = ["grain", "deblock", "grain"]
TIDY = ["deblock", "grain"]


def test_a_job_tells_the_script_and_keeps_it(client, context, monkeypatch):
    (job,) = queue_videos(client, cleanup=MESSY)
    assert job["cleanup"] == TIDY
    commands = told(monkeypatch)
    upscale.run_next(context)
    client.post(f"/api/jobs/{job['id']}/retry").raise_for_status()
    upscale.run_next(context)
    assert [c[c.index("--clean") + 1] for c in commands] == ["deblock,grain"] * 2


def test_it_is_off_unless_asked_and_other_filters_are_refused(client, context, monkeypatch):
    (job,) = queue_videos(client)
    assert job["cleanup"] == []
    offered = client.get("/api/options").json()["cleanups"]
    assert [item["value"] for item in offered] == ["deblock", "denoise", "dehalo", "grain"]
    assert not any(item["default"] for item in offered)
    assert (
        client.post("/api/jobs", json=job_body("Show/one.mkv", cleanup=["blur"])).status_code == 422
    )
    commands = told(monkeypatch)
    upscale.run_next(context)
    assert "--clean" not in commands[0]


def test_a_cleaned_file_is_another_file_that_the_index_knows(client, fake):
    context, _ = fake
    queue_videos(client)
    (cleaned,) = queue_videos(client, cleanup=TIDY, motion="bob", aspect="4:3")
    for _ in range(2):
        upscale.run_next(context)
    done = client.get(f"/api/jobs/{cleaned['id']}").json()
    assert done["output"] == "tv/Show/one.1080p.lanczos.bob.4x3.deblock-grain.mkv"
    found = library.MADE.match(Path(done["output"]).name)
    assert found and found[1] == "one"


def test_a_preset_keeps_it_and_one_video_can_go_without(client):
    own = {"name": "Old rips", "source_kind": "live-action", "engine": "lanczos", "cleanup": MESSY}
    made = client.post("/api/presets", json=own).json()
    assert made["cleanup"] == TIDY
    assert "deblock, grain" in made["summary"].lower()
    (job,) = queue_videos(client, preset_id=made["id"])
    assert job["cleanup"] == TIDY
    (job,) = queue_videos(client, preset_id=made["id"], cleanup=[])
    assert job["cleanup"] == []


def test_a_preview_shows_it_beside_the_plain_resize_and_queues_it(client, context, monkeypatch):
    monkeypatch.setenv("OPENUPSCALE_ENCODER", "x265")
    plain = {
        "preset_id": "plain-resize",
        "overrides": {"height": 480, "output_settings": {"quality": "best"}},
    }
    cleaned = {
        "preset_id": "plain-resize",
        "overrides": plain["overrides"] | {"cleanup": ["grain"]},
    }
    asked = ask(client, plain, cleaned)
    assert asked.status_code == 200, asked.text
    previews.run_waiting(context)
    shown = get(client, asked.json())
    assert shown["status"] == "done", shown["note"]
    assert [o["cleanup"] for o in shown["outputs"]] == [[], [], ["grain"]]
    # Grain costs bits.
    assert shown["outputs"][2]["size_bytes"]["low"] > shown["outputs"][1]["size_bytes"]["low"]
    url = f"/api/previews/{shown['id']}/outputs/{shown['outputs'][2]['id']}/queue"
    client.post(url, json={}).raise_for_status()
    assert client.get("/api/jobs").json()["items"][0]["cleanup"] == ["grain"]
