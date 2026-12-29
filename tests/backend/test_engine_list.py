"""The app offers every model the manifest says the runner has."""

from pathlib import Path

import pytest
from app.services.engines import catalogue
from conftest import job_body

MANIFEST = Path(__file__).parents[2] / "models" / "manifest.tsv"


def test_every_core_model_can_be_chosen_in_the_app():
    rows = [
        line.split("\t")
        for line in MANIFEST.read_text().splitlines()
        if line and not line.startswith("#")
    ]
    core = {name for name, group, *_ in rows if group == "core"}
    assert core
    assert core - set(catalogue()) == set()


def test_what_a_photo_model_does_and_whom_to_credit_is_shown(client):
    offered = {e["id"]: e for e in client.get("/api/engines").json()}
    assert set(offered) == set(catalogue())
    assert (offered["dejpg"]["step"], offered["x4plus"]["step"]) == ("clean", "upscale")
    asked = {name for name, engine in catalogue().items() if engine.credit}
    assert asked and {name for name, engine in offered.items() if engine["credit"]} == asked


@pytest.mark.parametrize(
    ("kind", "engine", "code"),
    [("film", "span", 200), ("film", "bhi-dat2", 400), ("drawing", "anime6b", 200),
     ("drawing", "vsr", 400), ("drawing", "dejpg", 400), ("drawing", "nonsense", 400)],
)  # fmt: skip
def test_the_model_for_a_kind_of_source_has_to_enlarge_that_medium(client, kind, engine, code):
    assert client.put(f"/api/profiles/{kind}", json={"engine": engine}).status_code == code


def test_a_model_for_photos_only_can_be_downloaded_and_is_not_offered_for_a_video(client):
    offered = {e["id"]: e for e in client.get("/api/engines").json()}
    assert offered["x4plus"]["media"] == ["video", "photo"]
    assert offered["bhi-dat2"]["media"] == ["photo"]
    asked = client.post("/api/engines/bhi-dat2/download")
    assert (asked.status_code, asked.json()["state"]) == (200, "waiting")
    refused = client.post("/api/jobs", json=job_body("Show/one.mkv", engine="bhi-dat2"))
    assert refused.status_code == 400
    assert "unknown engine" in refused.text
