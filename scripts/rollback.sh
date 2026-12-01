#!/usr/bin/env bash
# Undo the last rollout of every deployment the failed deploy changed (guide 8.2).
set -uo pipefail
cd "$(dirname "$0")/.."
NS=idea-validator
[ -f .deployed ] || { echo "nothing to roll back"; exit 0; }
while read -r d; do
  echo "rollback $d"
  kubectl -n $NS rollout undo "deploy/$d"
done < .deployed
for d in $(cat .deployed); do kubectl -n $NS rollout status "deploy/$d" --timeout=180s; done
