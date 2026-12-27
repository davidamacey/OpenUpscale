"""Household sign-in and the home gate, over every route the API has."""

from __future__ import annotations

import io

import pytest
from app import passphrase
from app.main import create_app
from app.services.signin import PER_MINUTE, Household, household
from argon2 import PasswordHasher
from fastapi.testclient import TestClient
from limits.storage import MemoryStorage
from pydantic import SecretStr
from redis.exceptions import ConnectionError as RedisDown

PASSPHRASE = "a long household phrase"
GATE = "g" * 40
OPEN = {"/api/health", "/api/ready", "/api/session"}


class Store:
    def __init__(self) -> None:
        self.kept: dict[str, int] = {}
        self.down = False

    def _check(self) -> None:
        if self.down:
            raise RedisDown("down")

    def set(self, name, value, *, ex) -> None:
        self._check()
        self.kept[name] = ex

    def exists(self, name) -> int:
        self._check()
        return int(name in self.kept)

    def delete(self, name) -> None:
        self._check()
        self.kept.pop(name, None)


@pytest.fixture(scope="module")
def hashed() -> str:
    return PasswordHasher(time_cost=1, memory_cost=8, parallelism=1).hash(PASSPHRASE)


@pytest.fixture
def store() -> Store:
    return Store()


def browser(context, queue, hashed, store) -> TestClient:
    sign_in = Household(hashed, 600, store, MemoryStorage())
    return TestClient(create_app(context.settings, context.sessions, queue, sign_in))


@pytest.fixture
def locked(context, queue, hashed, store) -> TestClient:
    return browser(context, queue, hashed, store)


@pytest.fixture
def gated(context, queue, tmp_path) -> TestClient:
    path = tmp_path / "gate_secret"
    path.write_text(GATE + "\n")
    settings = context.settings.model_copy(
        update={"gate_secret_file": path, "sign_out_url": "https://auth.example.org/logout"}
    )
    return TestClient(create_app(settings, context.sessions, queue))


def every_route(client: TestClient) -> list[tuple[str, str]]:
    """Method and address of every route, pictures and videos included, and the API's own pages."""
    paths = client.app.openapi()["paths"]
    found = [
        (method.upper(), path.replace("{", "").replace("}", ""))
        for path, methods in paths.items()
        for method in methods
        if path not in OPEN
    ]
    assert any(path.startswith("/api/outputs/") for _, path in found)
    assert ("GET", "/api/media/thumb") in found
    return [*found, ("GET", "/api/docs"), ("GET", "/api/openapi.json"), ("GET", "/api/nothing")]


def sign_in(client: TestClient, words: str = PASSPHRASE, **headers: str):
    return client.post("/api/session", json={"passphrase": words}, headers=headers)


def test_without_a_passphrase_everything_is_open(client):
    assert client.get("/api/session").json() == {
        "mode": "open", "signed_in": True, "sign_out_url": None,
    }  # fmt: skip
    assert client.get("/api/media/roots").status_code == 200
    assert sign_in(client).status_code == 409


def test_every_route_needs_the_session(locked):
    for method, path in every_route(locked):
        assert locked.request(method, path).status_code == 401, (method, path)
    assert locked.get("/api/health").status_code == 200
    assert locked.get("/api/session").json()["signed_in"] is False


def test_signing_in_opens_and_signing_out_closes(locked, store):
    answer = sign_in(locked)
    assert answer.status_code == 204, answer.text
    cookie = answer.headers["set-cookie"].lower()
    assert "httponly" in cookie
    assert "samesite=lax" in cookie
    assert "secure" not in cookie
    token = locked.cookies["openupscale_session"]
    assert token not in str(store.kept)
    assert list(store.kept.values()) == [600]
    assert locked.get("/api/session").json() == {
        "mode": "passphrase", "signed_in": True, "sign_out_url": None,
    }  # fmt: skip
    assert locked.get("/api/media/roots").status_code == 200
    assert locked.delete("/api/session").status_code == 204
    locked.cookies.set("openupscale_session", token)
    assert locked.get("/api/media/roots").status_code == 401


