#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
TAG=${1:?usage: push_images.sh <tag>}
REG=${REGISTRY:-localhost:5050}
for df in services/*/Dockerfile; do
  svc=$(basename "$(dirname "$df")")
  docker push -q "$REG/$svc:$TAG"
done
