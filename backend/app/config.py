"""Settings from the environment, and secrets from the files that Compose mounts in /run/secrets.

A secret's file has the name of its field. Values are checked when a process starts, and a refused
one is named without its value.
https://docs.pydantic.dev/latest/concepts/pydantic_settings/#secrets
"""

from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Any, Self

from pydantic import AliasChoices, Field, SecretStr, model_validator
from pydantic.fields import FieldInfo
from pydantic_settings import (
    BaseSettings,
    PydanticBaseSettingsSource,
    SecretsSettingsSource,
    SettingsConfigDict,
)
from sqlalchemy.engine import URL

LOG = logging.getLogger("openupscale.config")
MEDIA_ROOT_NAMES = ("tv", "movies", "home", "pictures")
# What people upload is a media folder of its own, below which each upload has a folder.
UPLOADS = "uploads"
SECRETS_DIR = Path("/run/secrets")
MIN_GATE_SECRET = 32
PLACEHOLDER = "change-me"
REPO_ROOT = Path(__file__).resolve().parents[2]


class _SecretFiles(SecretsSettingsSource):
    """Plex is optional: a token that cannot be read turns it off instead of stopping the app."""

    def get_field_value(self, field: FieldInfo, field_name: str) -> tuple[Any, str, bool]:
        try:
            return super().get_field_value(field, field_name)
        except (OSError, ValueError) as error:
            if field_name != "plex_token":
                raise
            LOG.warning("Plex is off: its token cannot be read (%s)", type(error).__name__)
            return None, field_name, False


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        frozen=True,
        env_ignore_empty=True,
        extra="ignore",
        hide_input_in_errors=True,
        populate_by_name=True,
    )

    # Set for a run without Compose; otherwise the address is made of the parts below.
    database_url: str = Field(default="", repr=False)
    postgres_host: str = "postgres"
    postgres_port: int = Field(default=5432, ge=1, le=65535)
    postgres_db: str = "openupscale"
    postgres_user: str = "openupscale"
    db_password: SecretStr | None = Field(
        default=None, validation_alias=AliasChoices("db_password", "postgres_password")
    )
    # Connections each process may hold, and how long a request waits for one.
    db_pool_size: int = Field(default=5, ge=1, le=50)
    db_pool_timeout_s: float = Field(default=5, gt=0, le=30)
    db_statement_timeout_ms: int = Field(default=10_000, ge=100, le=600_000)

    broker_url: str = Field(
        default="redis://redis:6379/0",
        validation_alias=AliasChoices("broker_url", "celery_broker_url"),
    )
    # Sessions and sign-in attempts: a database of their own beside the queue.
    session_redis_url: str = "redis://redis:6379/1"

    # The card of this worker, as nvidia-smi numbers it on the host. The api and the downloader have none.
    worker_gpu: int = Field(default=0, ge=0, le=99)

    repo_root: Path = Field(
        default=REPO_ROOT, validation_alias=AliasChoices("repo_root", "openupscale_root")
    )
    media_dir: Path = Path("/media")
    output_dir: Path = Path("/output")
    work_dir: Path = Path("/work")
    model_store_dir: Path = Path("/models")

    # Off: what is there can still be used and deleted.
    uploads: bool = True
    upload_dir: Path = Path("/uploads")
    upload_max_total_gb: int = Field(default=100, ge=1, le=1_000_000)
    # Days after its last use.
    upload_keep_days: int = Field(default=7, ge=1, le=3650)

    plex_url: str = ""
    plex_token: SecretStr = SecretStr("")
    ai_grade: bool = True
    # Compares faces on this machine; off until the owner turns it on.
    ai_grade_faces: bool = False

    # Empty: the page opens under any name. Otherwise only under these (upscale.example.org,*.example.net) and
    # under addresses and names of a home network.
    allowed_hosts: str = ""

    # Sign-in is on while this secret exists (scripts/set_passphrase.sh).
    household_passphrase_argon2: SecretStr | None = Field(default=None, min_length=1)
    session_max_age_s: int = Field(default=2_592_000, ge=60)
    # Set by docker-compose.gate.yaml only: a gate in front signs people in.
    gate_secret_file: Path | None = None
    sign_out_url: str = ""

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: SecretsSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        files = _SecretFiles(settings_cls, secrets_dir=file_secret_settings.secrets_dir)
        return init_settings, env_settings, files

    @model_validator(mode="after")
    def _gate_secret_is_usable(self) -> Self:
        if self.gate_secret_file and len(self.gate_secret() or "") < MIN_GATE_SECRET:
            raise ValueError(f"the gate secret needs at least {MIN_GATE_SECRET} characters")
        return self

    @model_validator(mode="after")
    def _database_password_was_chosen(self) -> Self:
        if self.db_password and self.db_password.get_secret_value() == PLACEHOLDER:
            raise ValueError("the database password is a placeholder: run scripts/make_secrets.sh")
        return self

    def gate_secret(self) -> str | None:
        if self.gate_secret_file is None:
            return None
        try:
            return self.gate_secret_file.read_text(encoding="utf-8").strip()
        except (OSError, UnicodeDecodeError) as error:
            raise ValueError(f"cannot read the gate secret ({type(error).__name__})") from None

    def sqlalchemy_url(self) -> str:
        if self.database_url:
            return self.database_url
        return URL.create(
            "postgresql+psycopg",
            username=self.postgres_user,
            password=self.db_password.get_secret_value() if self.db_password else None,
            host=self.postgres_host,
            port=self.postgres_port,
            database=self.postgres_db,
        ).render_as_string(hide_password=False)

    def allowed_host_names(self) -> list[str]:
        return [name.strip() for name in self.allowed_hosts.split(",") if name.strip()]

    @property
    def openupscale(self) -> Path:
        return self.repo_root / "openupscale.sh"

    def media_roots(self) -> dict[str, Path]:
        """The mounted media folders and the uploads, by the name the browser uses."""
        found = {name: self.media_root(name) for name in (*MEDIA_ROOT_NAMES, UPLOADS)}
        return {name: path for name, path in found.items() if path.is_dir()}

    def media_root(self, name: str) -> Path:
        return self.upload_dir if name == UPLOADS else self.media_dir / name


def load_settings(secrets_dir: Path = SECRETS_DIR) -> Settings:
    settings = Settings(_secrets_dir=secrets_dir if secrets_dir.is_dir() else None)
    # A folder or a link to elsewhere is skipped above; that must not leave the app open.
    passphrase = secrets_dir / "household_passphrase_argon2"
    if settings.household_passphrase_argon2 is None and os.path.lexists(passphrase):
        raise ValueError(f"{passphrase} is not a plain file")
    return settings
