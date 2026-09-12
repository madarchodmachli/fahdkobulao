# Roman Urdu Studio

A private, single-owner website for adapting the supplied Talking to Men corpus into Roman Urdu, with source references, validation, saved runs, and workflow API exports.

## Status

Implemented and pushed to the private GitHub repository. GitHub Actions verifies the application against an ephemeral PostgreSQL/pgvector database. **The production Supabase schema and Vercel website are not deployed yet.** Read [deployment instructions](docs/cloud-deployment.md) and [verification status](docs/verification-status.md).

## Architecture

- FastAPI serves a responsive HTML/CSS/JavaScript website at `/` and the protected API.
- PostgreSQL/pgvector stores the immutable 108 chunks, 31 sections, 27 chapters, profiles, glossary edits, runs, provenance, and usage.
- LiteLLM provides bounded generation and comparison. Provider keys remain server-side.
- One owner password and signed HttpOnly session protect the website; a separate workflow token is read-only by default.
- Vercel configuration excludes raw source, local secrets, and the legacy Streamlit UI. Cloud cold starts do not migrate or ingest data.

## Local setup

Use Python 3.12 and a running PostgreSQL/pgvector database. The canonical source is already in `data/source/talking_to_men_rag/rag/chunks.jsonl`; do not re-extract or re-chunk it.

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install -e '.[migrate,server,test]'
cp .env.example .env
.venv/bin/python -m scripts.create_owner_credentials
```

Edit the ignored `.env`: set actual database URLs and the three generated owner-access values. Keep secrets private. For localhost use `CLOUD_MODE=false`, `DB_SSL=false`, and `AUTH_ENABLED=true`. For Supabase use the deployment guide.

```bash
.venv/bin/alembic upgrade head
.venv/bin/python -m scripts.seed
.venv/bin/python -m scripts.ingest
.venv/bin/python -m scripts.ingest
.venv/bin/uvicorn app.api.main:app --host 127.0.0.1 --port 8000
```

Open [the website](http://localhost:8000), sign in, and use Adapt, Library, Compare models, Usage, or Settings & API. Documentation is at [the authenticated API reference](http://localhost:8000/docs).

Docker remains an optional local path: configure `.env`, then `docker compose up --build`. The new website is port 8000. The legacy Streamlit client does not participate in the browser session; do not expose it publicly or disable API authentication to deploy it.

## Free-tier generation

Set `PRIMARY_LITELLM_MODEL` and `PRIMARY_LLM_API_KEY` on the server; optionally configure `SECONDARY_*`. Confirm the provider account has a genuinely free allowance with no paid fallback or automatic overage.

Before first seeding, set `parameters.free_tier: true` for that verified model in `models.yaml`. Existing model parameters intentionally survive reseeding; update them via authenticated `PUT /models/{id}`. Rerun `scripts.seed` to refresh environment-backed routing. A configured model may still be blocked if its free-tier status is unconfirmed.

`FREE_ONLY_MODE=true` is the default. This declaration is a guardrail, not proof of provider billing eligibility. Keep embeddings off. The app reserves at most 20 model runs per UTC day by default, permits one generation/comparison at a time, and bounds output tokens. Repairs can make additional provider calls within a run. Failed/interrupted reservations consume quota too. There are no scheduled keep-alives.

## API and exports

Store `WORKFLOW_API_TOKEN` in your workflow secret store, never browser code or a URL.

```bash
curl --fail 'https://YOUR-STUDIO.vercel.app/runs?status=completed' \
  --header "Authorization: Bearer $WORKFLOW_API_TOKEN"
curl --fail 'https://YOUR-STUDIO.vercel.app/runs/RUN_ID/export?format=json' \
  --header "Authorization: Bearer $WORKFLOW_API_TOKEN"
```

Formats: `json` (including provenance, validation and usage), `markdown`, and `text`. Only validated completed runs are exportable; failed candidates remain available for inspection in history.

The workflow token is read-only by default. Deliberately enabling `WORKFLOW_WRITES_ENABLED=true` permits `/generate` and `/compare`. Supply an `Idempotency-Key` for each logical request and reuse it for an exact retry. Completed retries return the saved result; interrupted requests direct you to history instead of silently calling the provider again.

## Verification

```bash
.venv/bin/pytest
.venv/bin/python -m scripts.cloud_preflight
```

Unit tests use explicit storage/provider doubles where needed. Real PostgreSQL tests require a migrated, disposable `TEST_DATABASE_URL`; run `.venv/bin/pytest tests/test_database_integration.py`. GitHub Actions runs migrations, repeat ingestion, privacy, and persistence tests against an ephemeral database; the initial full remote verification completed successfully.

`scripts/browser_smoke.cjs` uses Playwright for a real setup gate and fixture-backed desktop/mobile interactions. Fixtures never enter production storage. On a configured server, `scripts/smoke_test.py` accepts `SMOKE_OWNER_PASSWORD` securely from the environment; it does not generate unless `RUN_LLM_SMOKE_TEST=true`.

## Limitations

- Vercel Hobby requires personal, non-commercial use; eligibility must be confirmed.
- Free Supabase projects can pause when idle and lack automatic backups. Export important outputs and inspect service dashboards for actual usage.
- There is no live LLM reviewer pass. Deterministic script, vocabulary, glossary, structure, and source-reference checks are implemented.
- Dense search needs precomputed vectors and a confirmed free embedding provider. Generation never backfills vectors automatically.
- Provider attempts are bounded to 75 seconds and generation to 230 seconds. A killed request can leave an interrupted run/reservation; its generation lease expires after five minutes. Check history before submitting a new key.
- Null provider usage is unknown, not zero. Local estimates cannot guarantee free billing.
- Live deployment, database privacy enforcement, and real model quality still require external verification.
