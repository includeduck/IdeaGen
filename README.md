# IdeaGen: Idea Generator with Go / No-Go

CS4032 Software Construction and Development, semester project.

An interactive multi-agent system that helps a student pick a project: it collects startup ideas from public sources, maps niches and trends, proposes ideas that fit the student's profile (**Discover**), and returns an evidence-backed **GO / PIVOT / NO-GO / INSUFFICIENT EVIDENCE** verdict for any idea (**Validate**). Built with RAG, a fine-tuned scoring model, AgenticOps, GitHub Actions, Jenkins, Docker and Kubernetes.

## Team

| Member | Roll no. |
|---|---|
| Muhammad Wasay Tariq | 24I-3071 |
| Rayyan Hasan | 24I-3000 |

## Documents

- [Project description](Project.pdf)
- [Setup and reference guide](Project_Guide.pdf)
- [Implementation plan and work split](docs/IMPLEMENTATION_PLAN.md)
- [AI-usage log](docs/ai-usage-log.md)

## Running the system

Needs Docker Desktop, `k3d` and `kubectl`. From the repo root, in Git Bash:

```bash
bash scripts/cluster-up.sh                         # k3d cluster + Calico + namespace (once)
bash scripts/build_images.sh dev && bash scripts/push_images.sh dev
bash scripts/deploy.sh                             # secrets (generated in-cluster), config, all modules
python scripts/smoke_test.py                       # register -> profile -> validate -> verdict
```

The API is at http://localhost:8081/api (e.g. `GET /api/health`). Modules that are not built yet run
the shared `stub` image (probes only, 501 elsewhere) so the full topology exists from Day 2.

**Delivery (Jenkins):** `bash scripts/jenkins-up.sh` starts Jenkins on http://localhost:8090 (user `admin`,
password in the git-ignored `jenkins/.env`). The `ideagen` job polls `main` every 2 minutes and runs the
[`Jenkinsfile`](Jenkinsfile): build and tag every image by commit SHA → push → deploy → smoke test, plus
the nightly evaluation. A failure after deploy runs `scripts/rollback.sh` (`kubectl rollout undo`).

**Day 2 limits:** the four scorers are placeholders (`stub@v0`, one placeholder evidence id) until
M6/M9/M10 land; the live event stream reports run status, not individual agent steps yet; rate limits
are per gateway replica (in memory).

## Local development

```powershell
copy .env.example .env                      # fill in values; never commit .env
docker compose --profile lite up -d         # Postgres + pgvector only (8 GB machines)
docker compose --profile full up -d         # Postgres + Redis
bash scripts/cluster-up.sh                  # k3d cluster "ideagen" with Calico + namespace idea-validator
```

Cluster details: one server + one agent, Ingress on http://localhost:8081, local registry at `localhost:5050`.
Calico replaces flannel so NetworkPolicy is enforced (checked: a deny-egress policy blocks `curl https://example.com`).
