# Verification record — 5 November 2026

## Goal

A professional single-owner Roman Urdu adaptation website, deployed through GitHub and Vercel with Supabase persistence, output APIs, and free-tier guardrails.

## Implemented locally

- Responsive website: owner login, source reader, section/scenario adaptation, comparison, resumable full-book translation, TXT coverage/export, complete-corpus or section chat, history, usage, in-app component knowledge base with the inspectable Author Persona Harness v1.0, settings, and API examples.
- Signed owner sessions, read-only-by-default workflow token, same-origin write checks, persistent login throttling, private database migration, and server-only secrets.
- JSON/Markdown/plain-text exports restricted to validated completed runs.
- Bounded generation, free-tier declaration checks, daily reservations, one-at-a-time generation, and durable request idempotency.
- Provider attempts and partial/unknown usage retained through repairs, provider failure, and timeouts.
- Vercel configuration, Python runtime requirements, explicit migration/seed commands, and GitHub Actions configuration.

## Checks executed

- Python suite: **93 passed, 4 skipped**. The skipped tests require disposable infrastructure or explicit live-provider execution.
- Python compilation and installed dependency consistency checks passed.
- Deployment file preflight passed. This does not validate a remote build or production environment.
- Browser smoke: actual unconfigured login gate checked; desktop/mobile generation, history, comparison, glossary save, API example, and HTML injection protection passed with isolated API fixtures.
- Desktop/mobile screenshots reviewed. The fixture responses are not live model results or database records.

Storage doubles exercise service orchestration but cannot prove PostgreSQL persistence. Real migration, ingestion, RLS, and new-connection persistence tests are configured in `tests/test_database_integration.py` and CI. Live provider adaptation and book chat have also been exercised successfully in production.

## Cloud setup progress

- All three plugin connections work. The application and canonical corpus were pushed to private `madarchodmachli/fahdkobulao` as four reviewable commits using local Git. Local and remote `main` matched at `f66da6fe05d5c24caab227f2c526a8513e243b39` before this status update.
- User confirmed personal/non-commercial use. Vercel team `fahdkobulao` is on Hobby; no Vercel project exists yet.
- User approved the Supabase organization and London region. Supabase quoted $0/month; created `roman-urdu-studio`, project `umnadbpodmyondbeqkbe`, in `eu-west-2`. Project status is ACTIVE_HEALTHY and the organization plan is confirmed Free. Its public schema is empty.
- Non-integration tests rerun: 70 passed, 4 integration tests deselected.

## GitHub verification

GitHub Actions run [34707822687](https://github.com/madarchodmachli/fahdkobulao/actions/runs/34707822687) completed successfully in 1m11s. It installed dependencies, ran non-provider tests, applied both migrations to fresh PostgreSQL/pgvector, seeded settings, performed repeat immutable-corpus ingestion, ran deployment/database preflight, and verified real persistence and idempotent generation with a simulated provider.

## Current cloud state

The production Supabase project contains the verified immutable corpus (108 passages / 31 sections) and schema revision `0005_translation_fk_indexes`. The four translation/chat tables have RLS enabled, no browser-role policies, and covering foreign-key indexes. The base Vercel application is live at `https://fahdkobulao.vercel.app` and linked to GitHub.

The current change replaces the eight-passage whole-book shortcut with all 108 source passages in canonical order, adds explicit per-answer coverage reporting, adds an authenticated component knowledge base, and wires the configured Gemini model into integrity review. It requires deployment and a final live browser/API verification after this commit.
