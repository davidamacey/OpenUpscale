#!/usr/bin/env bash
# Build the api and frontend images, pass each through the Trivy gate and tag them for Docker Hub.
# The worker's images are never published: they hold NVIDIA's libraries (docker-compose.prod.yml).
#
# Usage: scripts/release/build_push.sh [--push] [--version=X.Y.Z]
#   --push            also upload them; needs a commit without changes. Nothing is uploaded unless both pass
#   --version=X.Y.Z   version tag, besides :latest (default: the VERSION file)
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT"

repository=davidamacey
names=(api frontend)
push=0
version="$(< VERSION)"
while (($#)); do
    case $1 in
        --push) push=1 ;;
        --version=*) version=${1#*=} ;;
        *)
            echo "usage: scripts/release/build_push.sh [--push] [--version=X.Y.Z]" >&2
            exit 2
            ;;
    esac
    shift
done
if [[ ! $version =~ ^[0-9]+\.[0-9]+\.[0-9]+(-[0-9A-Za-z.-]+)?$ ]]; then
    echo "error: not a version: $version" >&2
    exit 2
fi
if ((push)); then
    changes=$(git status --porcelain)
    if [[ -n $changes ]]; then
        echo "error: there are changes that are not committed: a published image must match a commit" >&2
        exit 1
    fi
fi

scripts/build_images.sh "${names[@]}"
scripts/scan_images.sh openupscale-api:local openupscale-frontend:local

tags=()
for name in "${names[@]}"; do
    for tag in "$version" latest; do
        docker tag "openupscale-$name:local" "$repository/openupscale-$name:$tag"
        tags+=("$repository/openupscale-$name:$tag")
    done
done
if ((! push)); then
    echo "Built and scanned, not uploaded: ${tags[*]}"
    exit 0
fi
for tag in "${tags[@]}"; do
    docker push "$tag"
done
echo "Uploaded: ${tags[*]}"
