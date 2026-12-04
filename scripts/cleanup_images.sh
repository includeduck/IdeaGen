#!/usr/bin/env bash
# Keep Docker's disk from growing with every deploy. Every build makes a full set of images tagged
# by commit SHA; without this, old sets pile up on the host, on both k3d nodes and in the build
# cache (Docker's disk file reached 43 GB in 2 days).
#
#   scripts/cleanup_images.sh             run it (Jenkins: after a successful deploy)
#   DRY_RUN=1 scripts/cleanup_images.sh   only print what it would remove
#   KEEP_TAGS=3                           how many recent commit tags to keep on the host
#
# Never removed: tags the cluster runs now, the last KEEP_TAGS commit tags of main, `dev`, and
# anything in the local registry (rollback pulls the previous tag from there). Errors never fail
# the caller: this is housekeeping.
set -uo pipefail
cd "$(dirname "$0")/.."
NS=idea-validator
REG=${REGISTRY:-localhost:5050}
KEEP_TAGS=${KEEP_TAGS:-3}
DRY=${DRY_RUN:-0}
run() { if [ "$DRY" = 1 ]; then echo "  would run: $*"; else "$@"; fi; }

# 1. which tags to keep
in_use=$(kubectl -n $NS get deploy,statefulset,cronjob -o jsonpath='{range .items[*]}{range .spec.template.spec.containers[*]}{.image}{"\n"}{end}{range .spec.template.spec.initContainers[*]}{.image}{"\n"}{end}{range .spec.jobTemplate.spec.template.spec.containers[*]}{.image}{"\n"}{end}{range .spec.jobTemplate.spec.template.spec.initContainers[*]}{.image}{"\n"}{end}{end}' 2>/dev/null \
  | sed -n 's/.*:\([^:/]*\)$/\1/p' | sort -u)
recent=$(git rev-list --max-count=200 HEAD 2>/dev/null | cut -c1-7)
present=$(docker images --format '{{.Repository}}:{{.Tag}}' | grep "^$REG/" | sed 's/.*://' | sort -u)
keep_commits=$(for c in $recent; do grep -qx "$c" <<<"$present" && echo "$c"; done | head -n "$KEEP_TAGS")
keep=$(printf '%s\n' dev $in_use $keep_commits | sort -u | tr '\n' ' ')
echo "keeping tags: $keep"

# 2. old tags on the host
before=$(docker system df --format '{{.Type}} {{.Size}}' 2>/dev/null | tr '\n' ';')
mapfile -t old < <(docker images --format '{{.Repository}}:{{.Tag}}' | grep "^$REG/" \
  | while read -r ref; do grep -qw -- "${ref##*:}" <<<"$keep" || echo "$ref"; done)
echo "host: ${#old[@]} old image tags"
if [ ${#old[@]} -gt 0 ]; then run docker rmi "${old[@]}" >/dev/null 2>&1; fi
run docker image prune -f >/dev/null

# 3. images on the k3d nodes that no running pod uses (rollback re-pulls from the registry)
for node in $(docker ps --format '{{.Names}}' | grep -E '^k3d-ideagen-(server|agent)-[0-9]+$'); do
  echo "node $node: pruning unused images"
  run docker exec "$node" crictl rmi --prune >/dev/null 2>&1
done

# 4. build cache not used for 3 days
run docker builder prune -f --filter until=72h >/dev/null

echo "before: $before"
echo "after:  $(docker system df --format '{{.Type}} {{.Size}}' 2>/dev/null | tr '\n' ';')"
exit 0
