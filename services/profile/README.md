# M2 Profile, Session and Cache

Owner: Wasay. Postgres for users, profiles, ideas, versions, runs, verdicts, approvals; Redis for
cached verdicts and retrieval (Day 2). Layered: `src/routes` → `src/services` → `src/repositories` → `src/db`.

## Database

Tables (guide §2, Figure 1): `users`, `profiles`, `ideas`, `idea_versions`, `runs`, `verdicts`,
`dimension_scores`, `approvals`, `traces_index`, `conversations`. Enum-like columns are text with
CHECK constraints that mirror `idea_schemas`; `dimension_scores` enforces "cite evidence or abstain"
in the database too.

```powershell
docker compose --profile lite up -d                   # from the repo root
cd services/profile
alembic upgrade head                                  # uses $DATABASE_URL, defaults to the compose DB
alembic revision --autogenerate -m "describe change"  # after editing src/db/models.py
python -m pytest -q                                   # migration + constraint tests (throw-away DB)
```

`tests/test_migrations.py::test_models_match_migrations` fails if a model changes without a migration.
