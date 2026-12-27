#!/usr/bin/env bash
# Fail on HIGH and CRITICAL vulnerabilities in the web app's images (allowlist in scripts/release/).
# Usage: scripts/scan_images.sh [image ...]   (default: the three built images, PostgreSQL and Redis)
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$root"

# Other projects may scan on this machine too: an in-memory scan cache does not wait for their lock.
export TRIVY_CACHE_BACKEND="${TRIVY_CACHE_BACKEND:-memory}"

images=("$@")
if ((${#images[@]} == 0)); then
    mapfile -t images < <(sed -n 's/^ *image: //p' docker-compose.yml | sort -u)
fi

status=0
for image in "${images[@]}"; do
    echo "== $image"
    scripts/release/trivy_gate.sh image "$image" || status=1
done
exit "$status"
