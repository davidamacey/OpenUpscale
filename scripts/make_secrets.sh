#!/usr/bin/env bash
# Create the web app's secret files, mode 600. A file that exists is kept and no value is printed.
# Usage: scripts/make_secrets.sh [settings file]   (default: .env; setup gives its draft)
#
#   secrets/db_password                    the database password; random, or the one from .env
#   secrets/plex_token                     optional: the token from .env, moved here
#   secrets/household_passphrase_argon2    optional: scripts/set_passphrase.sh makes it
#
# POSTGRES_PASSWORD and PLEX_TOKEN are taken out of the settings file once they are kept here.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
# shellcheck source=scripts/checks.sh
source "$ROOT/scripts/checks.sh"
env_file=${1:-$ROOT/.env}

if [[ $(id -u) -eq 0 ]]; then
    echo "error: run as your own user, not root: the containers read these files as you" >&2
    exit 1
fi

umask 077
secrets=$(secrets_dir "$env_file")
mkdir -p "$secrets"

# keep <file> <value>: through a temporary file, so that a stopped run leaves no empty secret.
keep() {
    printf '%s\n' "$2" > "$secrets/$1.new"
    mv -- "$secrets/$1.new" "$secrets/$1"
}

# old_value <name>: what the settings file still holds, unless Compose would read it differently.
old_value() {
    [[ -f $env_file ]] || return 0
    local value
    value=$(env_value "$1" "$env_file")
    if [[ $value == *[\$\\]* ]]; then
        echo "error: $1 in $env_file has a \$ or a backslash: put it in $secrets yourself and empty the line" >&2
        return 1
    fi
    [[ $value == change-me ]] || printf '%s' "$value"
}

password=$(old_value POSTGRES_PASSWORD)
if [[ ! -s $secrets/db_password ]]; then
    if [[ -n $password ]]; then
        keep db_password "$password"
        echo "moved   the database password to secrets/db_password"
    else
        keep db_password "$(od -An -N32 -tx1 /dev/urandom | tr -d ' \n')"
        echo "created secrets/db_password"
    fi
elif [[ -n $password && $password != "$(< "$secrets/db_password")" ]]; then
    echo "error: POSTGRES_PASSWORD in $env_file is not the one in $secrets/db_password, which is used." \
        "Delete the wrong one." >&2
    exit 1
fi

# A token in the settings file is newer than the one kept: that is how it is changed.
token=$(old_value PLEX_TOKEN)
if [[ -n $token ]]; then
    keep plex_token "$token"
    echo "moved   the Plex token to secrets/plex_token"
fi
chmod 600 "$secrets"/{db_password,plex_token,household_passphrase_argon2} 2> /dev/null || true

[[ ! -f $env_file ]] \
    || sed -i --follow-symlinks -e '/^POSTGRES_PASSWORD=/d' -e 's/^PLEX_TOKEN=.*/PLEX_TOKEN=/' "$env_file"
