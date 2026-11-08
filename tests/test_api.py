from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.api import main
from app.api.routes import sections as sections_route
from app.domain.schemas import ModelResult, SectionResult


class FakeHealthSession:
    def __init__(self):
        self.values = [108, 0]

    async def execute(self, _statement):
        return None

    async def scalar(self, _statement):
        return self.values.pop(0)


class FakeContext:
    async def __aenter__(self):
        self.session = FakeHealthSession()
        return self.session

    async def __aexit__(self, *_args):
        return False


@pytest.mark.asyncio
async def test_health_endpoint(monkeypatch) -> None:
    monkeypatch.setattr(main, "SessionFactory", lambda: FakeContext())
    async def prompt(_session):
        return SimpleNamespace(assembledSha256="hash", addendumVersion=1)
    monkeypatch.setattr(main, "buildSystemPrompt", prompt)
    result = await main.health()
    assert result == {"status": "ok", "database": "ok", "corpus_loaded": True, "chunk_count": 108, "available_models": 0, "prompt_verified": True, "active_addendum_version": 1}


@pytest.mark.asyncio
async def test_sections_endpoint_is_ordered(monkeypatch) -> None:
    expected = [
        SectionResult(section_id="foreword", section_order=1, display_title="Foreword", chunk_count=1),
        SectionResult(section_id="introduction", section_order=2, display_title="Introduction", chunk_count=2),
    ]
    async def fake_list(_session):
        return expected
    monkeypatch.setattr(sections_route, "list_sections", fake_list)
    result = await sections_route.sections(SimpleNamespace())
    assert [item.section_order for item in result] == [1, 2]


def test_no_secret_values_in_model_response() -> None:
    response = ModelResult(
        id=uuid4(), config_key="primary", display_name="Primary", litellm_model="provider/model",
        api_key_env="PRIMARY_LLM_API_KEY", role="generator", parameters={}, priority=10,
        enabled=True, available=True,
    ).model_dump(mode="json")
    assert "api_key" not in response
    assert "secret-value" not in str(response)
    assert response["api_key_env"] == "PRIMARY_LLM_API_KEY"

