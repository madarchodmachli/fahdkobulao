# Roman Urdu Studio

A private, single-owner website for reading and adapting the supplied Talking to Men corpus, translating the complete book into Roman Urdu with a passage-level coverage audit, and discussing the book through a source-grounded chat API. Every AI call is governed by one verified Localization Harness plus a versioned owner addendum. See [prompt governance](docs/prompt-governance.md).

## Status

The application is deployed at `https://fahdkobulao.vercel.app` and its immutable 108-passage corpus is stored in Supabase. One pinned model configuration serves translation, adaptation, analysis, and discussion through a single audited gateway.

## Architecture

- FastAPI serves a responsive HTML/CSS/JavaScript website at `/` and the protected API.
- PostgreSQL/pgvector stores the immutable 108 chunks, 31 sections, 27 chapters, prompt versions, exact prompt snapshots, one-to-one translation segments, AI run audits, chat threads, and usage.
- LiteLLM is called only by `runAI()`. Model credentials remain server-side, while deterministic validators perform adaptation checks without extra model calls.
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
.venv/bin/uvicorn app.api.main:app --host 127.0.0.1 --port 8000
```

Open [the website](http://localhost:8000), sign in, and use Adapt, Library, Translate book, Book chat, Instructions, Usage, or Settings & API. Documentation is at [the authenticated API reference](http://localhost:8000/docs).

## Governed instructions and source scope

Every AI call uses the exact Localization Harness in `prompts/harness/base.md`. Open **Instructions** to inspect its verified hash and manage one versioned owner addendum. The base is read-only; publishing or rolling back an addendum creates a new immutable version. Every output stores the full prompt, hashes, input, model parameters, validation, and output used for that run.

- **Translate book** processes all 108 passages individually in canonical order. The live job manager refreshes progress automatically, permits pause/resume, allows edits for unstarted passages, and supports cancellation followed by permanent deletion. Only one active job may exist for the book; database and application checks prevent duplicates and concurrent passage claims. The downloadable coverage report records deterministic loss signals.
- **Adapt** sends only the selected section's source passages and the owner's request.
- **Book chat** sends the complete book or selected section as source text for each answer. It does not silently inject earlier messages, summaries, profiles, or hidden instructions.

If the base file, stored content, or approved hash differs, all AI calls fail explicitly. Harness changes affect only future calls; in-flight and saved runs keep their original prompt snapshot.

Docker remains an optional local path: configure `.env`, then `docker compose up --build`. The new website is port 8000. The legacy Streamlit client does not participate in the browser session; do not expose it publicly or disable API authentication to deploy it.

## Model configuration

Set `PRIMARY_LLM_API_KEY` for the selectable GPT-6.1 Terra and GPT-5.6 Sol routes, `SECONDARY_LLM_API_KEY` for the selectable Claude Sonnet 5.5 and Claude Opus 5.6 routes, and `REVIEWER_LLM_API_KEY` for Gemini 4 Argon. Model identifiers and high-reasoning parameters are pinned in `models.yaml`; every selection receives the same verified Localization Harness. Provider keys stay server-side. Use provider-side budgets and inspect actual billing in the provider dashboard.

The governed model IDs and generation parameters are restored from `models.yaml` whenever the registry is seeded. Rerun `scripts.seed` to refresh routing after a configuration change.

On Vercel, add the provider variables, redeploy, then open **Settings & API → Sync environment** and use **Test** for the pinned connection.

The app applies a daily model-call limit and bounds output tokens. Complete-book translation processes one saved source passage at a time and resumes without repeating completed work. There are no scheduled keep-alives.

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
- Deterministic script, section-contract, duplication, word-ratio, pronoun-mixing, number, name, credential, and truncation checks are stored with each adaptation run.
- Translation audits prove that every saved source passage was processed and detect paragraph, number, output-length, non-Latin-script, and provider-truncation anomalies. No automated check can guarantee perfect semantic equivalence; flagged passages should be reviewed or retried.
- Dense search needs precomputed vectors and a confirmed free embedding provider. Generation never backfills vectors automatically.
- Provider attempts are bounded to 75 seconds and generation to 230 seconds. A killed request can leave an interrupted run/reservation; its generation lease expires after five minutes. Check history before submitting a new key.
- Null provider usage is unknown, not zero. Local estimates cannot guarantee free billing.
- Model quality and provider availability still require live production checks; automated tests use provider doubles.
