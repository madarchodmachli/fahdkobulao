# Verification record — 12 September 2026

## Goal

A professional single-owner Roman Urdu adaptation website, deployed through GitHub and Vercel with Supabase persistence, output APIs, and free-tier guardrails.

## Implemented locally

- Responsive website: owner login, section/scenario adaptation, comparison, history, usage, editable profiles/language/glossary settings, and API examples.
- Signed owner sessions, read-only-by-default workflow token, same-origin write checks, persistent login throttling, private database migration, and server-only secrets.
- JSON/Markdown/plain-text exports restricted to validated completed runs.
- Bounded generation, free-tier declaration checks, daily reservations, one-at-a-time generation, and durable request idempotency.
- Provider attempts and partial/unknown usage retained through repairs, provider failure, and timeouts.
- Vercel configuration, Python runtime requirements, explicit migration/seed commands, and GitHub Actions configuration.

## Checks executed

- Python suite: **70 passed, 4 skipped**. Three skipped tests require a real disposable PostgreSQL database; one is the live-provider placeholder.
- Python compilation and installed dependency consistency checks passed.
- Deployment file preflight passed. This does not validate a remote build or production environment.
- Browser smoke: actual unconfigured login gate checked; desktop/mobile generation, history, comparison, glossary save, API example, and HTML injection protection passed with isolated API fixtures.
- Desktop/mobile screenshots reviewed. The fixture responses are not live model results or database records.

Storage doubles exercise service orchestration but cannot prove PostgreSQL persistence. Real migration, ingestion, RLS, and new-connection persistence tests are configured in `tests/test_database_integration.py` and CI; they remain unexecuted because no test PostgreSQL server is available locally. Live provider generation has not occurred.

## Cloud setup progress

- All three plugin connections now work. GitHub confirms push/admin access to the private `madarchodmachli/fahdkobulao` repository. Its existing initial commit and README were inspected; no app files have been pushed.
- User confirmed personal/non-commercial use. Vercel team `fahdkobulao` is on Hobby; no Vercel project exists yet.
- User approved the Supabase organization and London region. Supabase quoted $0/month; created `roman-urdu-studio`, project `umnadbpodmyondbeqkbe`, in `eu-west-2`. Project status is ACTIVE_HEALTHY and the organization plan is confirmed Free. Its public schema is empty.
- Non-integration tests rerun: 70 passed, 4 integration tests deselected.

## Current blocker

The automated upload reviewer rejects requests above 200,000 bytes. The private GitHub upload (156 files, about 2.4 MB) and corpus-free Vercel runtime upload (61 files, about 209 KB) were both rejected before execution. The user explicitly approved both uploads; retrying still produced the same hard review-limit rejection. No splitting or indirect bypass was attempted.

Deployment requires resolution of this approval-system limit. The Vercel bootstrap skill requires linking and environment verification before migrations, so Supabase schema/ingestion have not run. Production credentials and a verified free-tier model still need configuration after project linkage.

No push, remote CI run, Supabase migration, Vercel deployment, or live API export has completed. Deployment files and browser fixtures are not a deployed service.
