"""What people set in the app, and what the page says about the installation."""

from __future__ import annotations

import pytest
from app.config import load_settings
from pydantic import ValidationError
from test_presets import OWN

FIRST = {"default_preset": None, "min_free_disk_gb": 0, "min_free_gpu_mb": 5120}


def test_preferences_are_kept_and_wake_the_queue(client, queue):
    assert client.get("/api/preferences").json() == FIRST
    client.post("/api/jobs", json={"root": "tv", "path": "Show/one.mkv", "preset_id": "film"})
    queue.sent.clear()
    chosen = {"default_preset": "film", "min_free_disk_gb": 50, "min_free_gpu_mb": 4096}
    assert client.put("/api/preferences", json=chosen).json() == chosen
    assert client.get("/api/preferences").json() == chosen
    assert queue.sent == [("next_job", 0)]
    # The pause is of the queue, and saving the rest leaves it alone.
    client.put("/api/queue", json={"paused": True})
    client.put("/api/preferences", json=FIRST)
    assert client.get("/api/queue").json()["paused"] is True


@pytest.mark.parametrize(
    ("wrong", "status"),
    [
        ({"min_free_disk_gb": -1}, 422),
        ({"min_free_gpu_mb": 10**7}, 422),
        ({"min_free_gpu_mb": 0}, 422),
        ({"default_preset": "nonsense"}, 404),
    ],
)
def test_a_preference_that_cannot_work_is_refused(client, wrong, status):
    assert client.put("/api/preferences", json={**FIRST, **wrong}).status_code == status
    assert client.get("/api/preferences").json() == FIRST


def test_a_default_preset_that_was_deleted_is_no_longer_one(client):
    made = client.post("/api/presets", json=OWN).json()["id"]
    client.put("/api/preferences", json={**FIRST, "default_preset": made}).raise_for_status()
    client.delete(f"/api/presets/{made}")
    assert client.get("/api/preferences").json()["default_preset"] is None


def test_a_media_folder_without_anything_in_it_is_not_offered(client, settings):
    (settings.media_dir / "home/.gitkeep").touch()
    assert client.get("/api/media/roots").json() == ["tv"]
    (settings.media_dir / "home/Birthday").mkdir()
    assert client.get("/api/media/roots").json() == ["tv", "home"]
    # The report still lists it, so that a share that is away can be seen.
    folders = {f["name"]: f["empty"] for f in client.get("/api/system").json()["folders"]}
    assert (folders["movies"], folders["tv"]) == (True, False)


def test_the_report_names_the_version(client):
    assert client.get("/api/system").json()["version"].count(".") == 2


def test_the_password_of_the_example_is_refused(monkeypatch, tmp_path):
    monkeypatch.setenv("POSTGRES_PASSWORD", "change-me")
    with pytest.raises(ValidationError, match="make_secrets") as refused:
        load_settings(tmp_path / "none")
    assert "change-me" not in str(refused.value)
