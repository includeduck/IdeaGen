# IdeaGen: Idea Generator with Go / No-Go

CS4032 Software Construction and Development, semester project.

An interactive multi-agent system that helps a student pick a project. It collects startup ideas from
public sources, maps niches and trends, proposes ideas that fit the student's profile (**Discover**),
and returns an evidence-backed **GO / PIVOT / NO-GO / INSUFFICIENT EVIDENCE** verdict for any idea
(**Validate**). Built with RAG, a scoring model, AgenticOps, GitHub Actions, Jenkins, Docker and
Kubernetes.

## Team

| Member | Roll no. |
|---|---|
| Muhammad Wasay Tariq | 24I-3071 |
| Rayyan Hasan | 24I-3000 |

## Documents

- [Project description](Project.pdf) and [setup and reference guide](Project_Guide.pdf)
- [Implementation plan and work split](docs/IMPLEMENTATION_PLAN.md)
- [Evaluation and verdict tuning](docs/evaluation.md)
- [Design decision records](docs/decisions/) and [AI-usage log](docs/ai-usage-log.md)
- [Evidence](docs/evidence/): NetworkPolicy test, resource measurements, Jenkins runs, rollout and rollback, traces

## Start the system

Needs Docker Desktop, `k3d`, `kubectl` and Python 3.12. At rest the pods use about 1.1 GB of
memory (`kubectl top`); image builds need more. Run the commands
from the repo root in **Git Bash**. About 30 minutes the first time, mostly image builds.

```bash
cp .env.example .env                 # optional: put an OpenRouter key in HOSTED_MODEL_API_KEY
bash scripts/cluster-up.sh           # k3d cluster "ideagen" + Calico + namespace idea-validator
bash scripts/build_images.sh dev && bash scripts/push_images.sh dev
bash scripts/deploy.sh dev           # generated secrets (+ the key from .env), config, every module
```

Load the knowledge base from the committed snapshot (1,858 cards; about 5 minutes):

```bash
export MSYS_NO_PATHCONV=1            # Git Bash on Windows: keep /tmp as a pod path
KB=$(kubectl -n idea-validator get pod -l app=kb -o jsonpath='{.items[0].metadata.name}')
kubectl -n idea-validator cp data/snapshot/cards.jsonl.gz $KB:/tmp/cards.jsonl.gz -c kb
kubectl -n idea-validator exec $KB -c kb -- python -m src.ingest /tmp/cards.jsonl.gz
```

Check it end to end. This registers a user, saves a profile, validates an idea and waits for the
verdict (a few minutes, because model calls are paced for the free tier):

```bash
python scripts/smoke_test.py
```

- Web interface: http://localhost:8081/
- API: http://localhost:8081/api (for example `GET /api/health`)

**Without a model key** the system still runs: every model call fails over and the scorers abstain,
so verdicts come back as INSUFFICIENT EVIDENCE. Only the `tools` pod (M5) holds the key and is the
only pod allowed to reach the internet.

## Delivery and operations

- **Jenkins:** `bash scripts/jenkins-up.sh` starts Jenkins on http://localhost:8090 (user `admin`,
  password in the git-ignored `jenkins/.env`). The `ideagen` job polls `main` every 2 minutes and runs
  the [`Jenkinsfile`](Jenkinsfile): build and tag every image by commit SHA, push, deploy, smoke
  test. A failure after deploy runs `scripts/rollback.sh` (`kubectl rollout undo`). Nightly it also
  runs the evaluation.
- **Evaluation:** `bash scripts/check_eval.sh` runs the evaluation Job (retrieval, verdict vs human
  labels, replay, drift). See [docs/evaluation.md](docs/evaluation.md).
- **Dashboard:** `kubectl -n idea-validator port-forward svc/agentops 8099:8000`, then
  http://localhost:8099/dashboard (latest evaluation, history, recent runs; metrics at `/metrics`).
- **Replay a run** from its trace, with no model calls:
  `kubectl -n idea-validator exec deploy/agentops -- python -m src.replay <run_id>`
- **NetworkPolicy test:** `bash scripts/networkpolicy_test.sh`
- **Disk housekeeping:** after each successful build Jenkins runs `scripts/cleanup_images.sh`
  (old image tags, unused node images, build cache older than 3 days). Run it by hand any time;
  `DRY_RUN=1` only prints what it would remove.
- **Fresh data:** `kubectl -n idea-validator create job --from=cronjob/collect collect-now` (scouts
  through M5, then ingestion; also runs nightly)

## Tests

Each service's code is a package named `src`, so run each suite from its own directory:

```bash
python -m pip install -e "schemas[dev]"
cd services/gateway && python -m pip install -r requirements-dev.txt && python -m pytest tests
```

Database tests create and drop their own randomly named database. They need Postgres
(`docker compose --profile lite up -d`) and skip without it. CI sets `TEST_DATABASE_REQUIRED=1` so
they fail instead. GitHub Actions ([`pr-checks.yml`](.github/workflows/pr-checks.yml)) runs lint,
types, contracts, every service's tests and the UI checks on each pull request.

## Local development without Kubernetes

```powershell
copy .env.example .env                      # fill in values; never commit .env
docker compose --profile lite up -d         # Postgres + pgvector only (8 GB machines)
docker compose --profile full up -d         # Postgres + Redis
```

Cluster details: one server and one agent, Ingress on http://localhost:8081, local registry at
`localhost:5050` (pulled in the cluster as `ideagen-registry:5050`). Calico replaces flannel so
NetworkPolicy is enforced.
