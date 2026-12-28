"""One source of truth: every setting is documented, passed on and read, exactly once."""

from __future__ import annotations

import re
from pathlib import Path

import yaml
from app.config import Settings

ROOT = Path(__file__).resolve().parents[2]
COMPOSE = sorted(ROOT.glob("docker-compose*.y*ml"))
# Read by the scripts alone: Compose takes COMPOSE_FILE itself, and make_secrets.sh moves the token to a file.
OUTSIDE_COMPOSE = {"COMPOSE_FILE", "PLEX_TOKEN"}
# Given to containers for others than the app's Settings.
NOT_SETTINGS = {
    "WORKER_ROLE",
    "ENGINE_CACHE_DIR",
    "NVIDIA_DRIVER_CAPABILITIES",
    "NVIDIA_LICENSE_ACCEPTED",
    "POSTGRES_PASSWORD_FILE",
    "API_URL",
    "HOME",
}
# Settings that Compose has no say in: fixed inside the images, secrets from files, and runs without Compose.
NOT_PASSED = {
    "DATABASE_URL", "POSTGRES_PORT", "DB_PASSWORD", "POSTGRES_PASSWORD", "PLEX_TOKEN", "BROKER_URL",
    "SESSION_REDIS_URL", "REPO_ROOT", "OPENUPSCALE_ROOT", "HOUSEHOLD_PASSPHRASE_ARGON2",
}  # fmt: skip


def documented() -> list[str]:
    text = (ROOT / ".env.example").read_text()
    return re.findall(r"^([A-Z][A-Z0-9_]*)=", text, re.MULTILINE)


def settings_names() -> set[str]:
    names = set()
    for name, field in Settings.model_fields.items():
        alias = field.validation_alias
        names |= {str(choice).upper() for choice in (alias.choices if alias else [name])}
    return names


def passed_on() -> set[str]:
    """The variables that the containers of the app get."""

    class Loader(yaml.SafeLoader):
        """Compose's own tags (!override, !reset) keep their value."""

    Loader.add_multi_constructor("!", lambda loader, _tag, node: loader.construct_sequence(node))
    found = set()
    for file in COMPOSE:
        for name, service in yaml.load(file.read_text(), Loader)["services"].items():
            if name not in ("postgres", "redis"):
                found |= set((service or {}).get("environment") or {})
    return found


def test_the_example_names_each_setting_once_and_compose_or_a_script_reads_it():
    names = documented()
    assert len(names) == len(set(names))
    used = {n for file in COMPOSE for n in re.findall(r"\$\{([A-Z0-9_]+)", file.read_text())}
    assert used - set(names) == set(), "read by Compose and not in .env.example"
    assert set(names) - used - OUTSIDE_COMPOSE == set(), "in .env.example and read by nothing"


def test_the_app_reads_what_compose_passes_and_compose_passes_what_the_app_reads():
    known = settings_names()
    assert passed_on() - known - NOT_SETTINGS == set(), "given to a container, read by nothing"
    assert known - passed_on() - NOT_PASSED == set(), "a setting that nobody can set"


def test_the_example_says_what_the_code_does_without_it():
    """A default that is written down twice is the same twice."""
    text = (ROOT / ".env.example").read_text()
    given = dict(re.findall(r"^([A-Z][A-Z0-9_]*)=(.*)$", text, re.MULTILINE))
    passed = passed_on()
    for name, value in given.items():
        field = Settings.model_fields.get(name.lower())
        if field and name in passed and value and not name.endswith(("_DIR", "_URL")):
            typed = Settings.model_validate({name.lower(): value})
            assert getattr(typed, name.lower()) == field.default, name


def test_only_one_settings_file_is_left():
    for script in [ROOT / "openupscale.sh", *(ROOT / "scripts").glob("*.sh")]:
        assert not re.search(r"source .*config\.local", script.read_text()), script