def test_the_cookie_is_secure_on_https(locked):
    answer = sign_in(locked, origin="https://testserver")
    assert "secure" in answer.headers["set-cookie"].lower()


def test_a_wrong_passphrase_is_refused_and_attempts_are_limited(locked):
    for _ in range(5):
        assert sign_in(locked, "wrong", **{"x-real-ip": "192.0.2.1"}).status_code == 401
    refused = sign_in(locked, **{"x-real-ip": "192.0.2.1"})
    assert refused.status_code == 429
    assert 0 < int(refused.headers["retry-after"]) <= 60
    assert sign_in(locked, **{"x-real-ip": "192.0.2.2"}).status_code == 204


def test_one_client_cannot_lock_the_others_out(locked):
    """Five wrong tries a minute for as long as it likes; another client still gets in."""
    limiter = locked.app.state.household._limiter
    answers = []
    for _ in range(12):
        for _ in range(5):
            answers.append(sign_in(locked, "wrong", **{"x-real-ip": "192.0.2.1"}).status_code)
        # The next minute. Hours stay as they are.
        limiter.clear(PER_MINUTE, "sign-in", "192.0.2.1")
    assert answers.count(401) == 10
    assert sign_in(locked, **{"x-real-ip": "192.0.2.2"}).status_code == 204


def test_signing_in_correctly_uses_up_no_attempts(locked):
    limiter = locked.app.state.household._limiter
    for _ in range(40):
        assert sign_in(locked, **{"x-real-ip": "192.0.2.1"}).status_code == 204
        limiter.clear(PER_MINUTE, "sign-in", "192.0.2.1")


def test_a_new_passphrase_signs_everybody_out(context, queue, hashed, store):
    before = browser(context, queue, hashed, store)
    sign_in(before)
    other = PasswordHasher(time_cost=1, memory_cost=8, parallelism=1).hash("another passphrase")
    after = browser(context, queue, other, store)
    after.cookies = before.cookies
    assert after.get("/api/media/roots").status_code == 401


def test_a_refused_body_does_not_repeat_the_passphrase(locked):
    answer = sign_in(locked, "x" * 201)
    assert answer.status_code == 422
    assert "xxx" not in answer.text


def test_no_redis_means_no_entry(locked, store):
    sign_in(locked)
    store.down = True
    assert locked.get("/api/media/roots").status_code == 503
    assert sign_in(locked).status_code == 503


def test_another_site_cannot_act_with_the_cookie(locked):
    sign_in(locked)
    foreign = locked.post("/api/system/smoke", headers={"origin": "http://testserver:8080"})
    assert foreign.status_code == 403
    own = locked.post("/api/system/smoke", headers={"origin": "http://testserver"})
    assert own.status_code == 200


def test_the_gate_is_the_only_way_in(gated):
    for method, path in [*every_route(gated), ("GET", "/api/session")]:
        for headers in ({}, {"x-gate-secret": GATE[:-1]}):
            assert gated.request(method, path, headers=headers).status_code == 403, (method, path)
    assert gated.get("/api/health").status_code == 200
    through = {"x-gate-secret": GATE}
    assert gated.get("/api/media/roots", headers=through).status_code == 200
    assert gated.get("/api/session", headers=through).json() == {
        "mode": "gate", "signed_in": True, "sign_out_url": "https://auth.example.org/logout",
    }  # fmt: skip


def test_the_real_store_is_used_when_a_passphrase_is_set(settings, hashed):
    assert household(settings) is None
    # Nothing connects before the first request.
    locked = settings.model_copy(update={"household_passphrase_argon2": SecretStr(hashed)})
    assert isinstance(household(locked), Household)


def test_the_hash_is_printed_and_a_short_passphrase_refused(monkeypatch, capsys):
    monkeypatch.setattr("sys.stdin", io.StringIO("too short\n"))
    assert passphrase.main() == 1
    assert capsys.readouterr().out == ""
    monkeypatch.setattr("sys.stdin", io.StringIO(PASSPHRASE + "\n"))
    assert passphrase.main() == 0
    assert PasswordHasher().verify(capsys.readouterr().out.strip(), PASSPHRASE)
