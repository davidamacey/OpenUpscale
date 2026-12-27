#!/usr/bin/env bash
# Download the weights in models/manifest.tsv into the model store and verify their checksums.
# Usage: scripts/fetch_models.sh [group ...]   (default: core; also: grading, grading-faces, seedvr2)
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
# shellcheck source=/dev/null
[[ -f $root/config.local ]] && source "$root/config.local"
store=${MODEL_STORE_DIR:-$root/weights}
manifest=${MODEL_MANIFEST:-$root/models/manifest.tsv}
groups=("${@:-core}")

command -v curl > /dev/null || { echo "error: curl is not installed" >&2 && exit 1; }
mkdir -p "$store"
failed=0
while IFS=$'\t' read -r name group file sum url _; do
    [[ $name == \#* || " ${groups[*]} " != *" $group "* ]] && continue
    if [[ ! -f $store/$file ]]; then
        echo "downloading $name"
        curl -fSL --retry 3 --continue-at - -o "$store/$file.part" "$url"
        mv -- "$store/$file.part" "$store/$file"
    fi
    if echo "$sum  $store/$file" | sha256sum --check --status; then
        echo "ok   $name"
    else
        echo "FAIL $name: checksum does not match, delete $store/$file and fetch again" >&2
        failed=1
    fi
done < "$manifest"
exit "$failed"
