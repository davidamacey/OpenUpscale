"""Browse photos, look at one, and queue them. The files are small and generated."""

from __future__ import annotations

import io
from datetime import timedelta

import photo_rows as rows
import pytest
from app.models import Job, Preferences, Profile, utcnow
from app.services import photo_files, photos
from conftest import install, on_card, queue_videos
from PIL import Image
from sqlalchemy import event, func, select


@pytest.fixture(autouse=True)
def models(context) -> None:
    install(context.settings, context.sessions, "x4plus", "webphoto")


def place(path: str = "a.png", root: str = "home") -> dict:
    return {"root": root, "path": path}


def ask(client, what: str, *paths: str, **choices) -> dict:
    body = {"photos": [place(path) for path in paths or ("a.png",)], **choices}
    answer = client.post(f"/api/photos/{what}", json=body)
    assert answer.status_code == 200, answer.text
    return answer.json()


def waiting(client) -> list[dict]:
    asked = {"view": "waiting", "media": "photo"}
    return client.get("/api/jobs", params=asked).json()["items"]


def targets(context) -> list[str]:
    with context.sessions() as session:
        return list(session.scalars(select(Job.target).order_by(Job.id)))


def finished(context, count: int = 3, seconds: int = 10, **fields) -> None:
    """Photos of 1 MP that ran one after the other, each taken from the queue long before its turn."""
    start = utcnow() - timedelta(hours=1)
    made = {
        "status": "done", "pixels": 1_000_000, "output_bytes": 2_000_000, "worker": "gpu0",
        "started_at": start, "engine": "x4plus",
    }  # fmt: skip
    with context.sessions.begin() as session:
        for n in range(count):
            ended = start + timedelta(seconds=seconds * (n + 1))
            row = {**made, "target": f"home/{n}.2x.x4plus.jpg", "finished_at": ended}
            session.add(rows.job(f"{n}.jpg", **row | fields))


def test_the_choices_name_the_model_of_each_kind(client, context):
    options = client.get("/api/photos/options").json()
    assert {kind["value"]: kind["engine"] for kind in options["kinds"]}["web-photo"] == "webphoto"
    assert [kind["value"] for kind in options["kinds"] if kind["default"]] == ["photo"]
    assert ".heic" in options["extensions"] and ".gif" not in options["extensions"]
    assert {clean["value"]: clean["engine"] for clean in options["cleans"]} == {
        "jpeg": "dejpg",
        "noise": "scunet",
    }
    assert [scale["value"] for scale in options["scales"]] == [2, 4]
    with context.sessions.begin() as session:
        session.add(Profile(source_kind="web-photo", engine="span"))
    kinds = client.get("/api/photos/options").json()["kinds"]
    assert {kind["value"]: kind["engine"] for kind in kinds}["web-photo"] == "span"


def test_a_folder_shows_photos_and_counts_the_rest(client, settings):
    rows.photo(settings, "Trip/b.png")
    for name in ("a.JPG", "c.gif", "raw.dng", "film.mkv", "notes.txt", ".hidden.jpg"):
        rows.photo(settings).rename(settings.media_dir / "home" / name)
    folder = client.get("/api/photos/browse", params={"root": "home"}).json()
    assert [item["name"] for item in folder["items"]] == ["Trip", "a.JPG", "c.gif", "raw.dng"]
    assert folder["others"] == 2
    first = client.get("/api/photos/browse", params={"root": "home", "limit": 1}).json()
    assert first["others"] == 2 and first["next_cursor"]


def test_the_picture_of_a_photo_is_small_upright_and_kept(client, settings, monkeypatch):
    exif = Image.Exif()
    exif[274] = 6
    exif[0x010F] = "a camera"
    rows.photo(settings, "a.jpg", (1200, 900), exif=exif)
    [item] = client.get("/api/photos/browse", params={"root": "home"}).json()["items"]
    answer = client.get(item["thumb_url"])
    assert (answer.status_code, answer.headers["content-type"]) == (200, "image/webp")
    with Image.open(io.BytesIO(answer.content)) as shown:
        assert shown.size == (360, 480)
    assert b"a camera" not in answer.content
    monkeypatch.setattr(photo_files, "draw", None)
    assert client.get(item["thumb_url"]).content == answer.content


def test_a_damaged_photo_has_no_picture_and_is_not_tried_again(client, settings, monkeypatch):
    (settings.media_dir / "home/a.jpg").write_bytes(b"\xff\xd8\xff nothing")
    asked = {"root": "home", "path": "a.jpg"}
    assert client.get("/api/media/thumb", params=asked).status_code == 404
    monkeypatch.setattr(photo_files, "draw", None)
    assert client.get("/api/media/thumb", params=asked).status_code == 404


