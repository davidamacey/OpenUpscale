"""Presets: the judged model goes before the suggestion, and what is queued no longer changes with them."""

from __future__ import annotations

import pytest
from app.services import presets
from conftest import job_body, queue_videos

OWN = {"name": "My shows", "source_kind": "live-action", "height": 720}


def preset(client, preset_id: str) -> dict:
    return next(row for row in client.get("/api/presets").json() if row["id"] == preset_id)


def queue_one(client, **asked) -> dict:
    return queue_videos(client, on_existing="keep_both", **asked)[0]


def test_the_model_judged_best_goes_before_the_suggestion(client):
    before = preset(client, "film")
    assert (before["uses"], before["basis_label"]) == ("span", "Suggested, not judged yet")
    client.put("/api/profiles/film", json={"engine": "vsr"}).raise_for_status()
    after = preset(client, "film")
    assert (after["uses"], after["basis_label"]) == ("vsr", "Judged best by you")
    assert after["summary"] == "NVIDIA VSR high to 1080p, HEVC (H.265) in MKV"
    job = queue_one(client, preset_id="film")
    assert (job["engine"], job["height"], job["preset"]) == ("vsr", 1080, "Film")
    # A choice for film says nothing about the others, nor about the plain resize.
    assert queue_one(client, preset_id="live-action")["engine"] == "span"
    assert queue_one(client, preset_id="plain-resize")["engine"] == "lanczos"


def test_the_summary_is_of_what_was_chosen(client):
    chosen = {"engine": "lanczos", "height": 720, "output_settings": {"codec": "h264"}}
    answer = client.post("/api/presets/film/summary", json=chosen)
    assert answer.json() == {"summary": "Plain resize to 720p, H.264 in MKV"}


def test_what_the_person_changes_goes_before_the_preset(client):
    settings = {"codec": "h264", "container": "mp4"}
    job = queue_one(
        client,
        preset_id="home-video",
        overrides={"engine": "lanczos", "height": 480, "output_settings": settings},
    )
    assert (job["engine"], job["height"], job["motion"]) == ("lanczos", 480, "auto")
    assert job["output_settings"]["container"] == "mp4"


def test_a_model_that_is_missing_is_named(client, queue):
    assert preset(client, "cartoon")["installed"] is False
    answer = client.post("/api/jobs", json=job_body("Show/one.mkv", preset_id="cartoon"))
    assert (answer.status_code, answer.json()["detail"]) == (
        400,
        "Real-ESRGAN anime video is not downloaded yet",
    )
    assert queue.sent == []


def test_a_saved_preset_changes_and_goes_without_touching_queued_work(client):
    made = client.post("/api/presets", json=OWN).json()
    assert (made["built_in"], made["engine"], made["uses"]) == (False, None, "span")
    job = queue_one(client, preset_id=made["id"])
    assert (job["height"], job["preset"]) == (720, "My shows")
    changed = {**OWN, "name": "Shows", "height": 480, "engine": "lanczos"}
    answer = client.put(f"/api/presets/{made['id']}", json=changed)
    assert (answer.json()["uses"], answer.json()["basis"]) == ("lanczos", "chosen")
    assert client.delete(f"/api/presets/{made['id']}").status_code == 204
    kept = client.get(f"/api/jobs/{job['id']}").json()
    assert (kept["height"], kept["engine"], kept["preset"]) == (720, "span", "My shows")
    gone = client.post("/api/jobs", json=job_body("Show/one.mkv", preset_id=made["id"]))
    assert gone.status_code == 404


def test_built_in_presets_cannot_be_changed_and_names_are_unique(client):
    for answer in (client.put("/api/presets/film", json=OWN), client.delete("/api/presets/film")):
        assert (answer.status_code, "save a copy" in answer.json()["detail"]) == (409, True)
    assert client.post("/api/presets", json={**OWN, "name": "FILM"}).status_code == 409
    first = client.post("/api/presets", json=OWN).json()
    assert client.post("/api/presets", json=OWN).status_code == 409
    other = client.post("/api/presets", json={**OWN, "name": "Other"}).json()
    assert client.put(f"/api/presets/{other['id']}", json=OWN).status_code == 409
    assert client.put(f"/api/presets/{first['id']}", json=OWN).status_code == 200
    assert client.delete("/api/presets/nonsense").status_code == 404


@pytest.mark.parametrize(
    "wrong",
    [
        {"source_kind": None},
        {"name": "   "},
        {"output_settings": {"codec": "h264", "bit_depth": 10}},
        {"height": 999},
    ],
)
def test_a_preset_that_cannot_work_is_refused(client, wrong):
    assert client.post("/api/presets", json={**OWN, **wrong}).status_code == 422


def test_an_unknown_model_and_too_many_presets_are_refused(client, monkeypatch):
    unknown = client.post("/api/presets", json={**OWN, "engine": "nope"})
    assert (unknown.status_code, unknown.json()["detail"]) == (400, "unknown engine: nope")
    monkeypatch.setattr(presets, "MAX_OWN", 1)
    assert client.post("/api/presets", json=OWN).status_code == 200
    full = client.post("/api/presets", json={**OWN, "name": "Second"})
    assert (full.status_code, "delete one first" in full.json()["detail"]) == (409, True)


def test_every_kind_of_source_has_a_built_in_preset(client):
    kinds = [choice["value"] for choice in client.get("/api/options").json()["source_kinds"]]
    built_in = [row["source_kind"] for row in client.get("/api/presets").json()]
    assert sorted(kinds) == sorted(kind for kind in built_in if kind)


def test_a_wrong_preset_file_stops_the_start(monkeypatch, tmp_path):
    wrong = tmp_path / "presets.toml"
    wrong.write_text('[[preset]]\nid = "x"\nname = "X"\nengine = "nope"\nheight = 1080\n')
    monkeypatch.setattr(presets, "FILE", wrong)
    presets.built_in.cache_clear()
    try:
        with pytest.raises(ValueError, match="nope"):
            presets.built_in()
    finally:
        presets.built_in.cache_clear()
