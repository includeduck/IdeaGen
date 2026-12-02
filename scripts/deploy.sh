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

# Optional third-party keys from the git-ignored .env (never committed). Only keys that are set
# are copied into app-secrets; an empty value leaves the Secret as it is.
if [ -f .env ]; then
  for key in HOSTED_MODEL_API_KEY GITHUB_TOKEN; do
    val=$(grep -E "^${key}=" .env | head -1 | cut -d= -f2-)
    if [ -n "$val" ]; then
      kubectl -n $NS patch secret app-secrets --type merge \
        -p "{\"stringData\":{\"${key}\":\"${val}\"}}" >/dev/null && echo "synced ${key} into app-secrets"
    fi
  done
fi

# Verdict rules come from config/verdict.yaml (the same file the tests use).
kubectl -n $NS create configmap verdict-config --from-file=verdict.yaml=config/verdict.yaml \
  --dry-run=client -o yaml | kubectl apply -f - >/dev/null

# Decide every image tag up front and apply ONCE, so each Deployment rolls at most once.
# (Applying the base and then `set image` rolled everything twice: :dev first, then the tag,
# and requests in flight during the extra rollout failed.)
#   - image built at $TAG (services/<repo>/Dockerfile exists) -> $TAG
#   - otherwise                                               -> the tag running now
#   - not running yet                                         -> the :dev in the manifests
images_of() { # deployment -> "image image ..." (init containers included)
  kubectl -n $NS get deploy "$1" -o jsonpath='{range .spec.template.spec.initContainers[*]}{.image} {end}{range .spec.template.spec.containers[*]}{.image} {end}' 2>/dev/null
}
declare -A BEFORE=() WANT=()
for d in $(kubectl -n $NS get deploy -o name 2>/dev/null | cut -d/ -f2); do
  BEFORE[$d]=$(images_of "$d")
  for image in ${BEFORE[$d]}; do
    [[ "$image" == "$REG/"* ]] || continue
    repo=${image#"$REG/"}; repo=${repo%%:*}
    WANT[$repo]=${image##*:}
  done
done
if [ -n "$TAG" ]; then
  for df in services/*/Dockerfile; do
    WANT[$(basename "$(dirname "$df")")]=$TAG
  done
fi

overlay=k8s/.deploy            # generated, git-ignored
mkdir -p $overlay
{
  echo "apiVersion: kustomize.config.k8s.io/v1beta1"
  echo "kind: Kustomization"
  echo "resources: [../base]"
  echo "images:"
  for repo in "${!WANT[@]}"; do
    echo "  - { name: $REG/$repo, newTag: \"${WANT[$repo]}\" }"
  done
  # M10 local model: on only when services/modelserver/model.txt names one (see that file).
  if grep -qE '^url=https://' services/modelserver/model.txt; then
    echo "replicas: [{ name: modelserver, count: 1 }]"
    echo "patches:"
    echo "  - target: { kind: ConfigMap, name: app-config }"
    echo "    patch: '[{\"op\": \"add\", \"path\": \"/data/LOCAL_MODEL_URL\", \"value\": \"http://modelserver:8080\"}]'"
  fi
} > $overlay/kustomization.yaml
kubectl apply -k $overlay >/dev/null

# The scorer reads LOCAL_MODEL_URL at start-up: restart it when the setting it runs with differs.
want_local=$(kubectl -n $NS get configmap app-config -o jsonpath='{.data.LOCAL_MODEL_URL}')
running_local=$(kubectl -n $NS exec deploy/scorer -- printenv LOCAL_MODEL_URL 2>/dev/null || true)
if [ "$want_local" != "$running_local" ]; then
  kubectl -n $NS rollout restart deploy/scorer >/dev/null && echo "scorer restarted: LOCAL_MODEL_URL='${want_local}'"
fi

# Record what changed, so scripts/rollback.sh undoes exactly those Deployments.
: > .deployed
for d in "${!BEFORE[@]}"; do
  [ "$(images_of "$d")" != "${BEFORE[$d]}" ] && echo "$d" >> .deployed
done
[ -s .deployed ] && echo "rolled: $(tr '\n' ' ' < .deployed)"

kubectl -n $NS rollout status statefulset/postgres --timeout=180s
for d in $(kubectl -n $NS get deploy -o name | cut -d/ -f2); do
  kubectl -n $NS rollout status "deploy/$d" --timeout=180s
done
kubectl -n $NS get pods
