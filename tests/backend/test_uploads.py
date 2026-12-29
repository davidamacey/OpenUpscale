"""Uploads over the tus protocol: what may come in, how much, and how it goes on after a break."""

from __future__ import annotations

import shutil
from collections import namedtuple
from types import SimpleNamespace

import pytest
from app.api import uploads as routes
from app.main import create_app
from app.models import Preferences, UploadSet
from app.services import uploads
from app.services.signin import Household
from argon2 import PasswordHasher
from fastapi.testclient import TestClient
from limits.storage import MemoryStorage
from sqlalchemy import update
from upload_client import TUS, announce, files, send, start, upload

DATA = b"0123456789"


def limited(client, context, queue, **changed) -> TestClient:
    settings = context.settings.model_copy(update=changed)
    return TestClient(create_app(settings, context.sessions, queue))


def test_a_file_that_broke_off_goes_on_where_it_was(client, queue):
    made = start(client)
    url = announce(client, made["id"], "Trip/a.jpg", 10).headers["location"]
    assert send(client, url, DATA[:4]).headers["upload-offset"] == "4"
    (seen,) = files(client, made["id"])
    assert (seen["received"], seen["status"], seen["url"]) == (4, "receiving", url)
    assert (seen["name"], seen["modified_ms"]) == ("Trip/a.jpg", 5)
    assert client.head(url, headers=TUS).headers["upload-offset"] == "4"
    assert send(client, url, DATA, 0).status_code == 409
    assert ("uploads",) not in queue.sent
    assert send(client, url, DATA[4:], 4).status_code == 204
    assert files(client, made["id"])[0]["status"] == "checking"
    assert queue.sent == [("uploads",)]
    # The last answer was lost: asked again, all of it is there.
    assert client.head(url, headers=TUS).headers["upload-offset"] == "10"


def test_the_address_does_not_guess_the_name_of_the_server(client):
    made = announce(client, start(client)["id"], "a.jpg", 3, {"X-Forwarded-Host": "elsewhere"})
    assert made.headers["location"].startswith("/api/uploads/files/")


@pytest.mark.parametrize("name", ["../../a.jpg", "-rf.jpg", 'it\'s\n"a".jpg', "a" * 300 + ".jpg"])
def test_a_name_never_leaves_the_folder_of_its_upload(client, name):
    made = start(client)
    upload(client, made["id"], name, DATA)
    (seen,) = files(client, made["id"])
    assert seen["name"] == name
    assert seen["path"].startswith(made["path"] + "/")
    assert ".." not in seen["path"] and "\n" not in seen["path"]


def test_files_of_the_same_name_are_all_kept(client):
    made = start(client)
    for _ in range(3):
        upload(client, made["id"], "image.jpg", DATA)
    paths = [seen["path"].split("/")[1] for seen in files(client, made["id"])]
    assert paths == ["image.jpg", "image (2).jpg", "image (3).jpg"]


@pytest.mark.parametrize(
    ("media", "name", "size", "why"),
    [
        ("photo", "a.jpg", 0, "empty"),
        ("photo", "a.exe", 5, "not a photo"),
        ("photo", "film.mkv", 5, "not a photo"),
        ("photo", "a.jpg", 2 * 10**9, "over 1 GB"),
        ("video", "a.jpg", 5, "not a video"),
        ("video", "list.m3u8", 5, "not a video"),
    ],
)
def test_what_cannot_be_used_is_refused_before_it_is_sent(client, media, name, size, why):
    made = start(client, media)
    answer = announce(client, made["id"], name, size)
    assert answer.status_code == 400
    assert why in answer.json()["detail"]
    assert files(client, made["id"]) == []


