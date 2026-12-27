#!/usr/bin/env bash
# Fail on HIGH and CRITICAL vulnerabilities in the web app's images (allowlists in scripts/release/).
# One of ours that was not built from the files here is refused: a scan of it says nothing about them.
# Usage: scripts/scan_images.sh [image ...]   (default: the three built images, PostgreSQL and Redis)
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
# shellcheck source=scripts/images.sh
source "$ROOT/scripts/images.sh"

# Other projects may scan on this machine too: an in-memory scan cache does not wait for their lock.
export TRIVY_CACHE_BACKEND="${TRIVY_CACHE_BACKEND:-memory}"
# The worker image is many gigabytes of CUDA and PyTorch: Trivy's own 5 minutes are not enough.
export TRIVY_TIMEOUT="${TRIVY_TIMEOUT:-45m}"

images=("$@")
if ((${#images[@]} == 0)); then
    mapfile -t images < <(sed -n 's/^ *image: //p' docker-compose.yml | sort -u)
fi

status=0
for image in "${images[@]}"; do
    echo "== $image"
    # An image that is not ours has a list of its own, so that it excuses nothing in the others.
    name=${image%%[:@]*}
    if [[ $name == openupscale-* && $(inputs_label "$image") != "$(expected_label "${name#openupscale-}")" ]]; then
        echo "refused: $image was not built from the files here. Run scripts/build_images.sh" >&2
        status=1
        continue
    fi
    allowlist=scripts/release/trivy-allowlist-${name##*/}.txt
    [[ -f $allowlist ]] || allowlist=scripts/release/trivy-allowlist.txt
    scripts/release/trivy_gate.sh --allowlist "$allowlist" image "$image" || status=1
done
exit "$status"
