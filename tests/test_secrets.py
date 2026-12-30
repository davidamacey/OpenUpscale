"""Secret files, sign-in switch and database copy, with a stand-in for Docker."""

import re
from pathlib import Path

import pytest
from test_setup import ROOT, Machine, edit_env, install_web

OLD, NEW = "openupscale_postgres_data", "openupscale_postgres18_data"

# PostgreSQL in both containers: "old" answers from old.rows, "new" from new.rows.
DATABASE = """#!/usr/bin/env bash
echo "$*" >> "$FAKE/docker.log"
case "$*" in
    "volume inspect "*) grep -qxF "$3" "$FAKE/volumes" ;;
    "compose up "*) echo openupscale_postgres18_data >> "$FAKE/volumes" ;;
    "volume rm "*) sed -i "/^$3\\$/d" "$FAKE/volumes" ;;
    "exec "*pg_dump*) echo "the dump" ;;
    "compose exec "*pg_restore*) cat > "$FAKE/restored"; exit "${FAKE_RESTORE:-0}" ;;
    "exec "*psql*) cat "$FAKE/old.rows" ;;
    "compose exec "*psql*) cat "$FAKE/new.rows" ;;
    *app.passphrase*) cat > "$FAKE/typed"; printf '%s\\n' "${FAKE_HASH-\\$argon2id\\$stand-in}" ;;
esac
"""


@pytest.fixture
def machine(tmp_path: Path) -> Machine:
    made = Machine(tmp_path)
    install_web(made)
    return made


@pytest.fixture
def upgrade(machine: Machine) -> Machine:
    """The web app as installed before PostgreSQL 18."""
    (machine.fake / "bin/docker").write_text(DATABASE)
    (machine.fake / "docker.log").unlink()
    (machine.fake / "volumes").write_text(f"{OLD}\n")
    for name in ("old.rows", "new.rows"):
        (machine.fake / name).write_text("jobs|12\nrounds|3\n")
    return machine


def add_to_env(machine: Machine, text: str) -> None:
    with (machine.repo / ".env").open("a") as env_file:
        env_file.write(text)


def volumes(machine: Machine) -> list[str]:
    return (machine.fake / "volumes").read_text().split()


def test_values_in_env_are_moved_and_never_printed(machine: Machine) -> None:
    (machine.repo / "secrets/db_password").unlink()
    add_to_env(machine, "POSTGRES_PASSWORD='old password'\n")
    edit_env(machine, "PLEX_TOKEN", "PLEX_TOKEN=tok-123")
    result = machine.run("scripts/make_secrets.sh")
    assert result.returncode == 0, result.stderr
    assert machine.secret("db_password") == "old password"
    assert machine.secret("plex_token") == "tok-123"
    env = (machine.repo / ".env").read_text()
    for value in ("old password", "tok-123"):
        assert value not in env + result.stdout + result.stderr
    assert machine.setting("APP_PORT") == "5480"
    again = machine.run("scripts/make_secrets.sh")
    assert again.returncode == 0, again.stderr
    assert machine.secret("plex_token") == "tok-123"


@pytest.mark.parametrize("token", ["missing", "empty", "unreadable"])
def test_setup_doctor_and_start_work_without_plex(machine: Machine, token: str) -> None:
    edit_env(machine, "PLEX_URL", "PLEX_URL=")
    path = machine.repo / "secrets/plex_token"
    if token != "missing":
        path.write_text("")
        path.chmod(0 if token == "unreadable" else 0o600)
    services = "postgres redis api worker downloader frontend"
    for result in (
        machine.setup("--yes"),
        machine.doctor(FAKE_SERVICES=services),
        machine.run("openupscale.sh", "start"),
    ):
        assert result.returncode == 0, result.stdout + result.stderr


def test_compose_needs_no_file_for_an_optional_secret() -> None:
    """A `secrets:` entry whose file is missing would stop `docker compose up`."""
    compose = (ROOT / "docker-compose.yml").read_text()
    declared = compose.split("\nsecrets:\n")[1]
    assert re.findall(r"^  (\w+):", declared, re.MULTILINE) == ["db_password"]
    assert "target: /run/secrets\n" in compose


def test_two_different_passwords_are_not_guessed_between(machine: Machine) -> None:
    kept = machine.secret("db_password")
    add_to_env(machine, "POSTGRES_PASSWORD=another\n")
    result = machine.run("scripts/make_secrets.sh")
    assert result.returncode != 0
    assert "Delete the wrong one" in result.stderr
    assert "another" not in result.stdout + result.stderr
    assert machine.secret("db_password") == kept
    assert machine.setting("POSTGRES_PASSWORD") == "another"


