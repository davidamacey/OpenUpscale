#!/usr/bin/env bash
# Download the weights in models/manifest.tsv into the model store and verify their checksums.
# Usage: scripts/fetch_models.sh [group or name ...]   (default: core; also: photo, photo-trial, grading, grading-faces)
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
# shellcheck source=scripts/env_file.sh
source "$ROOT/scripts/env_file.sh"
store=$model_store
manifest=${MODEL_MANIFEST:-$ROOT/models/manifest.tsv}
wanted=" ${*:-core} "

# A server that stops sending ends the try; curl --retry then goes on from there.
stall=(--connect-timeout 20 --speed-limit 1000 --speed-time "${OPENUPSCALE_STALL_SECONDS:-60}")

matches() { echo "$1  $2" | sha256sum --check --status; } # <checksum> <file>

command -v curl > /dev/null || { echo "error: curl is not installed" >&2 && exit 1; }
mkdir -p "$store"
failed=0
while IFS=$'\t' read -r name group file sum url _; do
    [[ $name != \#* && ($wanted == *" $group "* || $wanted == *" $name "*) ]] || continue
    if [[ -f $store/$file ]] && matches "$sum" "$store/$file"; then
        echo "ok   $name"
        continue
    fi
    # A file gets its name only after its checksum was right: the app takes a file that is there as installed.
    part=$store/$file.part
    if [[ ! -f $part ]] || ! matches "$sum" "$part"; then
        echo "downloading $name"
        code=0
        curl -fSL --retry 3 "${stall[@]}" --continue-at - -o "$part" "$url" || code=$?
        if ((code)); then
            # 22: the server refused, as it does when a damaged part is already as long as the file.
            ((code != 22)) || rm -f -- "$part"
            echo "FAIL $name: the download did not finish, run this again to go on with it" >&2
            failed=1
            continue
        fi
    fi
    if matches "$sum" "$part"; then
        mv -- "$part" "$store/$file"
        echo "ok   $name"
    else
        rm -f -- "$part"
        echo "FAIL $name: checksum does not match, the download was deleted; run this again" >&2
        [[ ! -f $store/$file ]] || echo "     $store/$file is damaged too: delete it if this fails again" >&2
        failed=1
    fi
done < "$manifest"
exit "$failed"
