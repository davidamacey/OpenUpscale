"""What the API says of photos: rows of both media in the shared lists, and the requests that only photos have."""

from __future__ import annotations

import sys
from typing import get_args
from uuid import uuid4

import pytest
from app import schemas_photo_values as values
from app.models import Clip, Job, Output, Round
from app.services import engines
from conftest import ROOT

sys.path.extend([str(ROOT), str(ROOT / "runner")])
import photo_jobs

from photos import formats

SETTINGS = {"format": "same", "quality": 95, "clean": "jpeg", "location": False}
AREA = {"x": 5, "y": 6, "w": 512, "h": 400}
PLACE = {"root": "photos", "path": "Trip/a.jpg"}
PHOTOS = {"photos": [PLACE]}


@pytest.fixture
def both(context) -> None:
    """A job of each medium."""
    shared = {"root": "tv", "engine": "span", "status": "done"}
    with context.sessions.begin() as session:
        session.add(Job(**shared, path="v.mkv", target="v", height=1080, motion="auto"))
        photo = {"media": "photo", "scale": 4, "photo_settings": SETTINGS, "pixels": 12}
        session.add(Job(**shared, path="p.jpg", target="p", **photo))


@pytest.fixture
def photo_round(context) -> str:
    """Ready to be scored."""
    with context.sessions.begin() as session:
        round_ = Round(
            name="scans", source_kind="old-photo", held_out=True, media="photo", scale=2,
            status="ready",
        )  # fmt: skip
        area = {f"area_{side}": value for side, value in AREA.items()}
        clip = Clip(position=0, root="tv", path="p.jpg", media="photo", **area)
        clip.original_status = "done"
        clip.outputs = [
            Output(label=label, engine=engine, status="done")
            for label, engine in (("A", "span"), ("B", "lanczos"))
        ]
        round_.clips = [clip]
        session.add(round_)
        session.flush()
        return str(round_.public_id)


def test_the_choices_are_those_of_the_program_that_makes_the_photos():
    assert get_args(values.PhotoFormat) == formats.OUTPUT_FORMATS
    assert get_args(values.PhotoScale) == photo_jobs.SCALES
    assert photo_jobs.CLEANERS == engines.CLEANERS
    assert set(get_args(values.PhotoClean)) == set(engines.CLEANERS)


def test_the_list_of_jobs_holds_both_media_and_can_show_one(client, both):
    everything = client.get("/api/jobs").json()["items"]
    assert [job["media"] for job in everything] == ["photo", "video"]
    [photo] = client.get("/api/jobs", params={"media": "photo"}).json()["items"]
    assert (photo["scale"], photo["photo_settings"], photo["pixels"]) == (4, SETTINGS, 12)
    assert (photo["height"], photo["motion"], photo["output_settings"]) == (None, None, None)
    [video] = client.get("/api/jobs", params={"media": "video"}).json()["items"]
    assert (video["height"], video["motion"], video["output_settings"]["codec"]) == (
        1080, "auto", "hevc",
    )  # fmt: skip
    assert (video["scale"], video["photo_settings"], video["pixels"]) == (None, None, None)
    assert client.get("/api/jobs", params={"media": "sound"}).status_code == 422


def test_a_round_of_photos_is_shown_blind_and_scored_with_its_own_question(client, photo_round):
    [found] = client.get("/api/rounds", params={"media": "photo"}).json()["items"]
    assert (found["id"], found["media"], found["source_kind"]) == (
        photo_round, "photo", "old-photo",
    )  # fmt: skip
    assert client.get("/api/rounds", params={"source_kind": "old-photo"}).json()["items"]
    assert client.get("/api/rounds", params={"media": "video"}).json()["items"] == []
    shown = client.get(f"/api/rounds/{photo_round}")
    assert "span" not in shown.text
    round_ = shown.json()
    [clip] = round_["clips"]
    assert (round_["scale"], round_["height"], round_["motion"]) == (2, None, None)
    assert (clip["area"], clip["start_s"], clip["seconds"]) == (AREA, None, None)
    assert clip["original_picture_url"] == f"/api/clips/{clip['id']}/original/picture"
    assert clip["original"]["video_url"] is None
    for output in clip["outputs"]:
        assert output["picture_url"] == f"/api/outputs/{output['id']}/picture"
        assert (output["video_url"], output["same_picture"]) == (None, None)
    scores = [
        {"output_id": output["id"], "rank": n + 1, "same_picture": n == 0}
        for n, output in enumerate(clip["outputs"])
    ]
    answer = client.put(f"/api/rounds/{photo_round}/scores", json={"scores": scores})
    assert answer.status_code == 200, answer.text
    [scored] = answer.json()["clips"]
    assert [output["same_picture"] for output in scored["outputs"]] == [True, False]


@pytest.mark.parametrize(
    ("path", "body"),
    [
        ("plan", PHOTOS),
        ("jobs", {**PHOTOS, "scale": 4, "engine": "x4plus", "settings": SETTINGS}),
        ("previews", {**PLACE, "settings": [{}, {"scale": 4}]}),
        ("previews", {**PLACE, "area": AREA, "settings": [{"scale": 4}]}),
        ("previews", {**PLACE, "area": {**AREA, "w": 1024}, "settings": [{"scale": 2}]}),
        (
            "rounds",
            {
                "name": "scans", "source_kind": "text", "engines": ["a", "b"],
                "clips": [{**PLACE, "area": AREA}],
            },
        ),
        ("presets", {"name": " Mine ", "default": True}),
    ],
)  # fmt: skip
def test_a_request_that_fits_the_contract_reaches_its_service(client, path, body):
    """Which then says that no model is downloaded. A preset only names one."""
    answer = client.post(f"/api/photos/{path}", json=body)
    if path == "presets":
        assert (answer.status_code, answer.json()["name"]) == (200, "Mine")
    else:
        assert answer.status_code == 400, answer.text
        assert "not downloaded" in answer.json()["detail"] or "unknown" in answer.json()["detail"]


@pytest.mark.parametrize(
    ("path", "body", "why"),
    [
        ("jobs", {"photos": []}, "photos"),
        ("jobs", {"photos": [PLACE] * 10_001}, "photos"),
        ("jobs", {"photos": [{**PLACE, "path": "a\0b"}]}, "NUL"),
        ("jobs", {**PHOTOS, "scale": 3}, "scale"),
        ("jobs", {**PHOTOS, "settings": {"quality": 0}}, "quality"),
        ("previews", {**PLACE, "settings": [{}] * 4}, "settings"),
        ("previews", {**PLACE, "area": {**AREA, "w": 513}, "settings": [{}, {"scale": 4}]}, "512"),
        ("previews", {**PLACE, "area": {**AREA, "w": 0}, "settings": [{}]}, "area.w"),
        ("presets", {"name": "  "}, "name"),
    ],
)
def test_a_request_that_does_not_fit_is_refused_with_the_reason(client, path, body, why):
    answer = client.post(f"/api/photos/{path}", json=body)
    assert answer.status_code == 422, answer.text
    assert why in answer.json()["detail"]


def test_a_picture_can_be_asked_for_whole_or_in_part(client):
    url = f"/api/jobs/{uuid4()}/picture"
    for asked in ({}, {"of": "source", "area": "0,0,512,512"}):
        assert client.get(url, params=asked).status_code == 404
    for asked in ({"of": "other"}, {"area": "1,2,3"}, {"area": "-1,0,5,5"}):
        assert client.get(url, params=asked).status_code == 422
