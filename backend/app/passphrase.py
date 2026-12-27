"""Print the argon2 hash of the passphrase on standard input: python -m app.passphrase.

scripts/set_passphrase.sh runs this in the API image and keeps the hash.
"""

from __future__ import annotations

import sys

from argon2 import PasswordHasher

from app.schemas import MAX_PASSPHRASE_CHARS

MIN_CHARS = 10


def main() -> int:
    passphrase = sys.stdin.readline().rstrip("\n")
    if not MIN_CHARS <= len(passphrase) <= MAX_PASSPHRASE_CHARS:
        print(f"use {MIN_CHARS} to {MAX_PASSPHRASE_CHARS} characters", file=sys.stderr)
        return 1
    print(PasswordHasher().hash(passphrase))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
