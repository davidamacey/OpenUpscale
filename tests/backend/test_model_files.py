"""The files of the models: downloaded, checked and removed one by one, by the real script on a small store."""

from __future__ import annotations

import hashlib
import os
import shutil
from collections import namedtuple

import pytest
from app.main import create_app
from app.models import Job, utcnow
from app.repositories import model_files as repo
from app.services import engines
from app.worker import model_files, process, recover
from app.worker.context import Context
from conftest import ROOT, FakeQueue, job_body, queue_videos
from fastapi.testclient import TestClient
from test_api_blind import new_round

GOOD = b"the right weights of a model" * 400


class Shop:
    """An app whose model store is empty, and whose manifest leads to files of this test."""

    def __init__(self, context: Context, folder) -> None:
        self.folder, self.queue = folder, FakeQueue()
        (folder / "scripts").mkdir(parents=True)
        (folder / "models").mkdir()
        for name in ("fetch_models.sh", "env_file.sh"):
            shutil.copy(ROOT / "scripts" / name, folder / "scripts" / name)
        shutil.copy(ROOT / "VERSION", folder / "VERSION")
        rows = [("# name", "group", "file", "sha256", "url", "licence", "bytes")]
        for name in ("span", "x2plus", "anime", "general", "webphoto"):
            group = "photo" if name == "webphoto" else "core"
            source = folder / f"{name}.source"
            source.write_bytes(name.encode() + GOOD)
            digest = hashlib.sha256(source.read_bytes()).hexdigest()
            size = str(source.stat().st_size)
            rows.append((name, group, f"{name}.pth", digest, f"file://{source}", "MIT", size))
        (folder / "models/manifest.tsv").write_text("\n".join("\t".join(r) for r in rows) + "\n")
        self.store = context.settings.model_store_dir
        for path in self.store.iterdir():
            path.unlink()
        settings = context.settings.model_copy(update={"repo_root": folder, "ai_grade": False})
        self.context = Context(settings, context.sessions)
        self.client = TestClient(create_app(settings, context.sessions, self.queue))

    def card(self, engine: str) -> dict:
        return next(e for e in self.client.get("/api/engines").json() if e["id"] == engine)

    def state(self, engine: str) -> str:
        return self.card(engine)["state"]

    def ask(self, engine: str, action: str = "download"):
        if action == "remove":
            return self.client.delete(f"/api/engines/{engine}/weights")
        return self.client.post(f"/api/engines/{engine}/{action}")

    def work(self) -> None:
        model_files.run_waiting(self.context)

    def sweep(self) -> None:
        recover.downloader(self.context, self.queue, utcnow())

    def get(self, engine: str) -> dict:
        assert self.ask(engine).status_code == 200
        self.work()
        return self.card(engine)


@pytest.fixture
def shop(context, tmp_path) -> Shop:
    return Shop(context, tmp_path / "shop")


def test_a_model_is_downloaded_checked_used_and_removed(shop, monkeypatch):
    card = shop.card("x2plus")
    assert (card["state"], card["installed"], card["removable"]) == ("missing", False, False)
    assert card["size_bytes"] == len(GOOD) + len("x2plus")
    refused = shop.client.post("/api/jobs", json=job_body("Show/one.mkv", engine="x2plus"))
    assert refused.status_code == 400

    # Two clicks start one download.
    assert [shop.ask("x2plus").json()["state"] for _ in range(2)] == ["waiting", "waiting"]
    shop.work()
    card = shop.card("x2plus")
    assert (card["state"], card["installed"], card["removable"]) == ("ready", True, True)
    assert (shop.store / "x2plus.pth").read_bytes() == b"x2plus" + GOOD
    ran = []
    monkeypatch.setattr(process, "run", lambda *args, **_: ran.append(args))
    shop.work()
    assert shop.ask("x2plus").json()["state"] == "ready"
    shop.work()
    assert ran == []

    assert len(queue_videos(shop.client, engine="x2plus")) == 1
    job = shop.client.get("/api/jobs").json()["items"][0]
    in_use = shop.ask("x2plus", "remove")
    assert (in_use.status_code, "queue" in in_use.json()["detail"]) == (409, True)
    shop.client.post(f"/api/jobs/{job['id']}/cancel")
    assert shop.ask("x2plus", "remove").json()["state"] == "waiting"
    shop.work()
    assert (shop.state("x2plus"), list(shop.store.iterdir())) == ("missing", [])


def test_how_far_a_download_is(shop, monkeypatch):
    shop.ask("span")
    seen = []

    def run(_command, **options):
        for size in (100, len(GOOD) + len("span")):
            (shop.store / "span.pth.part").write_bytes(b"x" * size)
            options["on_log"]("downloading span")
            card = shop.card("span")
            seen.append((card["state"], card["bytes_done"]))
        return process.Done(1, "FAIL span: checksum does not match, the download was deleted")

    monkeypatch.setattr(process, "run", run)
    shop.work()
    assert seen == [("downloading", 100), ("checking", 0)]
    card = shop.card("span")
    assert (card["state"], card["installed"]) == ("failed", False)
    assert "checksum does not match" in card["note"]


def test_an_interrupted_download_goes_on_where_it_stopped(shop, monkeypatch):
    shop.ask("span")
    whole = (shop.folder / "span.source").read_bytes()
    with shop.context.sessions.begin() as session:
        assert repo.claim_next(session, utcnow()).name == "span"
    # What a resumed download already has is not fetched again: these bytes differ from the source's.
    (shop.store / "span.pth.part").write_bytes(b"\0" * 100)
    shop.queue.sent.clear()
    shop.sweep()
    assert ("model_files",) in shop.queue.sent
    shop.work()
    assert "checksum does not match" in shop.card("span")["note"]

    (shop.store / "span.pth.part").write_bytes(whole[:100])
    assert shop.get("span")["state"] == "ready"
    assert (shop.store / "span.pth").read_bytes() == whole


