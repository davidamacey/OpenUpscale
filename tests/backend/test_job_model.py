"""Which model a job gets: the one judged best for its kind of source, unless another is asked for."""

from __future__ import annotations

ASKED = {"root": "tv", "path": "Show/one.mkv"}


def test_the_model_chosen_for_a_kind_of_source_is_the_one_its_jobs_use(client):
    client.put("/api/profiles/film", json={"engine": "span"}).raise_for_status()
    answer = client.post("/api/jobs", json={**ASKED, "source_kind": "film"})
    assert answer.status_code == 200, answer.text
    assert answer.json()["jobs"][0]["engine"] == "span"
    other = {**ASKED, "source_kind": "film", "engine": "lanczos"}
    assert client.post("/api/jobs", json=other).json()["jobs"][0]["engine"] == "lanczos"


def test_without_a_chosen_model_the_answer_says_so(client, queue):
    answer = client.post("/api/jobs", json={**ASKED, "source_kind": "animation"})
    assert (answer.status_code, answer.json()["detail"]) == (
        400,
        "no model is chosen for animation yet: name one",
    )
    assert client.post("/api/jobs", json=ASKED).status_code == 422
    assert queue.sent == []


def test_a_chosen_model_that_is_not_downloaded_is_named(client):
    client.put("/api/profiles/film", json={"engine": "x2plus"}).raise_for_status()
    answer = client.post("/api/jobs", json={**ASKED, "source_kind": "film"})
    assert (answer.status_code, answer.json()["detail"]) == (
        400,
        "engine x2plus is not downloaded yet",
    )
