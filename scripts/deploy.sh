#!/usr/bin/env bash
# Deploy IdeaGen to the current kube context (k3d-ideagen locally, Jenkins in CI).
#   scripts/deploy.sh            apply manifests (images stay as they are, :dev on first apply)
#   scripts/deploy.sh <tag>      apply manifests, then roll every container whose image was built
#                                at <tag> (services/<image>/Dockerfile exists) to :<tag>
# Deployments that changed are written to .deployed so scripts/rollback.sh can undo them.
set -euo pipefail
cd "$(dirname "$0")/.."
NS=idea-validator
REG=${REGISTRY_IN_CLUSTER:-ideagen-registry:5050}
TAG=${1:-}

kubectl apply -f k8s/namespace.yaml >/dev/null

# Secrets: generated once, stored only in the cluster, never in git.
if ! kubectl -n $NS get secret app-secrets >/dev/null 2>&1; then
  pg=$(head -c 24 /dev/urandom | base64 | tr -dc 'A-Za-z0-9' | head -c 24)
  jwt=$(head -c 48 /dev/urandom | base64 | tr -dc 'A-Za-z0-9' | head -c 48)
  kubectl -n $NS create secret generic app-secrets \
    --from-literal=POSTGRES_PASSWORD="$pg" \
    --from-literal=JWT_SECRET="$jwt" \
    --from-literal=DATABASE_URL="postgresql+psycopg://ideagen:${pg}@postgres:5432/ideagen" >/dev/null
  echo "created app-secrets"
fi

# Verdict rules come from config/verdict.yaml (the same file the tests use).
kubectl -n $NS create configmap verdict-config --from-file=verdict.yaml=config/verdict.yaml \
  --dry-run=client -o yaml | kubectl apply -f - >/dev/null

# Keep images already rolled out: apply would otherwise reset them to the :dev in the manifests.
declare -A CURRENT=()
for d in $(kubectl -n $NS get deploy -o name 2>/dev/null | cut -d/ -f2); do
  CURRENT[$d]=$(kubectl -n $NS get deploy "$d" -o jsonpath='{range .spec.template.spec.initContainers[*]}{.name}={.image} {end}{range .spec.template.spec.containers[*]}{.name}={.image} {end}')
done

kubectl apply -k k8s/base >/dev/null
for d in "${!CURRENT[@]}"; do
  [ -n "${CURRENT[$d]// /}" ] && kubectl -n $NS set image "deploy/$d" ${CURRENT[$d]} >/dev/null
done

: > .deployed
if [ -n "$TAG" ]; then
  for d in $(kubectl -n $NS get deploy -o name | cut -d/ -f2); do
    pairs=$(kubectl -n $NS get deploy "$d" -o jsonpath='{range .spec.template.spec.initContainers[*]}{.name}={.image} {end}{range .spec.template.spec.containers[*]}{.name}={.image} {end}')
    updates=()
    for p in $pairs; do
      name=${p%%=*}; image=${p#*=}; repo=${image##*/}; repo=${repo%%:*}
      if [ -f "services/$repo/Dockerfile" ] && [[ "$image" == "$REG/"* ]]; then
        updates+=("$name=$REG/$repo:$TAG")
      fi
    done
    if [ ${#updates[@]} -gt 0 ]; then
      kubectl -n $NS set image "deploy/$d" "${updates[@]}" >/dev/null
      echo "$d" >> .deployed
    fi
  done
fi

kubectl -n $NS rollout status statefulset/postgres --timeout=180s
for d in $(kubectl -n $NS get deploy -o name | cut -d/ -f2); do
  kubectl -n $NS rollout status "deploy/$d" --timeout=180s
done
kubectl -n $NS get pods
