#!/usr/bin/env bash
# Turn the web app's sign-in on or off: one passphrase for the household. Only its argon2 hash is kept.
# Usage: scripts/set_passphrase.sh [--off]
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
# shellcheck source=scripts/checks.sh
source "$ROOT/scripts/checks.sh"

die() {
    echo "error: $*" >&2
    exit 1
}

[[ -f $ROOT/.env ]] || die "the web app is not set up: run ./setup-openupscale.sh --web"
secrets=$(secrets_dir)
target=$secrets/household_passphrase_argon2

case ${1:-} in
    --off)
        rm -f -- "$target"
        echo "Sign-in is off. To apply it: docker compose restart api"
        exit 0
        ;;
    "") ;;
    *) die "usage: scripts/set_passphrase.sh [--off]" ;;
esac

IFS= read -rs -p "New household passphrase (at least 10 characters): " first || true
echo
IFS= read -rs -p "Again: " second || true
echo
[[ $first == "$second" ]] || die "the two did not match; nothing was changed"

# On standard input, never as an argument, which other users could read.
hash=$(printf '%s\n' "$first" | docker run --rm -i --network none --read-only --cap-drop ALL \
    openupscale-api:local python -m app.passphrase) || die "nothing was changed"
[[ $hash == \$argon2* ]] || die "the image gave no hash: run ./setup-openupscale.sh --rebuild"

umask 077
mkdir -p "$secrets"
printf '%s\n' "$hash" > "$target.new"
mv -- "$target.new" "$target"
echo "Sign-in is on. To apply it: docker compose restart api"