def test_two_files_that_together_have_no_room_are_not_both_taken(client, context, queue):
    small = limited(client, context, queue, upload_max_total_gb=1)
    made = start(small, "video")
    assert announce(small, made["id"], "a.mkv", 6 * 10**8).status_code == 201
    answer = announce(small, made["id"], "b.mkv", 6 * 10**8)
    assert answer.status_code == 413
    assert "0.4 GB" in answer.json()["detail"]
    limits = small.get("/api/uploads/limits").json()
    assert (limits["used_bytes"], limits["free_bytes"]) == (6 * 10**8, 4 * 10**8)
    refused = small.post("/api/uploads", json={"media": "video", "files": 1, "bytes": 5 * 10**8})
    assert refused.status_code == 413


def test_the_free_space_of_the_disk_is_kept_also_for_what_is_still_to_come(
    client, context, monkeypatch
):
    usage = namedtuple("usage", "total used free")
    monkeypatch.setattr(shutil, "disk_usage", lambda _: usage(0, 0, 15 * 10**9))
    with context.sessions.begin() as session:
        session.execute(update(Preferences).values(min_free_disk_gb=10))
    made = start(client, "video")
    assert announce(client, made["id"], "a.mkv", 4 * 10**9).status_code == 201
    answer = announce(client, made["id"], "b.mkv", 2 * 10**9)
    assert answer.status_code == 413
    assert "10 GB of the disk" in answer.json()["detail"]


def test_an_upload_has_a_largest_number_of_files(client, context):
    made = start(client)
    with context.sessions.begin() as session:
        session.execute(update(UploadSet).values(files=5000))
    assert announce(client, made["id"], "a.jpg", 5).status_code == 413


@pytest.mark.parametrize(
    "headers",
    [{"Upload-Defer-Length": "1"}, {"Upload-Concat": "partial"}, {"Upload-Length": "x"}],
)
def test_what_the_protocol_allows_and_we_do_not(client, headers):
    made = start(client)
    assert announce(client, made["id"], "a.jpg", 5, headers).status_code == 400
    assert files(client, made["id"]) == []


def test_the_extensions_that_are_off_are_not_announced(client):
    offered = client.options("/api/uploads/files/", headers=TUS).headers["tus-extension"]
    assert "concatenation" not in offered and "creation" in offered


def test_a_part_is_bounded(client):
    url = announce(client, start(client, "video")["id"], "a.mkv", 10**8).headers["location"]
    too_big = {"Content-Length": str(uploads.MAX_PART_BYTES + 1)}
    assert send(client, url, b"x", **too_big).status_code == 413
    assert send(client, url, iter([b"x"])).status_code == 411
    assert client.head(url, headers=TUS).headers["upload-offset"] == "0"


def test_more_than_was_declared_is_refused(client):
    made = start(client)
    url = announce(client, made["id"], "a.jpg", 5).headers["location"]
    assert send(client, url, DATA).status_code >= 400
    assert files(client, made["id"])[0]["status"] == "receiving"
    # What was sent in vain is not in the file.
    assert send(client, url, DATA[:5]).status_code == 204


@pytest.mark.parametrize("name", ["..%2f..%2fapp.db", "x", "A" * 32])
def test_only_a_transfer_has_an_address(client, name):
    assert client.head(f"/api/uploads/files/{name}", headers=TUS).status_code == 404


def test_only_so_many_parts_arrive_at_once():
    bounds = routes._Bounds()
    for n in range(routes.MAX_TRANSFERS):
        bounds._begin(f"{n}", "5")
    with pytest.raises(routes.HTTPException) as twice:
        bounds._begin("0", "5")
    with pytest.raises(routes.HTTPException) as busy:
        bounds._begin("new", "5")
    assert (twice.value.status_code, busy.value.status_code) == (423, 503)


def test_a_part_gives_its_place_back(client, monkeypatch):
    monkeypatch.setattr(routes, "MAX_TRANSFERS", 1)
    made = start(client)
    for name in ("a.jpg", "b.jpg"):
        url = announce(client, made["id"], name, 10).headers["location"]
        assert send(client, url, DATA, 7).status_code == 409
        assert send(client, url, DATA).status_code == 204