def test_what_the_header_says(client, settings):
    rows.photo(settings, size=(64, 48))
    info = client.get("/api/photos/info", params=place()).json()
    assert (info["width"], info["height"], info["format"], info["bits"]) == (64, 48, "PNG", 8)
    (settings.media_dir / "home/b.jpg").write_text("text")
    for path, why in (
        ("b.jpg", "not a picture"),
        ("c.jpg", "no such file"),
        ("../x.jpg", "inside"),
    ):
        answer = client.get("/api/photos/info", params=place(path))
        assert answer.status_code in (400, 404) and why in answer.json()["detail"], answer.text


def test_a_photo_is_queued_with_what_was_chosen(client, settings, context):
    rows.photo(settings, "Trip/a.png")
    chosen = {"format": "jpeg", "quality": 80, "clean": None, "location": False}
    queued = ask(client, "jobs", "Trip/a.png", scale=4, kind="web-photo", settings=chosen)
    assert (queued["batch"]["label"], queued["batch"]["queued"]) == ("home/Trip/a.png", 1)
    [job] = waiting(client)
    assert (job["engine"], job["scale"], job["photo_settings"]) == ("webphoto", 4, chosen)
    assert (job["pixels"], job["preset"]) == (64 * 48, "Photo from the web")
    assert targets(context) == ["home/Trip/a.4x.webphoto.jpg"]


def test_a_batch_says_whether_it_is_of_photos_or_videos_also_when_it_is_over(client, settings):
    queue_videos(client)
    rows.photo(settings)
    batch = ask(client, "jobs")["batch"]
    assert batch["media"] == "photo"
    assert client.post(f"/api/batches/{batch['id']}/cancel").json()["media"] == "photo"
    listed = client.get("/api/batches").json()["items"]
    assert [found["media"] for found in listed][:2] == ["photo", "video"]


def test_a_folder_is_queued_once_whatever_was_named(client, settings, context):
    for name in ("a.png", "a.jpg", "deep/b.png", "deep/.hidden/c.png"):
        rows.photo(settings, f"Trip/{name}")
    plan = ask(client, "plan", "Trip", "Trip/a.png")
    assert (plan["label"], plan["new"], plan["already"]) == ("3 photos", 3, 0)
    assert waiting(client) == []
    assert ask(client, "jobs", "Trip")["batch"]["label"] == "home/Trip"
    # Those that differ in their extension only keep it.
    assert set(targets(context)) == {
        "home/Trip/a.png.2x.x4plus.png", "home/Trip/a.jpg.2x.x4plus.jpg", "home/Trip/deep/b.2x.x4plus.png",
    }  # fmt: skip
    again = ask(client, "jobs", "Trip")
    assert (again["batch"], again["already"]) == (None, 3)


def test_what_is_not_taken_is_named_with_the_reason_and_the_rest_goes_on(client, settings):
    rows.photo(settings, "good.png")
    home = settings.media_dir / "home"
    for name in ("raw.nef", "moving.gif", "text.jpg", "film.mkv"):
        (home / name).write_bytes(b"something else")
    left = ask(
        client, "jobs", "good.png", "raw.nef", "moving.gif", "text.jpg", "gone.png", "film.mkv"
    )
    why = {refusal["path"]: refusal["reason"] for refusal in left["refusals"]}
    assert (left["batch"]["queued"], left["refused"]) == (1, 5)
    assert "RAW" in why["home/raw.nef"] and "GIF" in why["home/moving.gif"]
    assert "not a picture" in why["home/text.jpg"] and "no such file" in why["home/gone.png"]
    assert why["home/film.mkv"] == "it is not a photo"


def test_transparency_and_size_are_known_before_anything_is_queued(client, settings, context):
    home = settings.media_dir / "home"
    Image.new("RGBA", (8, 8), (1, 2, 3, 9)).save(home / "a.webp")
    assert ask(client, "plan", "a.webp", settings={"format": "jpeg"})["refusals"][0]["reason"]
    ask(client, "jobs", "a.webp")
    # A WebP becomes a JPEG, but not with transparency.
    assert targets(context) == ["home/a.2x.x4plus.png"]


