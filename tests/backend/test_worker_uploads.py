"""What the downloader does with what was uploaded: look at it, put it in its place, delete it when it is old."""

from __future__ import annotations

import io
import os
import shutil
from datetime import timedelta
from uuid import UUID

import photo_rows as rows
import pytest
from app.models import UploadSet, utcnow
from app.services import photo_files, uploads
from app.services.errors import Unavailable
from app.worker import recover
from app.worker import uploads as worker
from conftest import job_body
from PIL import Image
from sqlalchemy import update
from upload_client import announce, files, send, start, upload


def picture(format_: str = "PNG") -> bytes:
    kept = io.BytesIO()
    Image.linear_gradient("L").convert("RGB").save(kept, format_)
    return kept.getvalue()


def checked(client, context, media: str, *sent: tuple[str, bytes]) -> tuple[dict, list[dict]]:
    made = start(client, media)
    for name, data in sent:
        upload(client, made["id"], name, data)
    worker.run_waiting(context)
    return made, files(client, made["id"])


def age(context, days: float, folder: str) -> None:
    with context.sessions.begin() as session:
        session.execute(
            update(UploadSet)
            .where(UploadSet.folder == folder)
            .values(last_used_at=utcnow() - timedelta(days=days))
        )


def there(client, made: dict) -> bool:
    return client.get(f"/api/uploads/{made['id']}").status_code == 200


def test_a_photo_is_used_like_one_of_a_media_folder(client, context):
    made, (seen,) = checked(client, context, "photo", ("Trip/a.png", picture()))
    assert (seen["status"], seen["path"]) == ("ready", f"{made['path']}/Trip/a.png")
    listed = client.get(
        "/api/photos/browse", params={"root": "uploads", "path": f"{made['path']}/Trip"}
    )
    assert [item["name"] for item in listed.json()["items"]] == ["a.png"]
    incoming = uploads.incoming(context.settings)
    assert [p for p in incoming.iterdir() if p.is_file() and not p.suffix] == []


def test_a_video_is_queued_from_its_upload(client, context, sample):
    made, (seen,) = checked(client, context, "video", ("one.mkv", sample.read_bytes()))
    assert seen["status"] == "ready"
    asked = client.post("/api/jobs", json={**job_body(seen["path"]), "root": "uploads"})
    assert asked.status_code == 200, asked.text
    # The folder of an upload says nothing to a person.
    (batch,) = client.get("/api/batches").json()["items"]
    assert batch["label"] == f"{made['name']}/one.mkv"
    assert client.delete(f"/api/uploads/{made['id']}").status_code == 409


@pytest.mark.parametrize("name", ["a.jpg", "a"])
def test_the_content_decides_the_ending_of_a_photo(client, context, name):
    _, (seen,) = checked(client, context, "photo", (name, picture()))
    assert (seen["path"].split("/")[1], seen["name"]) == ("a.png", name)


def test_what_cannot_be_read_is_refused_and_the_others_go_on(client, context):
    made, seen = checked(client, context, "photo", ("bad.jpg", b"<html>"), ("good.png", picture()))
    assert [row["status"] for row in seen] == ["refused", "ready"]
    assert seen[0]["note"]
    assert not list(context.settings.upload_dir.rglob("bad*"))
    assert client.get(f"/api/uploads/{made['id']}").json()["bytes"] == len(picture())


def test_a_list_that_points_to_another_file_is_no_video(client, context, sample):
    """It would show any video that lies beside it, whoever sent that."""
    incoming = uploads.incoming(context.settings)
    incoming.mkdir()
    shutil.copy(sample, incoming / "other.mkv")
    text = b"ffconcat version 1.0\nfile 'other.mkv'\n"
    _, (seen,) = checked(client, context, "video", ("trick.mkv", text))
    assert seen["status"] == "refused"


def test_photos_wait_when_the_machine_is_busy(client, context, monkeypatch):
    def busy(*_, **__):
        raise Unavailable("many photos are being read")

    with monkeypatch.context() as patch:
        patch.setattr(photo_files, "facts_of", busy)
        _, (seen,) = checked(client, context, "photo", ("a.png", picture()))
    assert seen["status"] == "checking"
    assert worker.look(context, utcnow())
    worker.run_waiting(context)
    assert client.get("/api/uploads").json()["items"][0]["ready"] == 1


def test_a_check_that_was_interrupted_after_the_move_is_finished(client, context):
    made = start(client)
    url = upload(client, made["id"], "a.png", picture())
    place = context.settings.upload_dir / made["path"] / "a.png"
    place.parent.mkdir()
    os.replace(uploads.part(context.settings, UUID(url.rsplit("/", 1)[1])), place)
    worker.run_waiting(context)
    assert files(client, made["id"])[0]["status"] == "ready"