def test_a_value_compose_reads_differently_is_left_to_the_owner(machine: Machine) -> None:
    edit_env(machine, "PLEX_TOKEN", "PLEX_TOKEN=a$b")
    result = machine.run("scripts/make_secrets.sh")
    assert result.returncode != 0
    assert "PLEX_TOKEN" in result.stderr
    assert machine.setting("PLEX_TOKEN") == "a$b"


def test_doctor_names_missing_and_open_secrets(machine: Machine) -> None:
    password = machine.repo / "secrets/db_password"
    password.chmod(0o644)
    assert "must be mode 600" in machine.doctor().stdout
    password.unlink()
    assert "no database password" in machine.doctor().stdout


def test_doctor_says_whether_the_network_needs_to_sign_in(machine: Machine) -> None:
    assert "without sign-in" not in machine.doctor().stdout
    edit_env(machine, "APP_BIND", "APP_BIND=0.0.0.0")
    assert "WARN  web app is open to your network without sign-in" in machine.doctor().stdout
    (machine.repo / "secrets/household_passphrase_argon2").write_text("hash")
    assert "asks for the household passphrase" in machine.doctor().stdout


def type_passphrase(machine: Machine, typed: str, **env: str):
    return machine.run("scripts/set_passphrase.sh", typed=typed, **env)


def test_the_passphrase_is_typed_twice_and_only_its_hash_kept(upgrade: Machine) -> None:
    target = upgrade.repo / "secrets/household_passphrase_argon2"
    assert type_passphrase(upgrade, "one phrase\nanother\n").returncode != 0
    assert not target.exists()
    result = type_passphrase(upgrade, " a phrase \\ here\n a phrase \\ here\n")
    assert result.returncode == 0, result.stderr
    assert (upgrade.fake / "typed").read_text() == " a phrase \\ here\n"
    assert "a phrase" not in upgrade.docker_log() + result.stdout + result.stderr
    assert target.read_text() == "$argon2id$stand-in\n"
    assert target.stat().st_mode & 0o077 == 0
    assert type_passphrase(upgrade, "x\nx\n", FAKE_HASH="").returncode != 0
    assert target.read_text() == "$argon2id$stand-in\n"
    assert upgrade.run("scripts/set_passphrase.sh", "--off").returncode == 0
    assert not target.exists()


def test_start_waits_until_the_database_is_copied(upgrade: Machine) -> None:
    refused = upgrade.run("openupscale.sh", "start")
    assert refused.returncode != 0
    assert "migrate_pg17_to_18.sh" in refused.stderr
    assert "compose up" not in upgrade.docker_log()
    (upgrade.fake / "volumes").write_text(f"{OLD}\n{NEW}\n")
    assert upgrade.run("openupscale.sh", "start").returncode == 0
    assert "compose up -d" in upgrade.docker_log()


def test_start_does_not_wait_when_the_database_is_in_a_folder(upgrade: Machine) -> None:
    add_to_env(upgrade, "DB_DATA_DIR=/srv/openupscale/postgres\n")
    assert upgrade.run("openupscale.sh", "start").returncode == 0
    assert "compose up -d" in upgrade.docker_log()


def test_the_database_is_copied_and_the_old_one_kept(upgrade: Machine) -> None:
    result = upgrade.run("scripts/migrate_pg17_to_18.sh")
    assert result.returncode == 0, result.stdout + result.stderr
    assert (upgrade.fake / "restored").read_text() == "the dump\n"
    (dump,) = (upgrade.repo / "results/backups").iterdir()
    assert dump.stat().st_mode & 0o077 == 0
    assert "jobs|12" in result.stdout
    assert volumes(upgrade) == [OLD, NEW]
    log = upgrade.docker_log().splitlines()
    assert "volume rm" not in "\n".join(log)
    stopped = log.index("compose stop")
    started = next(i for i, line in enumerate(log) if line.startswith("run -d"))
    assert stopped < started


@pytest.mark.parametrize("fault", ["restore", "rows"])
def test_a_failed_copy_removes_only_what_it_made(upgrade: Machine, fault: str) -> None:
    if fault == "rows":
        (upgrade.fake / "new.rows").write_text("jobs|11\nrounds|3\n")
    env = {"FAKE_RESTORE": "1"} if fault == "restore" else {}
    result = upgrade.run("scripts/migrate_pg17_to_18.sh", **env)
    assert result.returncode != 0
    assert "is as it was" in result.stderr
    assert volumes(upgrade) == [OLD]
    assert f"volume rm {OLD}" not in upgrade.docker_log()


def test_an_existing_new_database_is_never_overwritten(upgrade: Machine) -> None:
    (upgrade.fake / "volumes").write_text(f"{OLD}\n{NEW}\n")
    result = upgrade.run("scripts/migrate_pg17_to_18.sh")
    assert result.returncode != 0
    assert "exists already" in result.stderr
    assert "compose stop" not in upgrade.docker_log()
    assert volumes(upgrade) == [OLD, NEW]
