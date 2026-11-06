# Cloud deployment

This application is one private workspace for one owner. Vercel runs the website and Python API in one project; Supabase stores the corpus, adaptations, complete-book translation audits, book-chat history, validation results, and usage. GitHub holds the versioned application and runs verification. The database and model credentials belong only in server environment variables.

## Free-tier boundaries

- **Vercel Hobby:** personal, non-commercial use only. A business or commercial workflow needs a different eligible plan or host. Hobby limits can suspend a feature until the allowance resets; this setup does not enable paid upgrades. See [Vercel Hobby](https://vercel.com/docs/plans/hobby).
- **Supabase Free:** currently includes a 500 MB database, 5 GB egress, and two active projects. Free projects pause after one week of inactivity, so an idle application may require resuming its database in the dashboard. Automatic database backups are not included; download important adaptations regularly. See [Supabase pricing](https://supabase.com/pricing).
- **Model providers:** hosting allowances do not include LLM tokens. Keep generation disabled until a provider key is configured with a provider-side quota or hard spending limit. A free model allowance depends on the provider and can change. Local cost estimates cannot enforce the provider's billing policy.
- There are no scheduled keep-alive requests, paid database branches, image services, or external analytics. Reusing saved adaptations avoids unnecessary generation. Keep embeddings disabled unless needed; the integrity reviewer adds one Gemini call per reviewed result and can be switched off in Settings.

## Runtime design

`api/index.py` exports the existing FastAPI `app`. Vercel's FastAPI integration recognizes that entrypoint and serves the application as one Python function. The project uses Python 3.12 and a 300-second maximum request duration with Fluid compute. The normal Python function bundle limit is 500 MB. See [Vercel FastAPI](https://vercel.com/docs/frameworks/backend/fastapi), [Python runtime](https://vercel.com/docs/functions/runtimes/python), and [function limits](https://vercel.com/docs/functions/limitations).

The browser assets live in `app/web`; only that directory may be served as static files. The upload and bundle exclusions remove `.env` files, the local virtual environment, Streamlit, original source documents, the raw corpus, tests, migrations, and exports. Prompts and language configuration remain server-side application files. The deployment never runs corpus ingestion or a schema migration during a cold start.

## 1. Prepare Supabase

Create or select one **Free** project in the intended account. Keep the default provider hostname and avoid paid add-ons. Use the actual host from **Connect**, because a region does not uniquely identify the pooler host.

For Vercel, copy the **Transaction pooler** connection string, which uses port `6543` and supports IPv4 on Free. Configure the async Python driver, encrypted connections, and disabled prepared-statement caching. Use the **Session pooler** on port `5432` for migrations; a direct connection is also suitable where IPv6 is available. See [Supabase connection guidance](https://supabase.com/docs/guides/database/connecting-to-postgres).

The application uses its own protected API. Browser clients do not receive a Supabase database password or service-role key. Application tables should have RLS enabled and no grants or policies exposing them to `anon` or `authenticated`; the server database connection supplies the intended private access. This also avoids depending on [Supabase's changing automatic Data API exposure defaults](https://supabase.com/changelog).

## 2. Migrate and seed once

Run setup from a trusted machine with the original canonical `data/source/talking_to_men_rag/rag/chunks.jsonl` available. Put the database URLs in an ignored local `.env` or the process environment. Do not paste credentials into a command or commit them.

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install -e '.[migrate,server,test]'
.venv/bin/alembic upgrade head
.venv/bin/python -m scripts.seed
.venv/bin/python -m scripts.ingest
.venv/bin/python -m scripts.ingest
```

The second ingestion is intentional: it checks that rerunning setup preserves immutable source text and the 108-chunk chain. Successful ingestion reports 108 chunks, 31 sections, 27 chapters, and valid previous/next links. Repeat `scripts.seed` after changing environment-backed model definitions. Do not run migrations or ingestion as Vercel build commands.

## 3. Deploy with GitHub and Vercel

Push this repository to `madarchodmachli/fahdkobulao`, inspect its Actions result, and import that repository into a **Hobby** Vercel project. Select the **FastAPI** framework preset with the repository root as the root directory. The checked-in `vercel.json` supplies function limits; no frontend build, custom output directory, Docker image, or paid service is required.

Set the server configuration in Vercel before the production deployment. Scope production credentials to **Production**. A preview that receives production database credentials can mutate production data, so use protected previews without those credentials unless that access is deliberately needed. Do not copy database or model secrets into public browser variables.

Use the generated `*.vercel.app` address; a custom domain is optional. Keep Fluid compute enabled, as the configured 300-second duration requires it on Hobby. Verify the resulting deployment before relying on it: the owner can sign in, original passages open from Library, translation and chat pages load, an adaptation can be saved when a model is configured, and exports are downloadable through the authenticated API.

### Production environment

| Variable | Required configuration |
| --- | --- |
| `DATABASE_URL` | Actual transaction pooler URL, `postgresql+asyncpg` scheme, port 6543; URL-encode password characters. |
| `CLOUD_MODE` / `AUTO_INITIALIZE` | `true` / `false` |
| `DB_SSL` / `DB_POOL_MODE` | `true` / `transaction` |
| `DB_SSL_MODE` | `verify-full`; the official Supabase CA certificate is bundled so hostname and certificate verification remain enabled. Python's strict legacy-CA extension check is disabled for this certificate. |
| `DB_SSL_ROOT_CERT` | Optional override for a rotated provider CA; leave unset to use the bundled Supabase CA. |
| `AUTH_ENABLED` | `true`; cloud mode also forces access protection. |
| `OWNER_PASSWORD_HASH` | Generate locally with `python -m scripts.create_owner_credentials`. Not a plaintext password. |
| `SESSION_SECRET` / `WORKFLOW_API_TOKEN` | Distinct generated secrets, at least 32 characters each. |
| `WORKFLOW_WRITES_ENABLED` | `false` unless API-triggered generation is deliberately needed. |
| `FREE_ONLY_MODE` | `true`; verify provider allowance and declare model parameters accordingly. |
| `DAILY_GENERATION_LIMIT` / `MAX_OUTPUT_TOKENS` | Defaults `20` / `5000`; lower if desired. |
| `ENABLE_DENSE_RETRIEVAL` / `DEBUG` | `false` / `false` |
| `PRIMARY_LITELLM_MODEL` / `PRIMARY_LLM_API_KEY` | Adaptation and literal-translation model and secret key. |
| `SECONDARY_LITELLM_MODEL` / `SECONDARY_LLM_API_KEY` | Book-chat model and secret key. |
| `REVIEWER_LITELLM_MODEL` / `REVIEWER_LLM_API_KEY` | Gemini integrity-review model and secret key. |

The trusted migration machine additionally needs `SYNC_DATABASE_URL` using `postgresql+psycopg` and the actual session pooler port 5432. Use `sslmode=verify-full` with the Supabase CA certificate when available. This URL is not needed in the deployed runtime. Seed model routing using the same provider configuration as production. Leave source-path variables unset in Vercel so packaged assets resolve correctly.

Run `python -m scripts.cloud_preflight --production --database` on a trusted machine with the production environment exported. It prints no secrets; the production environment check does not load `.env` implicitly. Database checks are read-only and require migration/ingestion to have completed first.

## CI and later updates

The GitHub workflow runs the non-provider tests and a real PostgreSQL/pgvector migration, seed, and repeat-ingestion check on Python 3.12. It uses an ephemeral database and no live LLM keys. It has read-only repository permissions, a short timeout, and cancels superseded runs. Vercel's GitHub integration handles deployments; no Vercel deploy token is needed in GitHub Actions.

Schema changes must be applied deliberately before deploying code that requires them. Free-tier preview database branching is not used. Preserve compatibility during deployment and export data before any destructive migration. Review service usage dashboards periodically; single-user operation lowers usage but does not make quotas unlimited.

## Verification status

Checked-in configuration is not proof of a deployed service. A completed cloud handoff requires a live Supabase project, applied migrations and verified ingestion, a successful Vercel build, an authenticated website check, and a successful API export. A model response additionally requires a valid provider configuration and live generation test.
