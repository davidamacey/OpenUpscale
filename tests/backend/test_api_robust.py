"""The API under load, without its database, and asked by pages of other sites."""

from __future__ import annotations

import asyncio
import os
import threading
import time

import pytest
from app.main import create_app
from app.repositories import state
from app.services import stills
from conftest import job_body
from fastapi.testclient import TestClient
from test_api_blind import make_ready, new_round, outputs


def test_a_playing_video_holds_no_database_connection(client, context):
    created = new_round(client)
    make_ready(context, created)
    pool = context.sessions.kw["bind"].pool
    held = []

    async def play() -> None:
        asked = []

        async def receive() -> dict:
            if asked:
                await asyncio.Event().wait()  # the browser stays connected
            asked.append(1)
            return {"type": "http.request", "body": b"", "more_body": False}

        async def send(message: dict) -> None:
            if message["type"] == "http.response.body":
                held.append(pool.checkedout())

        path = f"/api/outputs/{outputs(created)[0]['id']}/video"
        scope = {
            "type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": "GET",
            "scheme": "http", "path": path, "raw_path": path.encode(), "query_string": b"",
            "root_path": "", "headers": [(b"host", b"testserver")],
            "client": ("127.0.0.1", 1), "server": ("testserver", 80),
        }  # fmt: skip
        await client.app(scope, receive, send)

    asyncio.run(play())
    assert held
    assert set(held) == {0}


START = "/api/system/smoke"


@pytest.mark.parametrize("path", [START, "/api/engines/span/download"])
def test_without_sign_in_another_site_can_start_nothing(client, queue, path):
    foreign = [
        {"origin": "http://evil.example"},
        {"origin": "http://testserver:8080"},
        {"origin": "null"},
        {"origin": "https://evil.example", "sec-fetch-site": "cross-site"},
        {"sec-fetch-site": "cross-site"},
        {"sec-fetch-site": "same-site"},
    ]
    for headers in foreign:
        assert client.post(path, headers=headers).status_code == 403, headers
    assert queue.sent == []


@pytest.mark.parametrize(
    "host",
    ["192.168.1.20:5480", "[fd00::1]:5480", "localhost:5480", "nas", "nas.local:5480",  # public-scan: ok
     "upscale.example.org"],
)  # fmt: skip
def test_the_open_app_is_reached_by_address_and_by_any_name(client, host):
    assert client.get("/api/media/roots", headers={"host": host}).status_code == 200
    page = {"host": host, "origin": f"http://{host}"}
    assert client.post(START, headers=page).status_code == 200


def test_other_apps_and_scripts_that_send_no_origin_can_use_it(client):
    headers = {"host": "openupscale-frontend:8080", "user-agent": "curl/8"}
    assert client.get("/api/jobs", headers=headers).status_code == 200
    assert client.post(START, headers=headers).status_code == 200


def test_a_link_in_another_app_opens_it_and_health_checks_answer(client):
    link = {"sec-fetch-site": "cross-site", "sec-fetch-mode": "navigate"}
    assert client.get("/api/session", headers=link).status_code == 200
    for path in ("/api/health", "/api/ready"):
        headers = {"host": "openupscale-frontend:8080", "origin": "http://suite.example"}
        assert client.get(path, headers=headers).status_code == 200


@pytest.mark.parametrize(
    "sent",
    [
        {"host": "upscale.example.org"},
        {"host": "openupscale-frontend:8080", "x-forwarded-host": "upscale.example.org"},
        {"host": "openupscale-frontend:8080", "sec-fetch-site": "same-origin"},
    ],
)
def test_it_works_behind_a_reverse_proxy_and_behind_the_gate(
    client, context, queue, tmp_path, sent
):
    headers = {"origin": "https://upscale.example.org", **sent}
    assert client.post(START, headers=headers).status_code == 200
    secret = tmp_path / "gate"
    secret.write_text("g" * 40)
    settings = context.settings.model_copy(update={"gate_secret_file": secret})
    gated = TestClient(create_app(settings, context.sessions, queue))
    headers["x-gate-secret"] = "g" * 40
    assert gated.post(START, headers=headers).status_code == 200
    foreign = {"host": "upscale.example.org", "x-gate-secret": "g" * 40}
    assert gated.post(START, headers={**foreign, "origin": "https://a.example"}).status_code == 403


