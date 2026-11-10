"""Read-only deployment checks. Never prints credentials or raw database errors."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Mapping
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]


@dataclass(frozen=True)
class Check:
    name: str
    status: str
    detail: str


def check_files(root: Path = ROOT) -> list[Check]:
    required = (
        "api/index.py", "vercel.json", ".vercelignore", ".python-version",
        "requirements.txt", "app/web/index.html", "app/web/app.js", "app/web/style.css", "models.yaml",
        "data/config/roman_urdu_lexicon.txt", "prompts/harness/base.md",
    )
    missing = [path for path in required if not (root / path).is_file()]
    return [Check(
        "deployment_files", "fail" if missing else "pass",
        "Missing: " + ", ".join(missing) if missing else "Entrypoint, browser assets, prompts and configuration are present.",
    )]


def check_environment(environment: Mapping[str, str]) -> list[Check]:
    """Validate cloud-only inputs without returning any part of a secret value."""
    checks: list[Check] = []
    try:
        database = urlsplit(environment.get("DATABASE_URL", ""))
        valid_database = bool(
            database.scheme == "postgresql+asyncpg"
            and database.hostname
            and database.hostname.endswith(".pooler.supabase.com")
            and database.port == 6543
            and database.username
            and database.password
            and database.path == "/postgres"
        )
    except ValueError:
        valid_database = False
    checks.append(Check(
        "database_url", "pass" if valid_database else "fail",
        "Supabase transaction pooler URL is configured." if valid_database else
        "Set DATABASE_URL to the asyncpg transaction pooler URL from Supabase Connect (port 6543).",
    ))
    debug = environment.get("DEBUG", "false").strip().lower() in {"true", "1", "yes", "on"}
    checks.append(Check("debug", "fail" if debug else "pass", "DEBUG must remain false in production."))
    true_values = {"true", "1", "yes", "on"}
    cloud_mode = environment.get("CLOUD_MODE", "").lower() in true_values or environment.get("VERCEL") == "1"
    auto_initialize = environment.get("AUTO_INITIALIZE", "false").lower() in true_values
    checks.append(Check(
        "cloud_startup", "pass" if cloud_mode and not auto_initialize else "fail",
        "Enable CLOUD_MODE and keep AUTO_INITIALIZE false so cold starts do not mutate the database.",
    ))
    ssl_mode = environment.get("DB_SSL_MODE", "").strip().lower()
    encrypted_pooler = (
        environment.get("DB_SSL", "").lower() in true_values
        and environment.get("DB_POOL_MODE") == "transaction"
        and ssl_mode in {"require", "verify-full"}
    )
    checks.append(Check(
        "database_transport", "pass" if encrypted_pooler else "fail",
        (
            "Supabase transaction-pooler TLS is enabled with certificate verification."
            if encrypted_pooler and ssl_mode == "verify-full" else
            "Supabase transaction-pooler TLS is encrypted without certificate verification."
            if encrypted_pooler else
            "Set DB_SSL=true, DB_POOL_MODE=transaction and DB_SSL_MODE=require or verify-full."
        ),
    ))
    try:
        algorithm, rounds, salt, digest = environment.get("OWNER_PASSWORD_HASH", "").split("$")
        password_hash_valid = (
            algorithm == "pbkdf2_sha256" and 600_000 <= int(rounds) <= 2_000_000
            and len(bytes.fromhex(salt)) == 16 and len(bytes.fromhex(digest)) == 32
        )
    except (ValueError, TypeError):
        password_hash_valid = False
    session_secret = environment.get("SESSION_SECRET", "")
    workflow_token = environment.get("WORKFLOW_API_TOKEN", "")
    owner_access_valid = password_hash_valid and len(session_secret) >= 32 and len(workflow_token) >= 32 and session_secret != workflow_token
    checks.append(Check(
        "owner_access", "pass" if owner_access_valid else "fail",
        "Set a generated OWNER_PASSWORD_HASH plus distinct SESSION_SECRET and WORKFLOW_API_TOKEN values of at least 32 characters.",
    ))
    free_only = environment.get("FREE_ONLY_MODE", "false").lower() in true_values
    checks.append(Check(
        "paid_model_mode", "fail" if free_only else "pass",
        "Keep FREE_ONLY_MODE=false because the production model routes are configured as paid.",
    ))
    exposed_secret = any(
        value and key.startswith(("NEXT_PUBLIC_", "VITE_", "PUBLIC_"))
        and any(term in key for term in ("PASSWORD", "SECRET", "SERVICE_ROLE", "DATABASE_URL", "LLM_API_KEY", "WORKFLOW_API_TOKEN"))
        for key, value in environment.items()
    )
    checks.append(Check(
        "server_only_secrets", "fail" if exposed_secret else "pass",
        "Remove secret values from public/browser-prefixed environment variables." if exposed_secret else
        "No known server secret is configured with a public/browser prefix.",
    ))
    routes = (
        ("PRIMARY_LITELLM_MODEL", "PRIMARY_LLM_API_KEY"),
        ("SECONDARY_LITELLM_MODEL", "SECONDARY_LLM_API_KEY"),
        ("REVIEWER_LITELLM_MODEL", "REVIEWER_LLM_API_KEY"),
    )
    configured_routes = sum(
        bool(environment.get(model_name, "").strip() and environment.get(key_name, "").strip())
        for model_name, key_name in routes
    )
    checks.append(Check(
        "model_credentials", "pass" if configured_routes else "info",
        f"{configured_routes} of {len(routes)} selectable model routes are configured; provider quota and live responses remain separate checks.",
    ))
    return checks


async def check_database() -> list[Check]:
    engine = None
    try:
        from sqlalchemy import text

        from app.core.database import SessionFactory, engine
        from app.db.base import Base
        from app.db import models  # noqa: F401 -- registers metadata

        async with asyncio.timeout(30):
            async with SessionFactory() as session:
                vector = await session.scalar(text("SELECT EXISTS (SELECT 1 FROM pg_extension WHERE extname = 'vector')"))
                counts = (await session.execute(text(
                    "SELECT count(*) AS chunks, count(DISTINCT section_id) AS sections, "
                    "count(DISTINCT chapter_number) AS chapters FROM chunks"
                ))).one()
                tables = list(Base.metadata.tables) + ["workflow_requests", "generation_lease", "login_attempts", "alembic_version"]
                protected = (await session.execute(text(
                    "SELECT c.relname, c.relrowsecurity FROM pg_class c "
                    "JOIN pg_namespace n ON n.oid = c.relnamespace "
                    "WHERE n.nspname = 'public' AND c.relname = ANY(:tables)"
                ), {"tables": tables})).all()
                database_bytes = await session.scalar(text("SELECT pg_database_size(current_database())"))
                revision = await session.scalar(text("SELECT version_num FROM alembic_version"))
        expected_tables = len(tables)
        private = len(protected) == expected_tables and all(row.relrowsecurity for row in protected)
        corpus_ok = (counts.chunks, counts.sections, counts.chapters) == (108, 31, 27)
        return [
            Check("database_connection", "pass", "Database responded to read-only checks."),
            Check("pgvector", "pass" if vector else "fail", "pgvector extension is installed." if vector else "Apply the database migrations."),
            Check("corpus", "pass" if corpus_ok else "fail", f"Found {counts.chunks} chunks, {counts.sections} sections and {counts.chapters} chapters; expected 108/31/27."),
            Check("database_privacy", "pass" if private else "fail", "Application tables have row-level security enabled." if private else "Apply the cloud privacy migration; every application table needs row-level security."),
            Check("schema_revision", "pass" if revision == "0007_prompt_governance" else "fail", "Expected schema revision: 0007_prompt_governance."),
            Check("database_size", "info", f"Current database size: {database_bytes / (1024 * 1024):.1f} MiB. Confirm billable usage in Supabase's dashboard."),
        ]
    except Exception:
        return [Check(
            "database_connection", "fail",
            "Database verification failed. Check connection settings, project status and applied migrations. Credentials and database error details have been withheld.",
        )]
    finally:
        if engine is not None:
            await engine.dispose()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--production", action="store_true", help="Also check the production process environment; does not load a .env file.")
    parser.add_argument("--database", action="store_true", help="Run read-only checks using the application's configured database connection.")
    parser.add_argument("--json", action="store_true", help="Emit machine-readable check results.")
    args = parser.parse_args()
    checks = check_files()
    if args.production:
        checks.extend(check_environment(os.environ))
    if args.database:
        checks.extend(asyncio.run(check_database()))
    if args.json:
        print(json.dumps({"checks": [asdict(check) for check in checks]}, indent=2))
    else:
        for check in checks:
            print(f"{check.status.upper():4} {check.name}: {check.detail}")
    return int(any(check.status == "fail" for check in checks))


if __name__ == "__main__":
    raise SystemExit(main())
