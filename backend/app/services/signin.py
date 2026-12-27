"""Household sign-in, as in OpenSuite: one passphrase, sessions and attempt limits in Redis.

A session is a random token. Redis keeps only its hash, keyed with the passphrase hash, so a new
passphrase signs everybody out.
https://argon2-cffi.readthedocs.io/en/stable/howto.html
https://limits.readthedocs.io/en/stable/strategies.html#moving-window
"""

from __future__ import annotations

import hashlib
import hmac
import logging
import math
import secrets
import time
from typing import NoReturn, Protocol

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from limits import RateLimitItem, RateLimitItemPerHour, RateLimitItemPerMinute
from limits.storage import MemoryStorage, RedisStorage
from limits.strategies import MovingWindowRateLimiter
from redis import Redis
from redis.exceptions import RedisError

from app.config import Settings
from app.services.errors import NotSignedIn, TooManyAttempts, Unavailable

LOG = logging.getLogger("openupscale.signin")
PREFIX = "openupscale:session:"
PER_MINUTE = RateLimitItemPerMinute(5)
# Failures only. One client reaches its own limit long before everybody's.
FAILED_PER_CLIENT = RateLimitItemPerHour(10)
FAILED_OVERALL = RateLimitItemPerHour(30)
MAX_CLIENT_CHARS = 64
MAX_TOKEN_CHARS = 128
TIMEOUT_S = 3

Failures = tuple[tuple[RateLimitItem, str], ...]


class Store(Protocol):
    """The part of the Redis client that sessions use."""

    def set(self, name: str, value: bytes, *, ex: int) -> object: ...

    def exists(self, name: str) -> int: ...

    def delete(self, name: str) -> object: ...


class Household:
    def __init__(
        self,
        passphrase_hash: str,
        max_age_s: int,
        store: Store,
        attempts: RedisStorage | MemoryStorage,
    ) -> None:
        self._hash, self.max_age_s, self._store = passphrase_hash, max_age_s, store
        self._limiter = MovingWindowRateLimiter(attempts)

    def _key(self, token: str) -> str:
        return PREFIX + hmac.new(self._hash.encode(), token.encode(), hashlib.sha256).hexdigest()

    def sign_in(self, passphrase: str, client: str) -> str:
        """The token of a new session."""
        client = client[:MAX_CLIENT_CHARS]
        failures = ((FAILED_PER_CLIENT, client), (FAILED_OVERALL, "everyone"))
        try:
            self._check_attempts(client, failures)
            PasswordHasher().verify(self._hash, passphrase)
            token = secrets.token_urlsafe(32)
            self._store.set(self._key(token), b"1", ex=self.max_age_s)
        except VerifyMismatchError:
            self._count_failure(failures)
            raise NotSignedIn("that is not the household passphrase") from None
        except (VerificationError, InvalidHashError) as error:
            LOG.error("the stored passphrase hash is unusable (%s)", type(error).__name__)
            raise Unavailable("sign-in is not set up correctly, set the passphrase again") from None
        except RedisError as error:
            raise _no_redis(error) from error
        return token

    def signed_in(self, token: str) -> bool:
        if not 0 < len(token) <= MAX_TOKEN_CHARS:
            return False
        try:
            return bool(self._store.exists(self._key(token)))
        except RedisError as error:
            raise _no_redis(error) from error

    def sign_out(self, token: str) -> None:
        try:
            self._store.delete(self._key(token))
        except RedisError as error:
            raise _no_redis(error) from error

    def _check_attempts(self, client: str, failures: Failures) -> None:
        for limit, who in failures:
            if not self._limiter.test(limit, "failed-sign-in", who):
                self._refuse(limit, "failed-sign-in", who)
        # Counted before the passphrase is checked: this bounds how many checks one client has running.
        if not self._limiter.hit(PER_MINUTE, "sign-in", client):
            self._refuse(PER_MINUTE, "sign-in", client)

    def _count_failure(self, failures: Failures) -> None:
        try:
            for limit, who in failures:
                self._limiter.hit(limit, "failed-sign-in", who)
        except RedisError as error:
            raise _no_redis(error) from error

    def _refuse(self, limit: RateLimitItem, *key: str) -> NoReturn:
        reset = self._limiter.get_window_stats(limit, *key).reset_time
        raise TooManyAttempts(max(1, math.ceil(reset - time.time())))


def _no_redis(error: RedisError) -> Unavailable:
    LOG.error("sessions cannot be read (%s)", type(error).__name__)
    return Unavailable("sign-in cannot be checked right now, try again")


def household(settings: Settings) -> Household | None:
    """None while no passphrase is set, or when a gate in front signs people in."""
    if settings.gate_secret_file or settings.household_passphrase_argon2 is None:
        return None
    redis = Redis.from_url(
        settings.session_redis_url, socket_timeout=TIMEOUT_S, socket_connect_timeout=TIMEOUT_S
    )
    return Household(
        settings.household_passphrase_argon2.get_secret_value().strip(),
        settings.session_max_age_s,
        redis,
        RedisStorage(settings.session_redis_url, connection_pool=redis.connection_pool),
    )
