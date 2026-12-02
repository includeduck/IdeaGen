# 0001: k3d with Calico, deployed by Jenkins with automatic rollback (M14)

**Status:** Accepted (1 Dec 2026, revised 2 Dec) · **Owner:** Muhammad Wasay Tariq

**Context.** The brief needs every module on Kubernetes, a NetworkPolicy that is actually
enforced (only M5 may reach the internet), and a delivery pipeline with a green and a failing run
plus a rollback. Everything runs on one laptop, alongside Docker builds and an 8 GB teammate's
machine for UI work.

**Options.**
1. minikube or Docker Desktop's Kubernetes: one node, and the default CNI ignores NetworkPolicy.
2. kind with Calico: works, but no built-in Ingress or local registry wiring.
3. **k3d (k3s in Docker) with flannel replaced by Calico**, its Traefik Ingress and a k3d registry.
4. A cloud cluster: costs money and needs credentials we would have to share.

**Decision.** Option 3. Calico gives real NetworkPolicy enforcement, k3d gives a two-node cluster
in under a minute, and a local registry (`localhost:5050` from the host, `ideagen-registry:5050`
in the cluster). Jenkins runs in Docker next to it, polls `main`, and runs build, push, deploy and
smoke test. Images are tagged by commit SHA, never only `latest`. If the smoke test fails after
deploy, `scripts/rollback.sh` runs `kubectl rollout undo` on exactly the Deployments that changed
(`.deployed`).

**Evidence.**
- NetworkPolicy test: 7 of 7 checks pass (`docs/evidence/day6/networkpolicy-test.txt`).
- Jenkins build 13 (the PR #30 merge) failed its smoke test, because a real Validate run outlasted
  the 90 s wait, and rolled all 13 changed Deployments back automatically. Build 14 (PR #31) passed
  with a 600 s wait (`docs/evidence/day6/jenkins-build-13.txt`, `jenkins-build-14.txt`).
- A gateway rollout and `rollout undo` under live traffic: 348 of 348 requests returned 200
  (`docs/evidence/day6/rollout-rollback.txt`). Deployments use `maxUnavailable: 0`,
  `maxSurge: 1`, readiness probes and a 5 s `preStop`, after an early deploy dropped requests in
  flight (PR #27).

**Cost.** Calico adds about a minute to cluster creation and needs IP forwarding allowed in pods
(patched in `scripts/cluster-up.sh`). The full stack uses about 1.1 GB at rest, and cold image builds
take about 40 minutes (Jenkins timeout 60 min). Deploying every image on every merge is slower
than building only changed modules, but every Deployment then runs the same commit.

**AI use.** Scripts and manifests were drafted with Claude Code. The cluster choice, the rollback
design and every number above were run and checked on our machine.