@pytest.mark.parametrize(
    ("on_existing", "result"),
    [("skip", (None, 1, [])), ("keep_both", (1, 0, ["home/a.2x.x4plus (2).png"]))],
)
def test_a_finished_photo_is_left_out_or_made_again(client, settings, context, on_existing, result):
    rows.photo(settings)
    made = settings.output_dir / "home/a.2x.x4plus.png"
    made.parent.mkdir()
    made.touch()
    queued = ask(client, "jobs", on_existing=on_existing)
    batch = queued["batch"] and queued["batch"]["queued"]
    assert (batch, queued["finished"], targets(context)) == result


def test_another_file_type_is_another_result(client, settings, context):
    rows.photo(settings)
    ask(client, "jobs")
    ask(client, "jobs", settings={"format": "tiff"})
    ask(client, "jobs", settings={"clean": None}, scale=4)
    assert targets(context) == [
        "home/a.2x.x4plus.png", "home/a.2x.x4plus.tif", "home/a.4x.x4plus.png",
    ]  # fmt: skip


@pytest.mark.parametrize(
    ("choices", "why"),
    [
        ({"engine": "vsr"}, "unknown engine"),
        ({"engine": "dejpg"}, "unknown engine"),
        ({"engine": "bhi-dat2"}, "not downloaded"),
        ({"settings": {"clean": "noise"}}, "SCUNet is not downloaded"),
        ({"card": 7}, "no card 7"),
        ({"photos": [{"root": "home", "path": "empty"}]}, "no photos"),
        ({"photos": [{"root": "home", "path": "../tv"}]}, "inside"),
    ],
)
def test_a_request_that_cannot_be_done_is_refused(client, settings, choices, why):
    rows.photo(settings)
    (settings.media_dir / "home/empty").mkdir()
    for what in ("plan", "jobs"):
        answer = client.post(f"/api/photos/{what}", json={"photos": [place()], **choices})
        assert answer.status_code == 400 and why in answer.json()["detail"], answer.text


def test_ten_thousand_photos_take_a_bounded_number_of_statements(client, context, monkeypatch):
    folder = context.settings.media_dir / "home/many"
    folder.mkdir()
    for n in range(10_000):
        (folder / f"{n:05}.jpg").touch()
    monkeypatch.setattr(photo_files, "facts_of", lambda *_, **__: [])
    ran = []
    engine = context.sessions.kw["bind"]
    event.listen(engine, "before_cursor_execute", lambda *seen: ran.append(seen[2]))
    queued = ask(client, "jobs", "many")
    assert queued["batch"]["queued"] == 10_000
    assert len(ran) < 60
    with context.sessions() as session:
        assert session.scalar(select(func.count()).select_from(Job)) == 10_000
    (folder / "one-more.jpg").touch()
    answer = client.post("/api/photos/plan", json={"photos": [place("many")]})
    assert answer.status_code == 400 and "10,000" in answer.json()["detail"]


def test_only_so_many_are_opened_and_the_rest_are_counted(client, settings, monkeypatch):
    for n in range(5):
        rows.photo(settings, f"{n}.png")
    monkeypatch.setattr(photos, "OPENED", 2)
    plans = [ask(client, "plan", *(f"{n}.png" for n in range(5))) for _ in range(3)]
    # What was opened before is known.
    assert [(plan["new"], plan["unread"]) for plan in plans] == [(5, 3), (5, 1), (5, 0)]


def test_time_and_size_come_from_photos_that_were_made_before(client, context):
    rows.photo(context.settings, "a.jpg", (1000, 1000))
    unknown = ask(client, "plan", "a.jpg")
    assert (unknown["time_s"], unknown["size_bytes"]) == (None, None)
    finished(context)
    known = ask(client, "plan", "a.jpg")
    # Each took 10 s, not the 20 and 30 s since it was taken from the queue.
    assert known["time_s"] == {"low": 8, "high": 15}
    assert known["size_bytes"]["low"] < 2_000_000 < known["size_bytes"]["high"]
    assert ask(client, "plan", "a.jpg", scale=4)["time_s"] is None
    on_card(context, 1)
    rows.photo(context.settings, "b.jpg", (1000, 1000))
    both = ask(client, "plan", "a.jpg", "b.jpg")
    assert both["time_s"] == {"low": 8, "high": 15}, "two cards share them"


def test_the_queue_counts_photos_beside_the_videos(client, context):
    finished(context)
    rows.photo(context.settings, "a.jpg", (1000, 1000))
    ask(client, "jobs", "a.jpg")
    report = client.get("/api/queue").json()
    assert (report["waiting"], report["waiting_s"], report["hold"]) == (1, 10, None)


