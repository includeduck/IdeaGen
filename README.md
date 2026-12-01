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

To be written as services land. Target: a new person starts everything with a short list of commands.

## Local development (so far)

```powershell
copy .env.example .env                      # fill in values; never commit .env
docker compose --profile lite up -d         # Postgres + pgvector only (8 GB machines)
docker compose --profile full up -d         # Postgres + Redis
bash scripts/cluster-up.sh                  # k3d cluster "ideagen" with Calico + namespace idea-validator
```

Cluster details: one server + one agent, Ingress on http://localhost:8081, local registry at `localhost:5050`.
Calico replaces flannel so NetworkPolicy is enforced (checked: a deny-egress policy blocks `curl https://example.com`).
