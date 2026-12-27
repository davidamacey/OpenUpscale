#!/usr/bin/env bash
# Save the web app's database (scores, chosen models, presets, queue) to results/backups/, or put a saved one back.
# Usage: scripts/backup.sh                   (the web app keeps running)
#        scripts/backup.sh --restore FILE    (stops it; saves what is there first)
# Not in it: videos, model weights, .env and secrets/. https://www.postgresql.org/docs/18/backup-dump.html
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
# shellcheck source=scripts/checks.sh
source "$ROOT/scripts/checks.sh"
backups=$ROOT/results/backups

die() {
    echo "error: $*" >&2
    exit 1
}

file=""
if (($#)); then
    [[ $1 == --restore && $# == 2 ]] || die "usage: scripts/backup.sh [--restore FILE]"
    [[ -s $2 ]] || die "not a backup: $2"
    file=$(realpath -- "$2")
fi
[[ -f $ROOT/.env ]] || die "the web app is not set up here"
cd "$ROOT"
user=$(env_value POSTGRES_USER) && user=${user:-openupscale}
db=$(env_value POSTGRES_DB) && db=${db:-openupscale}

server() { docker compose exec -T postgres "$@"; }

save() {
    local dump number=1 name
    umask 077
    mkdir -p "$backups"
    name=$backups/openupscale-$(date +%Y%m%d-%H%M%S)
    dump=$name.dump
    # Two in one second: the first may be the one that is being put back.
    while [[ -e $dump ]]; do dump=$name-$((++number)).dump; done
    # Under another name until it is whole.
    server pg_dump -U "$user" -d "$db" --format=custom > "$dump.part" \
        || { rm -f -- "$dump.part" && die "the database could not be read: ./openupscale.sh status"; }
    mv -- "$dump.part" "$dump"
    echo "Saved $dump"
}

if [[ -z $file ]]; then
    save
    exit 0
fi

server pg_restore --list < "$file" > /dev/null || die "not a backup, or the database is not running: $file"
save
echo "Stopping the web app"
docker compose stop
docker compose up -d --wait postgres
# Into a database beside it, which takes its place only when it is whole.
server dropdb -U "$user" --if-exists --maintenance-db=postgres "${db}_restored"
server createdb -U "$user" --maintenance-db=postgres "${db}_restored"
server pg_restore -U "$user" -d "${db}_restored" --single-transaction --exit-on-error --no-owner --no-acl < "$file" \
    || die "the backup could not be read, and nothing was changed: ./openupscale.sh start"
server vacuumdb -U "$user" -d "${db}_restored" --analyze-only --quiet
server psql -X -q -v ON_ERROR_STOP=1 --single-transaction -U "$user" -d postgres \
    -c "ALTER DATABASE \"$db\" RENAME TO \"${db}_replaced\"" -c "ALTER DATABASE \"${db}_restored\" RENAME TO \"$db\""
server dropdb -U "$user" --maintenance-db=postgres "${db}_replaced"
echo "Put back $file. Next: ./openupscale.sh start"
