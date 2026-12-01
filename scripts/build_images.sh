#!/usr/bin/env bash
# Build one image per module that has a Dockerfile, tagged by commit SHA (never only :latest).
set -euo pipefail
cd "$(dirname "$0")/.."
TAG=${1:?usage: build_images.sh <tag>}
REG=${REGISTRY:-localhost:5050}
for df in services/*/Dockerfile; do
  svc=$(basename "$(dirname "$df")")
  echo "== build $svc:$TAG"
  docker build -f "$df" -t "$REG/$svc:$TAG" .
done
