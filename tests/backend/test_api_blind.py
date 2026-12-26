"""The two blind-judging rules: nothing names an engine before the scores; scores are given once."""

from __future__ import annotations

from uuid import UUID, uuid4

from app.repositories import rounds as repo
from app.services.rounds import review_path

ENGINES = ["lanczos", "span"]
TELLS = ("lanczos", "span", "LiveAction")


def new_round(client) -> dict:
    body = {
        "name": "pilot",
        "source_kind": "live-action",
        "held_out": True,
        "clips": [
            {"root": "tv", "path": "Show/one.mkv", "start_s": 1, "seconds": 2},
            {"root": "tv", "path": "Show/two.mkv", "start_s": 0, "seconds": 2},
        ],
        "engines": ENGINES,
    }
    answer = client.post("/api/rounds", json=body)
    assert answer.status_code == 200, answer.text
    return answer.json()


def outputs(round_: dict) -> list[dict]:
    return [output for clip in round_["clips"] for output in clip["outputs"]]


def set_statuses(context, round_id: str, statuses: list[str], round_status: str) -> None:
    with context.sessions.begin() as session:
        round_ = repo.get(session, UUID(round_id))
        rows = [output for clip in round_.clips for output in clip.outputs]
        for row, status in zip(rows, statuses, strict=True):
            row.status = status
        round_.status = round_status


def make_ready(context, round_: dict) -> None:
    set_statuses(context, round_["id"], ["done"] * 4, "ready")
    for output in outputs(round_):
        path = review_path(context.settings, round_["id"], output["id"])
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"0123456789")


def all_scores(round_: dict) -> list[dict]:
    return [
        {"output_id": output["id"], "rank": 1 if output["label"] == "A" else 2}
        for output in outputs(round_)
    ]


def assert_blind(response) -> None:
    text = response.text + str(response.headers)
    for tell in TELLS:
        assert tell not in text


def test_no_engine_reaches_the_browser_before_scores(client, context, queue):
    created = new_round(client)
    assert queue.sent == [("render_round", UUID(created["id"]))]
    for output in outputs(created):
        assert output["engine"] is None

    # One engine finished and one failed: the browser must not be able to tell which.
    set_statuses(context, created["id"], ["done", "failed", "running", "queued"], "rendering")
    rendering = client.get(f"/api/rounds/{created['id']}")
    assert {(o["status"], o["video_url"]) for o in outputs(rendering.json())} == {("running", None)}
    assert_blind(rendering)
    assert client.get(f"/api/outputs/{outputs(created)[0]['id']}/video").status_code == 404

    make_ready(context, created)
    ready = client.get(f"/api/rounds/{created['id']}")
    for response in (ready, client.get("/api/rounds"), client.get("/api/results")):
        assert_blind(response)
    assert client.get("/api/results").json() == []
    video = client.get(outputs(ready.json())[0]["video_url"], headers={"Range": "bytes=2-5"})
    assert video.status_code == 206
    assert video.content == b"2345"
    assert "content-disposition" not in video.headers
    assert_blind(video)


def test_labels_are_shuffled_per_clip(client):
    seen = set()
    for _ in range(12):
        created = new_round(client)
        stored = client.put(f"/api/rounds/{created['id']}/scores", json={"scores": []})
        assert stored.status_code == 409
        seen.add(created["id"])
    # 24 clips of two engines: the chance that A is always the same engine is one in eight million.
    first = set()
    with client.app.state.sessions() as session:
        for round_id in seen:
            round_ = repo.get(session, UUID(round_id))
            first.update(clip.outputs[0].engine for clip in round_.clips)
    assert first == set(ENGINES)


def test_scores_need_every_output_once_and_are_final(client, context):
    created = new_round(client)
    url = f"/api/rounds/{created['id']}/scores"
    scores = all_scores(created)
    assert client.put(url, json={"scores": scores}).status_code == 409  # still rendering
    make_ready(context, created)

    stranger = {"output_id": str(uuid4()), "rank": 1}
    for wrong in (scores[:-1], [*scores, scores[0]], [*scores[:-1], scores[0]], [stranger]):
        assert client.put(url, json={"scores": wrong}).status_code == 400
        assert client.get(f"/api/rounds/{created['id']}").json()["status"] == "ready"

    saved = client.put(url, json={"scores": scores})
    assert saved.status_code == 200
    assert saved.json()["status"] == "scored"
    assert sorted(o["engine"] for o in outputs(saved.json())) == sorted(ENGINES * 2)

    changed = [{**score, "rank": 3} for score in scores]
    assert client.put(url, json={"scores": changed}).status_code == 409
    after = client.get(f"/api/rounds/{created['id']}").json()
    assert {o["rank"] for o in outputs(after)} == {1, 2}


def test_results_and_profile(client, context):
    created = new_round(client)
    make_ready(context, created)
    by_id = {o["id"]: o for o in outputs(created)}
    with context.sessions() as session:
        engine_of = {
            str(o.public_id): o.engine
            for clip in repo.get(session, UUID(created["id"])).clips
            for o in clip.outputs
        }
    scores = [
        {"output_id": key, "rank": 1 if engine_of[key] == "span" else 2, "severe": False}
        for key in by_id
    ]
    client.put(f"/api/rounds/{created['id']}/scores", json={"scores": scores})

    results = {row["engine"]: row for row in client.get("/api/results").json()}
    assert results["span"] == {
        "source_kind": "live-action",
        "engine": "span",
        "clips": 2,
        "wins": 2,
        "held_out_clips": 2,
        "held_out_wins": 2,
        "severe": 0,
        "passes": False,  # two held-out clips are not eight
    }
    assert results["lanczos"]["wins"] == 0

    wrong_kind = client.put(
        "/api/profiles/film", json={"engine": "span", "round_id": created["id"]}
    )
    assert wrong_kind.status_code == 400
    for engine in ("lanczos", "span"):
        saved = client.put(
            "/api/profiles/live-action", json={"engine": engine, "round_id": created["id"]}
        )
        assert saved.status_code == 200
    assert client.get("/api/profiles").json() == [
        {"source_kind": "live-action", "engine": "span", "round_id": created["id"]}
    ]


def test_acceptance_rule():
    from app.services.results import passes

    assert passes(8, 6, 0)
    assert not passes(8, 5, 0)
    assert not passes(8, 8, 1)
    assert not passes(7, 7, 0)
    assert not passes(12, 8, 0)


def test_round_refuses_bad_requests(client):
    base = {
        "name": "x",
        "source_kind": "film",
        "clips": [{"root": "tv", "path": "Show/one.mkv", "start_s": 0, "seconds": 2}],
    }
    for engines in (["span", "span"], ["span", "nope"], ["span", "x2plus"]):
        assert client.post("/api/rounds", json={**base, "engines": engines}).status_code == 400
    late = {**base, "engines": ENGINES, "clips": [{**base["clips"][0], "start_s": 90}]}
    assert client.post("/api/rounds", json=late).status_code == 400