def test_the_sweep_finds_a_file_whose_end_was_not_stored(client, context, queue, monkeypatch):
    made = start(client)
    data = picture()
    url = announce(client, made["id"], "a.png", len(data)).headers["location"]
    with monkeypatch.context() as patch:
        patch.setattr(uploads, "arrived", lambda *_: None)
        send(client, url, data)
    assert files(client, made["id"])[0]["status"] == "receiving"
    recover.downloader(context, queue, utcnow() - timedelta(minutes=2))
    assert ("uploads",) in queue.sent
    worker.run_waiting(context)
    assert files(client, made["id"])[0]["status"] == "ready"


def test_the_sweep_leaves_a_file_that_still_arrives(client, context, queue):
    made = start(client)
    url = announce(client, made["id"], "a.png", 100).headers["location"]
    send(client, url, b"x" * 50)
    recover.downloader(context, queue, utcnow())
    assert ("uploads",) not in queue.sent


def test_a_transfer_that_stopped_goes_away_after_a_day(client, context):
    made = start(client)
    url = announce(client, made["id"], "a.png", 100).headers["location"]
    send(client, url, b"x" * 50)
    worker.clean(context, utcnow() + timedelta(hours=23))
    assert len(files(client, made["id"])) == 1
    worker.clean(context, utcnow() + timedelta(hours=25))
    assert there(client, made) is False
    assert not [p for p in uploads.incoming(context.settings).iterdir() if p.is_file()]
    assert client.get("/api/uploads/limits").json()["used_bytes"] == 0


def test_an_upload_goes_away_after_its_last_use_and_not_before(client, context):
    made, _ = checked(client, context, "photo", ("a.png", picture()))
    folder = context.settings.upload_dir / made["path"]
    age(context, 6.9, made["path"])
    worker.clean(context, utcnow())
    assert folder.is_dir()
    age(context, 7.1, made["path"])
    worker.clean(context, utcnow())
    assert not folder.exists() and not there(client, made)


@pytest.mark.parametrize("kind", ["job", "preview", "blind_round", "rendering"])
def test_an_upload_that_something_needs_stays(client, context, kind):
    made, (seen,) = checked(client, context, "photo", ("a.png", picture()))
    if kind in ("job", "preview"):
        row = getattr(rows, kind)(root="uploads", path=seen["path"])
    else:
        row = rows.blind_round(status="ready" if kind == "blind_round" else "rendering")
        row.clips[0].root, row.clips[0].path = "uploads", seen["path"]
    with context.sessions.begin() as session:
        session.add(row)
    age(context, 100, made["path"])
    worker.clean(context, utcnow())
    assert there(client, made)
    assert client.delete(f"/api/uploads/{made['id']}").status_code == 409


def test_a_finished_job_counts_as_a_use(client, context):
    made, (seen,) = checked(client, context, "photo", ("a.png", picture()))
    with context.sessions.begin() as session:
        ended = utcnow() - timedelta(days=2)
        session.add(rows.job(root="uploads", path=seen["path"], status="done", finished_at=ended))
    age(context, 30, made["path"])
    worker.clean(context, utcnow())
    assert there(client, made)
    worker.clean(context, utcnow() + timedelta(days=6))
    assert not there(client, made)


def test_only_folders_of_uploads_that_are_gone_are_deleted(client, context):
    checked(client, context, "photo", ("a.png", picture()))
    root = context.settings.upload_dir
    old = (utcnow() - timedelta(days=8)).timestamp()
    for name in ("2026-01-01_0123abcd", "2026-01-02_0123abcd", "my own folder"):
        (root / name).mkdir()
        os.utime(root / name, (old, old) if name != "2026-01-02_0123abcd" else None)
    worker.clean(context, utcnow())
    assert not (root / "2026-01-01_0123abcd").exists()
    assert (root / "2026-01-02_0123abcd").exists() and (root / "my own folder").exists()


@pytest.mark.parametrize("results", [False, True])
def test_results_go_only_when_that_is_asked_for(client, context, results):
    made, (seen,) = checked(client, context, "photo", ("a.png", picture()))
    result = context.settings.output_dir / "uploads" / made["path"] / "a.2x.span.png"
    result.parent.mkdir(parents=True)
    result.write_bytes(b"x")
    other = context.settings.output_dir / "home/b.png"
    other.parent.mkdir()
    other.write_bytes(b"x")
    with context.sessions.begin() as session:
        session.add(rows.job(root="uploads", path=seen["path"], status="done", target="uploads/x"))
        session.add(rows.job("b.png", status="done"))
    answer = client.delete(f"/api/uploads/{made['id']}", params={"results": results})
    assert answer.status_code == 204
    assert not (context.settings.upload_dir / made["path"]).exists()
    assert result.exists() is not results and other.exists()
    assert len(client.get("/api/jobs").json()["items"]) == (1 if results else 2)
