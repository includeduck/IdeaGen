#!/usr/bin/env bash
# Nightly evaluation gate (M13): runs the eval Job (services/eval) against the deployed system
# and fails when retrieval regresses, a recorded decision no longer replays identically, or the
# verdict disagrees with the human labels too often. The report is kept by M13 (/dashboard).
#   scripts/check_eval.sh [tag]      tag of the eval image (default: $TAG, then the git HEAD)
set -euo pipefail
cd "$(dirname "$0")/.."
NS=idea-validator
TAG=${1:-${TAG:-$(git rev-parse --short=7 HEAD)}}
kubectl -n $NS delete job eval --ignore-not-found --wait=true
sed "s/EVAL_TAG/$TAG/" k8s/eval-job.yaml | kubectl -n $NS apply -f -
# wait for either outcome; `kubectl wait` alone would sit out the full timeout on a failure
for _ in $(seq 1 300); do
  done_=$(kubectl -n $NS get job eval -o jsonpath='{.status.succeeded}')
  failed=$(kubectl -n $NS get job eval -o jsonpath='{.status.failed}')
  [ -n "$done_$failed" ] && break
  sleep 5
done
kubectl -n $NS logs job/eval || true
[ "${done_:-0}" = "1" ] || { echo "evaluation FAILED"; exit 1; }
echo "evaluation passed"
