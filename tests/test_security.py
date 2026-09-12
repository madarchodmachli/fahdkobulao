from types import SimpleNamespace

import httpx
import pytest
from app.api import main
from app.api.routes import auth
from app.core import security
from app.core.config import Settings


@pytest.fixture(scope="module")
def owner_hash():
    return security.password_hash("a-long-test-owner-password")


@pytest.fixture
def owner(owner_hash, monkeypatch):
    config = Settings(_env_file=None, cloud_mode=True, owner_password_hash=owner_hash,
                      session_secret="s" * 48, workflow_api_token="w" * 48)
    monkeypatch.setattr(main, "get_settings", lambda: config)
    monkeypatch.setattr(auth, "get_settings", lambda: config)
    return config


def test_password_and_rotating_sessions(owner):
    assert security.verify_password("a-long-test-owner-password", owner.owner_password_hash)
    assert not security.verify_password("wrong", owner.owner_password_hash)
    token = security.make_session(owner)
    assert security.valid_session(token, owner)
    assert not security.valid_session(token + "x", owner)
    assert not security.valid_session("invalid", owner)
    owner.session_secret = "new-secret" * 8
    assert not security.valid_session(token, owner)


@pytest.mark.asyncio
async def test_private_api_fails_closed_and_static_is_public(owner):
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=main.app), base_url="https://studio.test") as client:
        response = await client.get("/")
        assert response.status_code == 200
        assert "default-src 'self'" in response.headers["content-security-policy"]
        assert (await client.get("/assets/app.js")).status_code == 200
        for path in ("/runs", "/models", "/settings", "/docs", "/openapi.json"):
            assert (await client.get(path)).status_code == 401
        owner.owner_password_hash = ""
        assert (await client.get("/runs")).status_code == 503


@pytest.mark.asyncio
async def test_workflow_token_read_scope_and_csrf(owner):
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=main.app), base_url="https://studio.test") as client:
        headers = {"Authorization": "Bearer " + owner.workflow_api_token}
        assert (await client.get("/models", headers=headers)).status_code == 403
        assert (await client.post("/generate", headers=headers, json={})).status_code == 403
        # Valid read reaches request validation, without touching the database.
        assert (await client.get("/runs/not-a-uuid", headers=headers)).status_code == 422
        client.cookies.set(security.COOKIE_NAME, security.make_session(owner))
        assert (await client.put("/settings", headers={"Origin": "https://evil.test"}, json={})).status_code == 403
        assert (await client.get("/docs")).status_code == 200


@pytest.mark.asyncio
async def test_login_sets_secure_cookie_without_returning_secrets(owner, monkeypatch):
    async def rate_limit(_session):
        pass
    monkeypatch.setattr(auth, "rate_limit_login", rate_limit)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=main.app), base_url="https://studio.test") as client:
        bad = await client.post("/auth/login", json={"password": "wrong"})
        assert bad.status_code == 401
        good = await client.post("/auth/login", json={"password": "a-long-test-owner-password"})
        assert good.status_code == 200
        cookie = good.headers["set-cookie"]
        assert "HttpOnly" in cookie and "Secure" in cookie and "SameSite=strict" in cookie
        assert good.json() == {"authenticated": True}
        assert (await client.get("/auth/status")).json()["authenticated"] is True
        assert (await client.post("/auth/logout")).status_code == 200
        assert (await client.get("/auth/status")).json()["authenticated"] is False
