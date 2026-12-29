"""Models that the owner added: offered like the others once their files are in own/ in the model store."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from conftest import job_body, queue_videos

OWN = "own-secret-sauce"
NAME = "Secret Sauce"
WEIGHTS = b"weights"


def add(settings, engine: str = OWN, **changes) -> Path:
    """As runner/add_model.py leaves them."""
    folder = settings.model_store_dir / "own"
    folder.mkdir(exist_ok=True)
    about = {
        "name": NAME, "licence": "CC-BY-4.0", "source": "https://example.org/sauce", "scale": 2,
        "cost": "light", "size_bytes": len(WEIGHTS), "sha256": "0" * 64, "architecture": "SPAN",
        "fps": 30.5,
    }  # fmt: skip
    (folder / f"{engine}.safetensors").write_bytes(WEIGHTS)
    (folder / f"{engine}.json").write_text(json.dumps(about | changes))
    return folder


def shown(client) -> dict[str, dict]:
    return {e["id"]: e for e in client.get("/api/engines").json() if e["id"].startswith("own")}


def blind_round(client) -> dict:
    body = {
        "name": "pilot", "source_kind": "live-action", "held_out": False,
        "clips": [{"root": "tv", "path": "Show/one.mkv", "start_s": 1, "seconds": 2}],
        "engines": ["span", OWN],
    }  # fmt: skip
    answer = client.post("/api/rounds", json=body)
    assert answer.status_code == 200, answer.text
    return answer.json()


def test_an_added_model_is_offered_with_its_licence_and_source(client, settings):
    assert shown(client) == {}
    add(settings)
    card = shown(client)[OWN]
    assert (card["name"], card["licence"], card["page"]) == (
        NAME, "CC-BY-4.0", "https://example.org/sauce",
    )  # fmt: skip
    assert (card["state"], card["installed"], card["removable"]) == ("ready", True, False)


@pytest.mark.parametrize(
    "wrong",
    [{"source": "javascript:alert(1)"}, {"size_bytes": 8}, {"name": ""}, {"cost": "free"}, {"name": "x" * 20_000}],
)  # fmt: skip
def test_a_wrong_record_is_left_out_and_harms_nothing(client, settings, wrong):
    add(settings, "own-good")
    add(settings, **wrong)
    assert set(shown(client)) == {"own-good"}


@pytest.mark.parametrize("engine", ["own-../span", "own-a.b", "own-A", "own-", "own-" + "a" * 29])
def test_only_a_plain_id_is_taken(client, settings, engine):
    if "/" not in engine:
        add(settings, engine)
    assert shown(client) == {}
    answer = client.post("/api/jobs", json=job_body("Show/one.mkv", engine=engine))
    assert answer.status_code == 400, answer.text


def test_it_can_be_queued_previewed_and_kept_in_a_preset(client, settings):
    add(settings)
    assert [job["engine"] for job in queue_videos(client, engine=OWN)] == [OWN]
    preset = client.post(
        "/api/presets",
        json={"name": "Mine", "source_kind": "live-action", "engine": OWN, "height": 1080},
    )
    assert preset.status_code == 200, preset.text
    assert preset.json()["summary"].startswith(NAME)
    profile = client.put("/api/profiles/film", json={"engine": OWN})
    assert profile.status_code == 200, profile.text


def test_presets_survive_a_model_whose_files_were_deleted(client, settings):
    folder = add(settings)
    client.post(
        "/api/presets",
        json={"name": "Mine", "source_kind": "live-action", "engine": OWN, "height": 1080},
    )
    client.put("/api/profiles/film", json={"engine": OWN})
    (folder / f"{OWN}.safetensors").unlink()
    found = {preset["name"]: preset for preset in client.get("/api/presets").json()}
    assert (found["Mine"]["installed"], found["Film"]["installed"]) == (False, False)
    answer = client.post("/api/jobs", json=job_body("Show/one.mkv", engine=OWN))
    assert answer.status_code == 400, answer.text


def test_a_blind_round_says_nothing_of_it(client, settings):
    add(settings)
    round_ = blind_round(client)
    page = client.get(f"/api/rounds/{round_['id']}").text + client.get("/api/rounds").text
    assert "pilot" in page
    assert [
        tell for tell in (OWN, NAME, "sauce", "own-") if tell in page + json.dumps(round_)
    ] == []


def test_the_app_does_not_download_check_or_remove_it(client, settings, queue):
    folder = add(settings)
    calls = [("post", "download"), ("post", "verify"), ("delete", "weights")]
    codes = [getattr(client, how)(f"/api/engines/{OWN}/{what}").status_code for how, what in calls]
    assert codes == [400] * 3
    assert (folder / f"{OWN}.safetensors").is_file()
    assert queue.sent == []


def test_a_model_of_the_owner_for_photos_is_not_offered_for_a_video(client, settings):
    add(settings, "own-old")
    add(settings, "own-both", media=["video", "photo"])
    add(settings, "own-photo", media=["photo"])
    add(settings, "own-wrong", media=["sound"])
    assert {name: card["media"] for name, card in shown(client).items()} == {
        "own-old": ["video"], "own-both": ["video", "photo"], "own-photo": ["photo"],
    }  # fmt: skip
    answer = client.post("/api/jobs", json=job_body("Show/one.mkv", engine="own-photo"))
    assert answer.status_code == 400, answer.text
