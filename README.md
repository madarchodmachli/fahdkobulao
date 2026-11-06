# Roman Urdu Studio

A private, single-owner website for reading and adapting the supplied Talking to Men corpus, translating the complete book into Roman Urdu with a passage-level coverage audit, and discussing the book through a source-grounded chat API.

## Status

The base application is deployed at `https://fahdkobulao.vercel.app` and its immutable 108-passage corpus is stored in Supabase. The complete-book translation and chat schema is applied; the current source still needs to be pushed and deployed after this change. A generation model remains required before translation, adaptation, or chat can produce model output.

## Architecture

- FastAPI serves a responsive HTML/CSS/JavaScript website at `/` and the protected API.
- PostgreSQL/pgvector stores the immutable 108 chunks, 31 sections, 27 chapters, profiles, glossary edits, adaptation runs, one-to-one translation segments, audit data, chat threads, and usage.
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

Open [the website](http://localhost:8000), sign in, and use Adapt, Library, Translate book, Book chat, Compare models, Usage, or Settings & API. Documentation is at [the authenticated API reference](http://localhost:8000/docs).

Docker remains an optional local path: configure `.env`, then `docker compose up --build`. The new website is port 8000. The legacy Streamlit client does not participate in the browser session; do not expose it publicly or disable API authentication to deploy it.

## Free-tier generation

Set `PRIMARY_LITELLM_MODEL` and `PRIMARY_LLM_API_KEY` on the server; optionally configure `SECONDARY_*`. Confirm the provider account has a genuinely free allowance with no paid fallback or automatic overage.

Before first seeding, set `parameters.free_tier: true` for that verified model in `models.yaml`. Existing model parameters intentionally survive reseeding; update them via authenticated `PUT /models/{id}`. Rerun `scripts.seed` to refresh environment-backed routing. A configured model may still be blocked if its free-tier status is unconfirmed.

On Vercel, add the provider variables, redeploy, then open **Settings & API → Sync environment**. Confirm the model's free-tier status only after checking the provider's current terms, then use **Test**. These owner-only controls replace the remote seeding command.

`FREE_ONLY_MODE=true` is the default. This declaration is a guardrail, not proof of provider billing eligibility. Keep embeddings off. The app allows at most 20 model calls per UTC day by default and bounds output tokens. Complete-book translation processes one saved source passage per call and resumes across days, which is deliberate for free-provider limits. There are no scheduled keep-alives.

## API and exports

Store `WORKFLOW_API_TOKEN` in your workflow secret store, never browser code or a URL.

```bash
curl --fail 'https://YOUR-STUDIO.vercel.app/runs?status=completed' \
  --header "Authorization: Bearer $WORKFLOW_API_TOKEN"
curl --fail 'https://YOUR-STUDIO.vercel.app/runs/RUN_ID/export?format=json' \
  --header "Authorization: Bearer $WORKFLOW_API_TOKEN"
```

Formats: `json` (including provenance, validation and usage), `markdown`, and `text`. Only validated completed runs are exportable; failed candidates remain available for inspection in history.

Complete-book and chat endpoints:

```bash
curl --fail 'https://YOUR-STUDIO.vercel.app/translations/JOB_ID' \
  --header "Authorization: Bearer $WORKFLOW_API_TOKEN"
curl --fail 'https://YOUR-STUDIO.vercel.app/translations/JOB_ID/loss-report.txt' \
  --header "Authorization: Bearer $WORKFLOW_API_TOKEN"
curl --fail 'https://YOUR-STUDIO.vercel.app/translations/JOB_ID/export.txt' \
  --header "Authorization: Bearer $WORKFLOW_API_TOKEN"
curl --fail 'https://YOUR-STUDIO.vercel.app/chat/threads/THREAD_ID' \
  --header "Authorization: Bearer $WORKFLOW_API_TOKEN"
```

The workflow token is read-only by default. Deliberately enabling `WORKFLOW_WRITES_ENABLED=true` also permits scoped generation, translation progression, and chat writes. Supply an `Idempotency-Key` for adaptation/comparison requests and reuse it for an exact retry.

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
- Translation audits prove that every saved source passage was processed and detect paragraph, number, output-length, non-Latin-script, and provider-truncation anomalies. No automated check can guarantee perfect semantic equivalence; flagged passages should be reviewed or retried.
- Dense search needs precomputed vectors and a confirmed free embedding provider. Generation never backfills vectors automatically.
- Provider attempts are bounded to 75 seconds and generation to 230 seconds. A killed request can leave an interrupted run/reservation; its generation lease expires after five minutes. Check history before submitting a new key.
- Null provider usage is unknown, not zero. Local estimates cannot guarantee free billing.
- Real model quality remains unverified until an available model and provider credentials are configured.
