"""A path outside its media folder is refused, however it is spelled."""

from __future__ import annotations

import shutil

import pytest
from conftest import job_body


@pytest.fixture
def secret(settings, sample):
    """A video outside every root, with links pointing at it from inside one."""
    outside = settings.media_dir.parent / "private"
    outside.mkdir()
    shutil.copy(sample, outside / "secret.mkv")
    show = settings.media_dir / "tv/Show"
    (show / "link.mkv").symlink_to(outside / "secret.mkv")
    (show / "linkdir").symlink_to(outside)
    (show / "inside.mkv").symlink_to(show / "one.mkv")
    return outside / "secret.mkv"


ESCAPES = [
    "../../private/secret.mkv",
    "Show/../../../private/secret.mkv",
    "Show/link.mkv",
    "Show/linkdir/secret.mkv",
    "ABSOLUTE",
]


@pytest.mark.parametrize("path", ESCAPES)
def test_a_path_outside_its_root_is_refused(client, queue, secret, path):
    path = str(secret) if path == "ABSOLUTE" else path
    query = {"root": "tv", "path": path}
    assert client.get("/api/media/info", params=query).status_code == 400
    assert client.get("/api/media/browse", params=query).status_code == 400
    job = client.post("/api/jobs", json=job_body(path))
    assert job.status_code == 400
    clip = {**query, "start_s": 0, "seconds": 2}
    body = {"name": "x", "source_kind": "film", "clips": [clip], "engines": ["lanczos", "span"]}
    assert client.post("/api/rounds", json=body).status_code == 400
    assert queue.sent == []


def test_folder_jobs_and_listings_leave_outward_links_out(client, secret):
    listed = client.get("/api/media/browse", params={"root": "tv", "path": "Show"}).json()
    assert [e["name"] for e in listed["items"]] == ["inside.mkv", "one.mkv", "two.mkv"]
    client.post("/api/jobs", json=job_body("Show"))
    assert [j["source"] for j in client.get("/api/jobs?view=waiting").json()["items"]] == [
        "tv/Show/inside.mkv",
        "tv/Show/one.mkv",
        "tv/Show/two.mkv",
    ]


def test_unknown_root_and_non_video(client, settings):
    (settings.media_dir / "tv/notes.txt").write_text("x")
    assert client.get("/api/media/browse", params={"root": "etc", "path": ""}).status_code == 404
    info = client.get("/api/media/info", params={"root": "tv", "path": "notes.txt"})
    assert info.status_code == 400


def test_an_empty_path_queues_the_whole_root(client):
    client.post("/api/jobs", json=job_body(""))
    assert [j["source"] for j in client.get("/api/jobs?view=waiting").json()["items"]] == [
        "tv/Show/one.mkv",
        "tv/Show/two.mkv",
    ]


def test_errors_have_one_shape_and_pages_a_limit(client):
    for url in (
        "/api/rounds?limit=26",
        "/api/jobs?limit=26",
        "/api/media/browse?root=tv&limit=101",
    ):
        answer = client.get(url)
        assert answer.status_code == 422
        assert "limit" in answer.json()["detail"]


def test_browse_pages_by_cursor_and_reads_info(client):
    assert client.get("/api/media/roots").json() == ["tv", "movies", "home"]
    top = client.get("/api/media/browse", params={"root": "tv"}).json()
    assert [(e["path"], e["is_dir"]) for e in top["items"]] == [("Show", True)]
    query = {"root": "tv", "path": "Show", "limit": 1}
    first = client.get("/api/media/browse", params=query).json()
    second = client.get(
        "/api/media/browse", params={**query, "cursor": first["next_cursor"]}
    ).json()
    assert [first["items"][0]["path"], second["items"][0]["path"]] == [
        "Show/one.mkv",
        "Show/two.mkv",
    ]
    assert second["next_cursor"] is None
    info = client.get("/api/media/info", params={"root": "tv", "path": "Show/one.mkv"}).json()
    assert (info["width"], info["height"], info["frame_rate"]) == (160, 120, "25/1")
    assert info["audio_codecs"] == ["aac"]
