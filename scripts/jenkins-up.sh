#!/usr/bin/env bash
# Start local Jenkins wired to the k3d cluster and the host Docker daemon.
set -euo pipefail
cd "$(dirname "$0")/../jenkins"
if [ ! -f .env ]; then
  pw=$(head -c 24 /dev/urandom | base64 | tr -dc 'A-Za-z0-9' | head -c 20)
  # JENKINS_BRANCH: the branch the pipeline job builds (main; set another to test a branch).
  printf 'JENKINS_ADMIN_PASSWORD=%s\nJENKINS_BRANCH=main\n' "$pw" > .env
  echo "created jenkins/.env (admin password; git-ignored)"
fi
# Cluster credentials for Jenkins: k3d kubeconfig pointed at the in-network API address.
k3d kubeconfig get ideagen | sed -E 's#server: https://[^ ]+#server: https://k3d-ideagen-serverlb:6443#' > kubeconfig
docker compose up -d --build
echo "Jenkins: http://localhost:8090 (user admin, password in jenkins/.env)"
