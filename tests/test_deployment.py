from __future__ import annotations

from pathlib import Path
from dataclasses import asdict
import json
import ssl
from types import SimpleNamespace

import pytest

from scripts.cloud_preflight import check_environment
from app.core.database import database_engine_options
from app.core.config import Settings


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


def test_production_preflight_requires_explicit_tls_mode():
    base = {"DB_SSL": "true", "DB_POOL_MODE": "transaction"}
    assert status(check_environment(base), "database_transport") == "fail"
    require = check_environment({**base, "DB_SSL_MODE": "require"})
    assert status(require, "database_transport") == "pass"
    assert "without certificate verification" in next(
        check.detail for check in require if check.name == "database_transport"
    )


def test_database_require_mode_encrypts_without_certificate_verification():
    config = SimpleNamespace(
        db_ssl=True, cloud_mode=False, db_ssl_mode="require", db_ssl_root_cert=None,
        db_pool_mode="transaction",
    )
    options = database_engine_options(config)
    context = options["connect_args"]["ssl"]
    assert isinstance(context, ssl.SSLContext)
    assert context.check_hostname is False
    assert context.verify_mode == ssl.CERT_NONE
    assert options["connect_args"]["statement_cache_size"] == 0


def test_database_verify_full_mode_keeps_certificate_verification():
    config = SimpleNamespace(
        db_ssl=True, cloud_mode=False, db_ssl_mode="verify-full", db_ssl_root_cert=None,
        db_pool_mode="session",
    )
    context = database_engine_options(config)["connect_args"]["ssl"]
    assert context.check_hostname is True
    assert context.verify_mode == ssl.CERT_REQUIRED


def test_default_verified_tls_uses_bundled_supabase_ca():
    config = Settings(_env_file=None, db_ssl=True)
    assert config.db_ssl_mode == "verify-full"
    assert config.db_ssl_root_cert is not None
    certificate = Path(config.db_ssl_root_cert)
    assert certificate.is_file()
    assert ssl._ssl._test_decode_cert(str(certificate))["subject"]
    context = database_engine_options(config)["connect_args"]["ssl"]
    assert context.check_hostname is True
    assert context.verify_mode == ssl.CERT_REQUIRED
    assert not context.verify_flags & ssl.VERIFY_X509_STRICT
