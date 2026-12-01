#!/usr/bin/env bash
# Nightly evaluation gate. The M13 harness (Kubernetes Job) lands on Day 5; until then this
# says so explicitly instead of pretending to pass.
set -euo pipefail
cd "$(dirname "$0")/.."
if [ ! -f k8s/eval-job.yaml ]; then
  echo "evaluation harness not deployed yet (M13, Day 5): skipping"
  exit 0
fi
kubectl -n idea-validator delete job eval --ignore-not-found
kubectl -n idea-validator apply -f k8s/eval-job.yaml
kubectl -n idea-validator wait --for=condition=complete job/eval --timeout=1800s
