"""One owner, signed browser sessions, and a separately scoped workflow token."""
from __future__ import annotations

import hashlib
import hmac
import secrets
import time

from fastapi import Request
from app.core.config import get_settings

COOKIE_NAME = "roman_urdu_owner"
ITERATIONS = 600000


def password_hash(password: str) -> str:
    if len(password) < 14:
        raise ValueError("Use an owner password of at least 14 characters")
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, ITERATIONS)
    return f"pbkdf2_sha256${ITERATIONS}${salt.hex()}${digest.hex()}"


def valid_password_hash(encoded: str) -> bool:
    try:
        algorithm, rounds, salt, digest = encoded.split("$")
        return (algorithm == "pbkdf2_sha256" and 600000 <= int(rounds) <= 2000000
                and len(bytes.fromhex(salt)) == 16 and len(bytes.fromhex(digest)) == 32)
    except (ValueError, TypeError):
        return False


def verify_password(password: str, encoded: str) -> bool:
    if not valid_password_hash(encoded) or len(password) > 1024:
        return False
    _, rounds, salt, expected = encoded.split("$")
    actual = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), int(rounds))
    return hmac.compare_digest(actual.hex(), expected)


def auth_configured(config=None) -> bool:
    config = config or get_settings()
    return valid_password_hash(config.owner_password_hash) and len(config.session_secret) >= 32


def _signature(payload: str, config) -> str:
    return hmac.new(config.session_secret.encode(), payload.encode(), hashlib.sha256).hexdigest()


def make_session(config=None) -> str:
    config = config or get_settings()
    if not auth_configured(config):
        raise ValueError("Owner login is not configured")
    epoch = int(time.time())
    version = hashlib.sha256(config.owner_password_hash.encode()).hexdigest()[:16]
    payload = f"{epoch}.{epoch + config.session_hours * 3600}.{version}.{secrets.token_hex(16)}"
    return f"{payload}.{_signature(payload, config)}"


def valid_session(token: str | None, config=None) -> bool:
    config = config or get_settings()
    if not token or not auth_configured(config):
        return False
    try:
        issued, expiry, version, nonce, signature = token.split(".")
        now = int(time.time())
        if not (int(issued) <= now < int(expiry) <= int(issued) + config.session_hours * 3600):
            return False
        expected_version = hashlib.sha256(config.owner_password_hash.encode()).hexdigest()[:16]
        if version != expected_version or len(nonce) != 32:
            return False
        return hmac.compare_digest(signature, _signature(".".join([issued, expiry, version, nonce]), config))
    except (ValueError, TypeError):
        return False


def valid_workflow_token(request: Request, config=None) -> bool:
    config = config or get_settings()
    token = config.workflow_api_token
    provided = request.headers.get("authorization", "")
    return len(token) >= 32 and hmac.compare_digest(provided, f"Bearer {token}")


def same_origin(request: Request) -> bool:
    origin = request.headers.get("origin")
    return not origin or origin == str(request.base_url).rstrip("/")
