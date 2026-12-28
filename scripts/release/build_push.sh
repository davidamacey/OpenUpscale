#!/usr/bin/env bash
# Build the images for Docker Hub, pass each through the Trivy gate and tag them. The worker must also hold nothing that may
# not be passed on (check_image.py): it is another image than the one built for use on this machine, docs/licences.md.
#
# Usage: scripts/release/build_push.sh [--push] [--version=X.Y.Z]
#   --push            also upload them; needs a commit without changes. Nothing is uploaded unless all pass
#   --version=X.Y.Z   version tag, besides :latest (default: the VERSION file)
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT"

repository=davidamacey
# The name on Docker Hub, and the image here.
declare -A images=(
    [api]=openupscale-api:local
    [frontend]=openupscale-frontend:local
    [worker]=openupscale-public-worker:local
)
names=(api frontend worker)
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

scripts/build_images.sh api frontend public-worker
scripts/release/check_image.py "${images[worker]}"
scripts/scan_images.sh "${images[@]}"

tags=()
for name in "${names[@]}"; do
    for tag in "$version" latest; do
        docker tag "${images[$name]}" "$repository/openupscale-$name:$tag"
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
