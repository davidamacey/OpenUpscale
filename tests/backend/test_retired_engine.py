"""What was saved with a model that the app no longer has, as SeedVR2 before 0.2.0, still lists and opens."""

from __future__ import annotations

from app.models import Job, Output, Preset, Profile, Round
from conftest import job_body, queue_videos
from sqlalchemy import update
from test_worker_render import stored_round

GONE = "seedvr2-3b"


def test_a_finished_job_of_a_model_that_is_gone_lists_and_opens(client, context):
    (job,) = queue_videos(client)
    with context.sessions.begin() as session:
        session.execute(update(Job).values(engine=GONE, status="done"))
    listed = client.get("/api/jobs").json()["items"]
    assert [(row["engine"], row["status"]) for row in listed] == [(GONE, "done")]
    opened = client.get(f"/api/jobs/{job['id']}")
    assert (opened.status_code, opened.json()["engine"]) == (200, GONE)
    for path in ("/api/queue", "/api/batches"):
        assert client.get(path).status_code == 200, path
    again = client.post(
        "/api/jobs", json=job_body("Show/one.mkv", on_existing="replace", engine=GONE)
    )
    assert again.status_code == 422, again.text


def test_a_scored_round_and_a_choice_with_a_model_that_is_gone_list_and_open(client, context):
    round_id = stored_round(context, "progressive", [GONE, "lanczos"])
    with context.sessions.begin() as session:
        session.execute(update(Output).values(status="done", rank=1))
        session.execute(update(Round).values(status="scored"))
        session.add(Profile(source_kind="film", engine=GONE))
        session.add(
            Preset(
                name="mine",
                source_kind="film",
                engine=GONE,
                height=1080,
                motion="auto",
                output_settings={},
            )
        )
    opened = client.get(f"/api/rounds/{round_id}")
    assert opened.status_code == 200
    assert {o["engine"] for o in opened.json()["clips"][0]["outputs"]} == {GONE, "lanczos"}
    assert client.get("/api/rounds").status_code == 200
    assert GONE in client.get("/api/results").text
    assert GONE in client.get("/api/profiles").text
    assert client.get("/api/results/agreement").status_code == 200
    presets = {p["name"]: p for p in client.get("/api/presets").json()}
    assert (presets["mine"]["uses"], presets["mine"]["installed"]) == (GONE, False)
    assert "gone" in presets["mine"]["summary"]
