"""Settings: secrets from files, numbers within limits, and nothing secret in an error."""

from __future__ import annotations

from pathlib import Path

import pytest
from app.config import load_settings
from app.db import make_sessions
from app.main import create_app
from fastapi.testclient import TestClient
from pydantic import ValidationError
from pydantic_settings import SettingsError


@pytest.fixture
def secrets(tmp_path: Path) -> Path:
    folder = tmp_path / "secrets"
    folder.mkdir()
    (folder / "db_password").write_text("from-the-file\n")
    (folder / "plex_token").write_text("plex-from-file\n")
    return folder


def test_secrets_come_from_files_and_stay_out_of_a_repr(secrets):
    settings = load_settings(secrets)
    assert ":from-the-file@postgres:5432/openupscale" in settings.sqlalchemy_url()
    assert settings.plex_token.get_secret_value() == "plex-from-file"
    assert "from-the-file" not in repr(settings)
    assert "plex-from-file" not in repr(settings)


def test_the_earlier_variables_still_work(tmp_path, monkeypatch):
    monkeypatch.setenv("POSTGRES_PASSWORD", "from-the-environment")
    monkeypatch.setenv("PLEX_TOKEN", "token")
    monkeypatch.setenv("CELERY_BROKER_URL", "redis://queue:6379/0")
    monkeypatch.setenv("AI_GRADE", "off")
    settings = load_settings(tmp_path / "none")
    assert ":from-the-environment@" in settings.sqlalchemy_url()
    assert settings.plex_token.get_secret_value() == "token"
    assert settings.broker_url == "redis://queue:6379/0"
    assert settings.ai_grade is False


def test_an_empty_variable_means_the_default(monkeypatch):
    monkeypatch.setenv("DB_POOL_SIZE", "")
    assert load_settings().db_pool_size == 5


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("DB_POOL_SIZE", "0"),
        ("DB_POOL_SIZE", "many"),
        ("DB_POOL_TIMEOUT_S", "31"),
        ("DB_STATEMENT_TIMEOUT_MS", "0"),
        ("SESSION_MAX_AGE_S", "1"),
        ("AI_GRADE", "maybe"),
    ],
)
def test_a_wrong_setting_stops_the_start(monkeypatch, name, value):
    monkeypatch.setenv(name, value)
    with pytest.raises(ValidationError, match=name.lower()):
        load_settings()


def test_an_empty_passphrase_file_is_an_error_not_an_open_door(secrets):
    (secrets / "household_passphrase_argon2").write_text("")
    with pytest.raises(ValidationError):
        load_settings(secrets)


def test_a_passphrase_that_is_no_plain_file_is_not_ignored(secrets):
    (secrets / "household_passphrase_argon2").symlink_to("/nonexistent/elsewhere")
    with pytest.warns(UserWarning, match="could not be resolved"), pytest.raises(ValueError):
        load_settings(secrets)


def test_an_unreadable_database_password_stops_the_start(secrets):
    (secrets / "db_password").chmod(0)
    with pytest.raises((OSError, SettingsError)):
        load_settings(secrets)


@pytest.mark.parametrize("token", ["missing", "empty", "unreadable"])
def test_without_a_plex_token_every_page_still_works(
    settings, context, queue, secrets, monkeypatch, token
):
    """Settings as Compose gives them to somebody who has no Plex server."""
    path = secrets / "plex_token"
    if token == "missing":
        path.unlink()
    elif token == "empty":
        path.write_text("")
    else:
        path.chmod(0)
    monkeypatch.setenv("PLEX_URL", "")
    for name in ("media_dir", "output_dir", "work_dir", "model_store_dir"):
        monkeypatch.setenv(name.upper(), str(getattr(settings, name)))
    with TestClient(create_app(load_settings(secrets), context.sessions, queue)) as client:
        assert client.get("/api/system").json()["plex"] == "off"
        listed = client.get("/api/media/browse", params={"root": "tv", "path": "Show"})
        assert [item["name"] for item in listed.json()["items"]] == ["one.mkv", "two.mkv"]
        still = client.get("/api/media/thumb", params={"root": "tv", "path": "Show/one.mkv"})
        assert still.status_code == 200
        assert still.headers["content-type"] == "image/jpeg"
        for page in ("engines", "rounds", "jobs", "results", "profiles", "session"):
            assert client.get(f"/api/{page}").status_code == 200, page


@pytest.mark.parametrize("content", [None, "", "too-short-to-use"])
def test_an_unusable_gate_secret_stops_the_start(tmp_path, monkeypatch, content):
    path = tmp_path / "gate"
    if content is not None:
        path.write_text(content)
    monkeypatch.setenv("GATE_SECRET_FILE", str(path))
    with pytest.raises(ValidationError) as refused:
        load_settings()
    assert "gate secret" in str(refused.value)
    assert "too-short" not in str(refused.value)


def test_the_pool_and_statement_timeout_reach_the_engine(secrets, monkeypatch):
    monkeypatch.setenv("DB_POOL_SIZE", "3")
    monkeypatch.setenv("DB_STATEMENT_TIMEOUT_MS", "1234")
    engine = make_sessions(load_settings(secrets)).kw["bind"]
    asked = {}

    def connect(*_args, **options):
        asked.update(options)
        raise ConnectionError("stop here")

    monkeypatch.setattr(engine.dialect, "connect", connect)
    with pytest.raises(ConnectionError):
        engine.connect()
    assert engine.pool.size() == 3
    assert asked["options"] == "-c statement_timeout=1234"
