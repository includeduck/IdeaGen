#!/usr/bin/env bash
# Create the local k3d cluster with Calico and the idea-validator namespace. Idempotent.
set -euo pipefail
cd "$(dirname "$0")/.."
CALICO_VERSION=v3.32.4

if ! k3d cluster list ideagen >/dev/null 2>&1; then
  k3d cluster create --config k8s/cluster/k3d.yaml --wait
fi
kubectl config use-context k3d-ideagen >/dev/null

# Calico (k3s needs IP forwarding allowed inside pods)
curl -fsSL "https://raw.githubusercontent.com/projectcalico/calico/${CALICO_VERSION}/manifests/calico.yaml" \
  | sed 's/"type": "calico",/"type": "calico",\n          "container_settings": { "allow_ip_forwarding": true },/' \
  | kubectl apply -f - >/dev/null
kubectl -n kube-system rollout status daemonset/calico-node --timeout=300s
kubectl -n kube-system rollout status deployment/calico-kube-controllers --timeout=300s

kubectl apply -f k8s/namespace.yaml
kubectl get nodes -o wide
