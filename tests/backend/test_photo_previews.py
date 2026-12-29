"""Previews and blind rounds of photos, as the API shows them. The pictures themselves: test_worker_photos.py."""

from __future__ import annotations

from uuid import UUID

import photo_rows as rows
import pytest
from app.models import Output, Preview, Round
from app.repositories import previews as repo
from app.repositories import rounds as rounds_repo
from app.services import photo_previews, photo_rounds
from app.services.previews import folder_of
from conftest import install
from sqlalchemy import select

PLACE = {"root": "home", "path": "a.png"}


@pytest.fixture(autouse=True)
def photo(context) -> None:
    install(context.settings, context.sessions, "x4plus", "webphoto")
    rows.photo(context.settings, size=(3000, 1500))


def ask(client, *settings: dict, code: int = 200, **where) -> dict:
    body = {**PLACE, "settings": list(settings) or [{}], **where}
    answer = client.post("/api/photos/previews", json=body)
    assert answer.status_code == code, answer.text
    return answer.json()


def make(context, preview: dict) -> None:
    """As the worker leaves it."""
    folder = folder_of(context.settings, UUID(preview["id"]))
    folder.mkdir(parents=True)
    with context.sessions.begin() as session:
        row = repo.get(session, UUID(preview["id"]))
        row.status = "done"
        photo_previews.picture_path(folder).write_bytes(b"original")
        for output in row.outputs:
            output.status, output.seconds_taken = "done", 2.0
            photo_previews.picture_path(folder, output.public_id).write_bytes(
                output.engine.encode()
            )


def new_round(client, code: int = 200, **changed) -> dict:
    body = {
        "name": "scans", "source_kind": "old-photo", "engines": ["x4plus", "webphoto"],
        "clips": [{**PLACE, "area": {"x": 0, "y": 0, "w": 500, "h": 500}}],
    }  # fmt: skip
    answer = client.post("/api/photos/rounds", json=body | changed)
    assert answer.status_code == code, answer.text
    return answer.json()


def test_a_preview_shows_the_middle_beside_a_plain_resize(client, queue):
    preview = ask(client, {}, {"scale": 4}, {"engine": "webphoto", "settings": {"quality": 80}})
    # As large as it can be at 4x.
    assert preview["area"] == {"x": 1244, "y": 494, "w": 512, "h": 512}
    assert [(o["label"], o["engine"], o["scale"]) for o in preview["outputs"]] == [
        ("Plain resize", "lanczos", 4),
        ("Real-ESRGAN x4plus at 2x", "x4plus", 2),
        ("Real-ESRGAN x4plus at 4x", "x4plus", 4),
        ("NomosWebPhoto RealPLKSR at 2x", "webphoto", 2),
    ]
    assert (preview["media"], preview["status"], preview["waits_for"]) == ("photo", "queued", None)
    assert (preview["original_picture_url"], preview["original"]["video_url"]) == (None, None)
    assert queue.sent == []


def test_a_small_photo_is_shown_whole(client, settings):
    rows.photo(settings, size=(300, 200))
    assert ask(client)["area"] == {"x": 0, "y": 0, "w": 300, "h": 200}


@pytest.mark.parametrize(
    ("asked", "where", "why"),
    [
        ([{}, {}], {}, "the same picture"),
        # Both mean the same model, until rounds have found a better one for either.
        ([{"kind": "photo"}, {"kind": "old-photo"}], {}, "the same picture"),
        ([{}, {"settings": {"quality": 80}}], {}, "the same picture"),
        ([{}], {"area": {"x": 2900, "y": 0, "w": 200, "h": 200}}, "not inside"),
        ([{"engine": "vsr"}], {}, "unknown engine"),
        ([{}], {"path": "none.png"}, "no such file"),
    ],
)
def test_a_preview_that_cannot_be_made_is_refused(client, asked, where, why):
    answer = client.post("/api/photos/previews", json={**PLACE, "settings": asked, **where})
    assert answer.status_code in (400, 404) and why in answer.json()["detail"], answer.text


def test_a_finished_preview_has_pictures_estimates_and_can_be_queued(client, context):
    asked = ask(client, {"settings": {"format": "jpeg", "quality": 70}})
    picture = f"/api/previews/{asked['id']}/original/picture"
    assert client.get(picture).status_code == 404, "not made yet"
    make(context, asked)
    preview = client.get(f"/api/previews/{asked['id']}").json()
    _, version = preview["outputs"]
    assert client.get(preview["original_picture_url"]).content == b"original"
    shown = client.get(version["picture_url"])
    assert (shown.content, shown.headers["content-type"]) == (b"x4plus", "image/webp")
    assert (version["video_url"], version["can_queue"]) == (None, True)
    # The whole is 4.4 times as large as the 1024 x 1024 of the preview.
    assert version["time_s"] == {"low": 4, "high": 11}
    queued = client.post(f"/api/previews/{asked['id']}/outputs/{version['id']}/queue", json={})
    assert (queued.status_code, queued.json()["batch"]["queued"]) == (200, 1), queued.text
    [job] = client.get("/api/jobs").json()["items"]
    assert (job["media"], job["engine"], job["photo_settings"]["quality"]) == (
        "photo",
        "x4plus",
        70,
    )
    again = client.post(f"/api/previews/{asked['id']}/outputs/{version['id']}/queue", json={})
    assert (again.json()["batch"], again.json()["already"]) == (None, 1)