def test_another_site_cannot_upload(client):
    made = start(client)
    foreign = {"Origin": "https://evil.example"}
    assert announce(client, made["id"], "a.jpg", 5, foreign).status_code == 403
    asked = client.post(
        "/api/uploads", json={"media": "photo", "files": 1, "bytes": 1}, headers=foreign
    )
    assert asked.status_code == 403


def test_a_harmless_method_cannot_stand_for_another(client):
    url = announce(client, start(client)["id"], "a.jpg", 5).headers["location"]
    disguised = {**TUS, "X-HTTP-Method-Override": "PATCH", "Upload-Offset": "0"}
    assert client.get(url, headers=disguised).status_code == 400


def test_with_a_passphrase_nobody_uploads_without_it(context, queue):
    hashed = PasswordHasher(time_cost=1, memory_cost=8, parallelism=1).hash("a household phrase")
    sign_in = Household(hashed, 600, None, MemoryStorage())
    locked = TestClient(create_app(context.settings, context.sessions, queue, sign_in))
    for method, path in (("POST", ""), ("PATCH", f"/{'a' * 32}"), ("HEAD", f"/{'a' * 32}")):
        answer = locked.request(method, f"/api/uploads/files{path}", headers=TUS)
        assert answer.status_code == 401


def test_turned_off_nothing_comes_in_but_what_is_there_can_go(client, context, queue):
    made = start(client)
    off = limited(client, context, queue, uploads=False)
    limits = off.get("/api/uploads/limits").json()
    assert limits["enabled"] is False
    assert "UPLOADS=on" in limits["reason"]
    assert (
        off.post("/api/uploads", json={"media": "photo", "files": 1, "bytes": 1}).status_code == 400
    )
    assert announce(off, made["id"], "a.jpg", 5).status_code == 400
    assert off.delete(f"/api/uploads/{made['id']}").status_code == 204


def test_a_file_can_be_taken_back(client, context):
    made = start(client)
    url = announce(client, made["id"], "a.jpg", 10).headers["location"]
    send(client, url, DATA[:3])
    assert client.delete(url, headers=TUS).status_code == 204
    assert files(client, made["id"]) == []
    assert client.get("/api/uploads/limits").json()["used_bytes"] == 0
    assert [p.name for p in uploads.incoming(context.settings).iterdir() if p.is_file()] == []


def test_the_lists_are_read_in_pages(client):
    made = [start(client, media)["id"] for media in ("photo", "video", "photo")]
    for n in range(3):
        announce(client, made[0], f"{n}.jpg", 5)
    first = client.get("/api/uploads", params={"media": "photo", "limit": 1}).json()
    assert [row["id"] for row in first["items"]] == [made[2]]
    then = client.get("/api/uploads", params={"media": "photo", "cursor": first["next_cursor"]})
    assert [row["id"] for row in then.json()["items"]] == [made[0]]
    path = f"/api/uploads/{made[0]}/files"
    one = client.get(path, params={"limit": 2}).json()
    rest = client.get(path, params={"limit": 2, "cursor": one["next_cursor"]}).json()
    assert [row["name"] for row in one["items"] + rest["items"]] == ["0.jpg", "1.jpg", "2.jpg"]
    assert rest["next_cursor"] is None


def test_a_long_file_is_never_in_memory_as_a_whole(client, context):
    """Part after part goes to the disk; the storage keeps nothing."""
    storage = routes._Storage(str(uploads.incoming(context.settings)))
    assert storage._pending == {}
    url = announce(client, start(client, "video")["id"], "a.mkv", 2**21).headers["location"]
    for n in range(4):
        assert send(client, url, bytes(2**19), n * 2**19).status_code == 204
        file = uploads.part(context.settings, uuid_of(url))
        assert file.stat().st_size == (n + 1) * 2**19


def uuid_of(url: str):
    return SimpleNamespace(hex=url.rsplit("/", 1)[1])


def test_uploads_are_no_media_folder_in_the_list(client):
    names = str(client.get("/api/media/roots").json())
    assert "tv" in names and "uploads" not in names
