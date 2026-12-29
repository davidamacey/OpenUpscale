"""The app offers every model the manifest says the runner has."""

from pathlib import Path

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


def test_a_model_for_photos_only_can_be_downloaded_and_is_not_offered_for_a_video(client):
    offered = {e["id"] for e in client.get("/api/engines").json()}
    assert {"x4plus", "webphoto"} <= offered
    assert "bhi-dat2" not in offered
    asked = client.post("/api/engines/bhi-dat2/download")
    assert (asked.status_code, asked.json()["state"]) == (200, "waiting")
    refused = client.post("/api/jobs", json=job_body("Show/one.mkv", engine="bhi-dat2"))
    assert refused.status_code == 400
    assert "unknown engine" in refused.text