def test_a_wrong_file_is_damaged_and_never_ready(shop):
    (shop.store / "anime.pth").write_bytes(b"not a model")
    assert (shop.state("anime"), shop.card("anime")["installed"]) == ("checking", False)
    shop.sweep()
    shop.work()
    card = shop.card("anime")
    assert (card["state"], card["installed"], card["removable"]) == ("damaged", False, False)
    assert shop.get("anime")["state"] == "ready"
    # It was there before: another program's file, also after it was repaired.
    assert shop.card("anime")["removable"] is False


def test_a_file_that_changes_is_checked_again(shop):
    shop.get("span")
    file = shop.store / "span.pth"
    file.write_bytes(b"x" * file.stat().st_size)
    assert shop.card("span")["installed"] is False
    shop.sweep()
    shop.work()
    card = shop.card("span")
    assert (card["state"], card["removable"]) == ("damaged", False)
    file.unlink()
    shop.sweep()
    assert shop.state("span") == "missing"


def test_a_check_can_be_asked_for(shop):
    shop.get("span")
    file = shop.store / "span.pth"
    before = file.stat()
    file.write_bytes(b"x" * before.st_size)
    os.utime(file, ns=(before.st_atime_ns, before.st_mtime_ns))
    assert shop.state("span") == "ready"
    assert shop.ask("span", "verify").json()["state"] == "waiting"
    shop.work()
    assert shop.state("span") == "damaged"


def test_only_its_own_plain_file_is_removed(shop):
    (shop.store / "general.pth").write_bytes((shop.folder / "general.source").read_bytes())
    shop.sweep()
    shop.work()
    assert shop.state("general") == "ready"
    refused = shop.ask("general", "remove")
    assert (refused.status_code, "not downloaded by this app" in refused.json()["detail"]) == (
        409,
        True,
    )

    shop.get("span")
    elsewhere = shop.folder / "elsewhere.pth"
    shutil.move(shop.store / "span.pth", elsewhere)
    (shop.store / "span.pth").symlink_to(elsewhere)
    assert shop.state("span") == "ready"
    assert shop.ask("span", "remove").status_code == 200
    shop.work()
    assert elsewhere.is_file()
    assert (shop.store / "span.pth").is_symlink()
    card = shop.card("span")
    assert (card["state"], "link" in card["note"]) == ("ready", True)
    assert shop.ask("vsr", "remove").status_code == 400
    assert shop.ask("vsr").status_code == 400
    assert shop.ask("nothing").status_code == 404


def test_a_refused_removal_says_nothing_about_a_blind_round(shop):
    """A round is rendered with span. Asking for each model must not tell which ones are in it."""
    for engine in ("span", "anime"):
        shop.get(engine)
    round_ = new_round(shop.client)
    answers = [shop.ask(engine, "remove") for engine in ("span", "anime")]
    assert [answer.status_code for answer in answers] == [409, 409]
    assert answers[0].json() == answers[1].json()
    shop.client.post(f"/api/rounds/{round_['id']}/cancel")
    assert shop.ask("anime", "remove").status_code == 200


def test_a_model_that_is_needed_by_now_is_kept(shop):
    shop.get("span")
    shop.ask("span", "remove")
    with shop.context.sessions.begin() as session:
        session.add(
            Job(root="tv", path="a", engine="span", height=480, motion="auto", target="a", log="")
        )
    shop.work()
    assert (shop.state("span"), (shop.store / "span.pth").is_file()) == ("ready", True)


def test_without_space_nothing_is_fetched(shop, monkeypatch):
    usage = namedtuple("usage", "total used free")
    monkeypatch.setattr(model_files.shutil, "disk_usage", lambda _: usage(1, 1, 1000))
    card = shop.get("span")
    assert (card["state"], "space" in card["note"]) == ("failed", True)
    assert list(shop.store.iterdir()) == []


def test_every_suggested_model_is_fetched_at_once(shop):
    shop.get("span")
    states = {e["id"]: e["state"] for e in shop.client.post("/api/engines/download").json()}
    assert states == {
        "lanczos": "built-in",
        "span": "ready",
        "x2plus": "missing",
        "anime": "waiting",
        "general": "missing",
        "x4plus": "missing",
        "webphoto": "waiting",
        "anime6b": "missing",
        "vsr": "built-in",
        "vsr-ultra": "built-in",
        "bhi-dat2": "missing",
        "bhi-dat2-clean": "missing",
        "public2x": "missing",
        "hfa2k": "missing",
        "text2hd": "missing",
        "dejpg": "missing",
        "fbcnn": "missing",
        "scunet": "missing",
    }


def test_the_cards_say_what_a_model_is_for(client):
    cards = {e["id"]: e for e in client.get("/api/engines").json()}
    span = cards["span"]
    assert "live-action" in span["kinds"]
    assert span["cost"] == "light"
    assert "noise" in span["weak_at"]
    assert span["licence_page"].startswith("https://")
    assert cards["lanczos"]["licence_page"] is None
    assert {e["cost"] for e in cards.values()} <= {"light", "medium", "heavy", "extreme"}
    assert set(cards) == set(engines.catalogue())