def test_the_owner_can_limit_the_names(context, queue):
    settings = context.settings.model_copy(
        update={"allowed_hosts": "upscale.example.org, *.example.net"}
    )
    client = TestClient(create_app(settings, context.sessions, queue))
    expected = {
        "upscale.example.org": 200, "a.example.net:5480": 200, "192.168.1.20:5480": 200, "nas": 200,  # public-scan: ok
        "nas.local": 200, "[fd00::1]:5480": 200, "example.org": 400, "evil.example": 400,
        "192.168.1.20.evil.example": 400, "nas.local.evil.example": 400, "[": 400,  # public-scan: ok
    }  # fmt: skip
    for host, status in expected.items():
        assert client.get("/api/jobs", headers={"host": host}).status_code == status, host
        assert client.get("/api/health", headers={"host": host}).status_code == 200


def test_without_a_database_the_answer_is_a_503_in_the_contract(shaky, queue):
    client = TestClient(
        create_app(shaky.settings, shaky.sessions, queue), raise_server_exceptions=False
    )
    assert client.get("/api/ready").status_code == 200
    shaky.sessions.down = True
    for path in ("/api/jobs", "/api/ready"):
        answer = client.get(path)
        assert answer.status_code == 503
        assert answer.json() == {"detail": "the database does not answer, try again"}
        assert int(answer.headers["retry-after"]) > 0
    assert client.get("/api/health").status_code == 200


def test_waiting_pictures_leave_threads_for_the_rest(client, settings, monkeypatch):
    """More slow pictures than the server has threads, as a page over HTTP/2 can ask for."""
    release = threading.Event()
    monkeypatch.setattr(stills, "_extract", lambda *_: release.wait(30))
    show = settings.media_dir / "tv/Show"
    for number in range(45):
        os.link(show / "one.mkv", show / f"{number}.mkv")

    async def visit() -> tuple[list, float, int]:
        import httpx

        transport = httpx.ASGITransport(app=client.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as web:
            pictures = [
                asyncio.create_task(
                    web.get("/api/media/thumb", params={"root": "tv", "path": f"Show/{n}.mkv"})
                )
                for n in range(45)
            ]
            await asyncio.sleep(0.5)
            began = time.monotonic()
            health = await web.get("/api/health")
            waited = time.monotonic() - began
            # Two are being made; the others have to give up by themselves.
            while sum(task.done() for task in pictures) < 43 and time.monotonic() - began < 15:
                await asyncio.sleep(0.05)
            done = [task for task in pictures if task.done()]
            release.set()
            await asyncio.wait(pictures)
            return [task.result() for task in done], waited, health.status_code

    answers, waited, health = asyncio.run(visit())
    assert health == 200
    assert waited < 1
    busy = [answer for answer in answers if answer.status_code == 503]
    assert len(busy) == 43
    assert all(int(answer.headers["retry-after"]) > 0 for answer in busy)


def test_a_nul_character_is_refused_before_it_is_stored(client, context):
    created = new_round(client)
    body = {
        "name": "a\0b", "source_kind": "film", "engines": ["lanczos", "span"],
        "clips": [{"root": "tv", "path": "Show/one.mkv", "start_s": 0, "seconds": 2}],
    }  # fmt: skip
    assert client.post("/api/rounds", json=body).status_code == 422
    make_ready(context, created)
    scores = [{"output_id": o["id"], "rank": 1, "note": "a\0b"} for o in outputs(created)]
    answer = client.put(f"/api/rounds/{created['id']}/scores", json={"scores": scores})
    assert answer.status_code == 422


def test_a_file_name_that_is_not_utf8_is_left_out_and_counted(client, settings):
    show = settings.media_dir / "tv/Show"
    os.link(show / "one.mkv", os.fsencode(show) + b"/caf\xe9.mkv")
    answer = client.post("/api/jobs", json=job_body("Show"))
    assert answer.status_code == 200
    assert (answer.json()["batch"]["queued"], answer.json()["skipped"]) == (2, 1)
    (settings.media_dir / "tv/Odd").mkdir()
    os.link(show / "one.mkv", os.fsencode(settings.media_dir) + b"/tv/Odd/caf\xe9.mkv")
    refused = client.post("/api/jobs", json=job_body("Odd"))
    assert refused.status_code == 400
    assert "not valid UTF-8" in refused.json()["detail"]


def test_a_profile_is_saved_by_one_statement_that_cannot_collide(client, context):
    """Two first saves: both have looked, neither has written."""
    with context.sessions() as first:
        state.save_profile(first, "film", "span", None)
        first.commit()
        state.save_profile(first, "film", "vsr", None)
        first.commit()
    found = client.get("/api/profiles").json()
    assert found == [{"source_kind": "film", "engine": "vsr", "round_id": None}]
