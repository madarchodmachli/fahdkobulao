from __future__ import annotations

from dataclasses import asdict
import json

import pytest

from scripts.cloud_preflight import check_environment


def status(checks, name):
    return next(check.status for check in checks if check.name == name)


@pytest.mark.parametrize("url", [
    "postgresql+asyncpg://postgres:local-secret@localhost:5432/postgres",
    "postgresql+asyncpg://postgres.project:secret@aws-0-region.pooler.supabase.com:5432/postgres",
    "postgresql+asyncpg://postgres.project:secret@aws-0-region.pooler.supabase.com:not-a-port/postgres",
    "postgresql+asyncpg://postgres.project:secret@pooler.supabase.com.attacker.test:6543/postgres",
    "postgresql+asyncpg://postgres.project@aws-0-region.pooler.supabase.com:6543/postgres",
    "",
])
def test_production_preflight_rejects_wrong_or_incomplete_pooler_url(url):
    assert status(check_environment({"DATABASE_URL": url}), "database_url") == "fail"


def test_production_preflight_accepts_encoded_database_password_and_never_discloses_it():
    environment = {
        "DATABASE_URL": "postgresql+asyncpg://postgres.project:secret%3Ap%40ss@aws-0-region.pooler.supabase.com:6543/postgres",
        "PRIMARY_LITELLM_MODEL": "example/provider-model",
        "PRIMARY_LLM_API_KEY": "private-model-key",
    }
    checks = check_environment(environment)
    assert status(checks, "database_url") == "pass"
    assert status(checks, "model_credentials") == "pass"
    output = json.dumps([asdict(check) for check in checks])
    for secret in environment.values():
        assert secret not in output
    assert "secret%3Ap%40ss" not in output


def test_preflight_rejects_public_secret_configuration_and_debug():
    checks = check_environment({"VITE_DATABASE_URL": "credential-bearing-url", "DEBUG": "true"})
    assert status(checks, "server_only_secrets") == "fail"
    assert status(checks, "debug") == "fail"
    assert "credential-bearing-url" not in json.dumps([asdict(check) for check in checks])


def test_missing_model_key_does_not_prevent_read_only_deployment():
    checks = check_environment({"PRIMARY_LITELLM_MODEL": "example/provider-model"})
    assert status(checks, "model_credentials") == "info"