def test_a_photo_says_what_it_waits_for(client, context):
    rows.photo(context.settings)
    ask(client, "jobs")
    assert waiting(client)[0]["waits_for"] is None
    with context.sessions.begin() as session:
        session.get_one(Preferences, 1).min_free_gpu_mb = 50_000
    assert "photos start from" in waiting(client)[0]["waits_for"]


def test_cancel_retry_and_move_work_as_for_videos(client, settings, queue):
    for name in ("a.png", "b.png"):
        rows.photo(settings, name)
        ask(client, "jobs", name)
    first, second = waiting(client)
    assert client.post(f"/api/jobs/{second['id']}/move", json={"to": "top"}).status_code == 200
    assert [job["id"] for job in waiting(client)] == [second["id"], first["id"]]
    assert client.post(f"/api/jobs/{first['id']}/cancel").json()["status"] == "cancelled"
    assert client.post(f"/api/jobs/{first['id']}/retry").json()["status"] == "queued"
    assert client.post(f"/api/batches/{second['batch']['id']}/cancel").json()["cancelled"] == 1
    assert queue.sent == [], "the lane of the photos needs no message"


def test_saved_settings_of_photos(client, context):
    made = client.post(
        "/api/photos/presets",
        json={"name": "Scans", "kind": "old-photo", "scale": 4, "default": True,
              "settings": {"format": "tiff"}},
    )  # fmt: skip
    assert made.status_code == 200, made.text
    preset = made.json()
    assert (preset["uses"], preset["installed"], preset["default"]) == ("x4plus", True, True)
    assert "4x" in preset["summary"] and "TIFF" in preset["summary"]
    other = client.post("/api/photos/presets", json={"name": "Web", "engine": "webphoto"}).json()
    assert client.post("/api/photos/presets", json={"name": "Web"}).status_code == 409
    changed = client.put(
        f"/api/photos/presets/{other['id']}", json={"name": "Web", "default": True}
    ).json()
    assert (changed["engine"], changed["default"]) == (None, True)
    listed = client.get("/api/photos/presets").json()
    assert [(row["name"], row["default"]) for row in listed] == [("Scans", False), ("Web", True)]
    assert (
        client.post("/api/photos/presets", json={"name": "x", "engine": "vsr"}).status_code == 400
    )
    assert client.delete(f"/api/photos/presets/{other['id']}").status_code == 204
    with context.sessions() as session:
        assert session.get_one(Preferences, 1).default_photo_preset is None
    assert client.delete(f"/api/photos/presets/{other['id']}").status_code == 404


def finished_job(client, context, size=(600, 400)) -> dict:
    rows.photo(context.settings, size=size)
    ask(client, "jobs")
    result = context.settings.output_dir / "home/a.2x.x4plus.png"
    result.parent.mkdir(exist_ok=True)
    Image.new("RGB", (size[0] * 2, size[1] * 2), "red").save(result)
    with context.sessions.begin() as session:
        session.scalars(select(Job)).one().status = "done"
    return client.get("/api/jobs").json()["items"][0]


@pytest.mark.parametrize(
    ("of", "area", "size"),
    [("result", None, (2048, 1365)), ("source", None, (2000, 1333)),
     ("result", "10,20,100,50", (200, 100)), ("source", "10,20,100,50", (100, 50))],
)  # fmt: skip
def test_a_finished_photo_is_shown_beside_its_source(client, context, of, area, size):
    job = finished_job(client, context, (2000, 1333))
    asked = {"of": of} | ({"area": area} if area else {})
    answer = client.get(f"/api/jobs/{job['id']}/picture", params=asked)
    assert (answer.status_code, answer.headers["content-type"]) == (200, "image/webp")
    with Image.open(io.BytesIO(answer.content)) as shown:
        assert shown.size == size


def test_a_picture_that_cannot_be_shown_is_an_error(client, context):
    job = finished_job(client, context)
    url = f"/api/jobs/{job['id']}/picture"
    for area, code in (("0,0,0,5", 400), ("590,0,20,20", 400), ("0,0,1100,10", 400), ("x", 422)):
        assert client.get(url, params={"area": area}).status_code == code, area
    with context.sessions.begin() as session:
        session.add(rows.blind_round())
    hidden = client.get(url)
    assert hidden.status_code == 409 and "blind round" in hidden.json()["detail"]
    assert client.get(url, params={"area": "100,100,50,50"}).status_code == 200
    assert client.get(url, params={"of": "source"}).status_code == 200
    (context.settings.output_dir / job["output"]).unlink()
    assert client.get(url, params={"area": "100,100,50,50"}).status_code == 404
    assert client.post(f"/api/jobs/{job['id']}/preview", json={"seconds": 3}).status_code == 400