def test_a_preview_of_a_photo_can_be_cancelled_and_only_ten_wait(client):
    first = ask(client)
    for _ in range(9):
        ask(client)
    assert "10 previews" in ask(client, code=409)["detail"]
    cancelled = client.post(f"/api/previews/{first['id']}/cancel").json()
    assert {cancelled["status"], *(o["status"] for o in cancelled["outputs"])} == {"cancelled"}
    ask(client)


def test_what_is_judged_blind_is_not_shown_with_names(client, context):
    before = ask(client, area={"x": 400, "y": 400, "w": 200, "h": 200})
    make(context, before)
    beside = ask(client, area={"x": 500, "y": 0, "w": 200, "h": 200})
    make(context, beside)
    new_round(client)
    hidden = client.get(f"/api/previews/{before['id']}").json()
    assert hidden["hidden"] and hidden["original_picture_url"] is None
    assert {o["picture_url"] for o in hidden["outputs"]} == {None}
    picture = f"/api/previews/{before['id']}/outputs/{before['outputs'][1]['id']}/picture"
    assert client.get(picture).status_code == 404
    assert not client.get(f"/api/previews/{beside['id']}").json()["hidden"]
    refused = ask(client, code=409, area={"x": 499, "y": 499, "w": 9, "h": 9})
    assert "blind round" in refused["detail"]
    # The same file under another name.
    (context.settings.media_dir / "home/b.png").symlink_to("a.png")
    ask(client, code=409, path="b.png", area={"x": 0, "y": 0, "w": 9, "h": 9})


@pytest.mark.parametrize(
    ("changed", "why"),
    [
        ({"engines": ["x4plus", "x4plus"]}, "only once"),
        ({"engines": ["x4plus", "vsr"]}, "unknown engine"),
        ({"engines": ["x4plus", "bhi-dat2"]}, "not downloaded"),
        ({"clips": [{**PLACE, "area": {"x": 2600, "y": 0, "w": 500, "h": 5}}]}, "not inside"),
    ],
)
def test_a_round_that_cannot_be_made_is_refused(client, changed, why):
    assert why in new_round(client, code=400, **changed)["detail"]


def test_a_round_of_photos_tells_nothing_before_its_scores(client, context, queue):
    round_ = new_round(client)
    assert queue.sent == []
    url = f"/api/rounds/{round_['id']}"
    with context.sessions.begin() as session:
        stored = rounds_repo.get(session, UUID(round_["id"]))
        names = {o.public_id: o.engine for clip in stored.clips for o in clip.outputs}
        [clip] = stored.clips
        folder = photo_rounds.picture_path(
            context.settings, stored.public_id, clip.public_id
        ).parent
        folder.mkdir(parents=True)
        for name in (clip.public_id, *names):
            (folder / f"{name}.webp").write_bytes(b"a picture")
        for output, status in zip(clip.outputs, ("done", "queued"), strict=True):
            output.status = status
    output = f"/api/outputs/{next(iter(names))}/picture"
    seen = [client.get(url), client.get("/api/rounds"), client.get(output)]
    assert seen[-1].status_code == 404, "shown only when all are there"
    with context.sessions.begin() as session:
        session.scalars(select(Round)).one().status = "ready"
        for row in session.scalars(select(Output)):
            row.status = "done"
    ready = client.get(url)
    [clip] = ready.json()["clips"]
    original = client.get(f"/api/clips/{clip['id']}/original/picture")
    assert (clip["original_picture_url"], original.status_code) == (None, 404), "not drawn yet"
    pictures = [client.get(o["picture_url"]) for o in clip["outputs"]]
    assert [picture.status_code for picture in pictures] == [200, 200]
    for answer in (*seen, ready, *pictures):
        text = answer.text + str(answer.headers)
        assert [tell for tell in ("x4plus", "webphoto", "Nomos", "ESRGAN") if tell in text] == []
    scores = [{"output_id": o["id"], "rank": 1, "same_picture": True} for o in clip["outputs"]]
    scored = client.put(f"{url}/scores", json={"scores": scores}).json()
    assert {o["engine"] for o in scored["clips"][0]["outputs"]} == {"x4plus", "webphoto"}
    asked = {"engine": "webphoto", "round_id": round_["id"]}
    assert client.put("/api/profiles/old-photo", json=asked).status_code == 200


def test_an_original_that_failed_is_made_again_without_a_message(client, context, queue):
    round_ = new_round(client)
    with context.sessions.begin() as session:
        stored = session.scalars(select(Round)).one()
        stored.status, stored.clips[0].original_status = "ready", "failed"
    again = client.post(f"/api/rounds/{round_['id']}/originals")
    assert again.status_code == 200 and queue.sent == []
    assert again.json()["clips"][0]["original"]["status"] == "queued"


def test_the_whole_photo_is_known_to_the_preview(client, context):
    ask(client)
    with context.sessions() as session:
        assert session.scalars(select(Preview)).one().pixels == 3000 * 1500
