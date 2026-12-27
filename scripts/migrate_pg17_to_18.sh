#!/usr/bin/env bash
# Copy the web app's database from PostgreSQL 17 to 18: dump, restore into a new volume, compare the
# number of rows of every table. The old volume is only read and never deleted.
# Usage: scripts/migrate_pg17_to_18.sh   (stops the web app; work that was running starts again later)
# https://www.postgresql.org/docs/18/upgrading.html#UPGRADING-VIA-PGDUMPALL
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
# shellcheck source=scripts/checks.sh
source "$ROOT/scripts/checks.sh"
OLD_IMAGE="postgres:17.12-alpine@sha256:84962f84a57fd2e6333de040999ad81cb6497e10bbf428579955fec06c5db325"
old_server=openupscale-pg17-dump
backups=$ROOT/results/backups

die() {
    echo "error: $*" >&2
    exit 1
}

[[ -f $ROOT/.env ]] || die "the web app is not set up here"
cd "$ROOT"
has_volume "$OLD_VOLUME" || die "there is no volume $OLD_VOLUME: nothing to copy"
! has_volume "$NEW_VOLUME" || die "$NEW_VOLUME exists already. If nothing in it matters:
  docker compose down && docker volume rm $NEW_VOLUME, then run this again"
user=$(env_value POSTGRES_USER) && user=${user:-openupscale}
db=$(env_value POSTGRES_DB) && db=${db:-openupscale}

created=0 finished=0
clean_up() {
    docker stop "$old_server" > /dev/null 2>&1 || true
    docker rm "$old_server" > /dev/null 2>&1 || true
    if ((created && ! finished)); then
        # Only what this run made: otherwise the app would start on half a database.
        docker compose rm -sf postgres > /dev/null 2>&1 || true
        docker volume rm "$NEW_VOLUME" > /dev/null 2>&1 || true
        echo "Stopped. $OLD_VOLUME is as it was; the app is not running. Fix the cause and run this again." >&2
    fi
}
trap clean_up EXIT

old() { docker exec -i "$old_server" "$@"; }
new() { docker compose exec -T postgres "$@"; }

# count_rows <old|new>: every table with its number of rows.
count_rows() {
    "$1" psql -X -At -v ON_ERROR_STOP=1 -U "$user" -d "$db" << 'SQL'
SELECT format('SELECT %L, count(*) FROM %I.%I', tablename, schemaname, tablename)
FROM pg_tables WHERE schemaname = 'public' ORDER BY tablename \gexec
SQL
}

"$ROOT/scripts/make_secrets.sh"
echo "Stopping the web app"
docker compose stop

echo "Reading $OLD_VOLUME"
docker run -d --name "$old_server" --network none -v "$OLD_VOLUME:/var/lib/postgresql/data" \
    "$OLD_IMAGE" > /dev/null
for ((i = 0; i < 60; i++)); do
    old pg_isready -q -U "$user" -d "$db" && break
    sleep 1
done
((i < 60)) || die "the old database does not answer: docker logs $old_server"

umask 077
mkdir -p "$backups"
dump="$backups/pg17-$(date +%Y%m%d-%H%M%S).dump"
old pg_dump -U "$user" -d "$db" --format=custom > "$dump"
before=$(count_rows old)
[[ -n $before ]] || die "the old database has no tables"
echo "Saved $dump"

echo "Starting PostgreSQL 18 on $NEW_VOLUME"
created=1
docker compose up -d --wait postgres
new pg_restore -U "$user" -d "$db" --single-transaction --exit-on-error --no-owner --no-acl < "$dump"
new vacuumdb -U "$user" -d "$db" --analyze-only --quiet
after=$(count_rows new)
[[ $before == "$after" ]] || die "the copy has other row counts:
$(diff <(echo "$before") <(echo "$after"))"
finished=1

echo "Copied, with the same number of rows in every table:"
printf '  %s\n' "${after//$'\n'/$'\n  '}"
echo "Next: ./openupscale.sh start. Keep $OLD_VOLUME and the dump until you are satisfied."
