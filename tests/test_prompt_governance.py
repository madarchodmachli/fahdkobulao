from __future__ import annotations

import hashlib
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import HTTPException

from app.core.exceptions import PromptGovernanceError, ProviderError
from app.db.models import AIRun, PromptAddendumVersion, PromptBaseVersion
from app.domain.schemas import AIRunRequest, LLMResult, SystemPromptResult
from app.services import ai_gateway, system_prompt
from app.services.ai_gateway import build_task_envelope, parse_task_envelope, runAI
from app.services.asset_loader import load_yaml
from app.services.llm_gateway import safe_provider_message
from app.services.system_prompt import BASE_SEED_SHA256, buildSystemPrompt, publish_addendum


BASE = Path("prompts/harness/base.md")


class ScalarResult:
    def __init__(self, value):
        self.value = value

    def scalar_one_or_none(self):
        return self.value

    def scalars(self):
        values = self.value if isinstance(self.value, list) else [self.value]
        return SimpleNamespace(all=lambda: values)


def addendum(content: str, version: int = 1, active: bool = True) -> PromptAddendumVersion:
    row = PromptAddendumVersion(
        version=version,
        content=content,
        sha256=hashlib.sha256(content.encode()).hexdigest(),
        created_by="owner",
        note="test",
        is_active=active,
    )
    row.id = uuid4()
    row.created_at = datetime.now(UTC)
    return row


class AssemblySession:
    def __init__(self, active):
        self.active = active

    async def execute(self, _statement):
        return ScalarResult([self.active])


@pytest.mark.asyncio
@pytest.mark.parametrize("content", ["", "Owner note", "  \nwhitespace preserved  "])
async def test_assembly_snapshots_base_verbatim(monkeypatch, content):
    base_text = BASE.read_text(encoding="utf-8")
    base = PromptBaseVersion(version=1, content=base_text, sha256=BASE_SEED_SHA256)

    async def verified(_session):
        return base, base_text

    monkeypatch.setattr(system_prompt, "_verified_base", verified)
    result = await buildSystemPrompt(AssemblySession(addendum(content)))
    assert result.text.startswith(base_text)
    assert result.text[:len(base_text)] == base_text
    if content == "":
        assert result.text == base_text
    else:
        assert result.text == f"{base_text}\n\n--- OWNER ADDENDUM (version 1) ---\n{content}"
    assert result.assembledSha256 == hashlib.sha256(result.text.encode()).hexdigest()


def test_base_file_matches_approved_seed_hash():
    assert hashlib.sha256(BASE.read_bytes()).hexdigest() == BASE_SEED_SHA256


def test_missing_and_changed_base_fail_loudly(tmp_path, monkeypatch):
    missing = tmp_path / "missing.md"
    monkeypatch.setattr(system_prompt, "BASE_PATH", missing)
    with pytest.raises(PromptGovernanceError, match="missing"):
        system_prompt._read_base_file()
    changed = tmp_path / "base.md"
    changed.write_text("changed", encoding="utf-8")
    monkeypatch.setattr(system_prompt, "BASE_PATH", changed)
    with pytest.raises(PromptGovernanceError, match="hash"):
        import asyncio
        asyncio.run(system_prompt.seed_prompt_governance(SimpleNamespace()))


def test_adapt_chapter_requires_source_before_any_model_call():
    with pytest.raises(PromptGovernanceError, match="source_text"):
        build_task_envelope(AIRunRequest(mode="adapt_chapter", source_text=""))


def test_openai_terra_uses_non_reasoning_sampling_configuration():
    models = load_yaml(Path("models.yaml"))["models"]
    primary = next(item for item in models if item["config_key"] == "primary")
    assert primary["parameters"]["reasoning_effort"] == "none"
    assert primary["parameters"]["temperature"] == 0.1


@pytest.mark.parametrize(("status", "message"), [
    (400, "rejected the configured generation settings"),
    (404, "not available to this provider account"),
])
def test_provider_configuration_errors_are_actionable(status, message):
    error = RuntimeError("sensitive provider response")
    error.status_code = status
    assert message in safe_provider_message(error)
    assert "sensitive" not in safe_provider_message(error)


class GatewaySession:
    def __init__(self):
        self.model = SimpleNamespace(
            id=uuid4(),
            config_key="primary",
            display_name="Test model",
            litellm_model="test/model",
            api_key_env="TEST_MODEL_API_KEY",
            api_base_env=None,
            parameters={"free_tier": True, "temperature": 0.1, "max_tokens": 1000},
            enabled=True,
            available=True,
        )
        self.rows = {}
        self.get_ids = []

    async def execute(self, _statement):
        return ScalarResult(self.model)

    def add(self, row):
        row.id = row.id or uuid4()
        row.created_at = datetime.now(UTC)
        self.rows[row.id] = row

    async def commit(self):
        pass

    async def rollback(self):
        pass

    async def refresh(self, _row):
        pass

    async def get(self, cls, identity):
        self.get_ids.append(identity)
        row = self.rows.get(identity)
        return row if isinstance(row, cls) else None


def prompt_snapshot(text=None):
    text = text if text is not None else BASE.read_text(encoding="utf-8")
    digest = hashlib.sha256(text.encode()).hexdigest()
    return SystemPromptResult(
        text=text,
        baseVersion=1,
        baseSha256=BASE_SEED_SHA256,
        addendumVersion=1,
        addendumSha256=hashlib.sha256(b"").hexdigest(),
        assembledSha256=digest,
    )


def valid_output():
    paragraph = "Tum source ki har baat ko bilkul usi sequence mein samajh sakti ho aur tamam aham details yahan mehfooz rehti hain."
    return (
        "A. Complete adapted chapter\n\n" + paragraph +
        "\n\nB. Editorial change log\n\nKoi meaningful tabdeeli nahin."
        "\n\nC. Fidelity report\n\nMeaning preserve hua."
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ["adapt_chapter", "analyze", "discuss"])
async def test_gateway_uses_exact_assembled_system_prompt_for_every_mode(monkeypatch, mode):
    session = GatewaySession()
    snapshot = prompt_snapshot()
    calls = []

    async def assembled(_session):
        return snapshot

    async def provider(_model, *, system_prompt, user_message, parameters):
        calls.append((system_prompt, user_message, parameters))
        return LLMResult(text=valid_output() if mode == "adapt_chapter" else "answer", model="test/model", raw_response={"finish_reason": "stop"})

    monkeypatch.setattr(ai_gateway, "buildSystemPrompt", assembled)
    monkeypatch.setattr(ai_gateway, "_call_provider", provider)
    request = AIRunRequest(mode=mode, source_text="Source text with enough words for validation." if mode == "adapt_chapter" else None, request="owner request")
    await runAI(session, request, model_config_id=session.model.id)
    assert calls and all(call[0] == snapshot.text for call in calls)
    saved = next(iter(session.rows.values()))
    assert saved.assembled_prompt_text == snapshot.text
    assert saved.model == session.model.litellm_model


@pytest.mark.asyncio
async def test_provider_failure_is_not_masked_after_rollback(monkeypatch):
    session = GatewaySession()

    async def assembled(_session):
        return prompt_snapshot()

    async def provider(_model, *, system_prompt, user_message, parameters):
        raise ProviderError("Original provider failure")

    monkeypatch.setattr(ai_gateway, "buildSystemPrompt", assembled)
    monkeypatch.setattr(ai_gateway, "_call_provider", provider)
    with pytest.raises(ProviderError, match="Original provider failure"):
        await runAI(
            session,
            AIRunRequest(mode="discuss", request="question"),
            model_config_id=session.model.id,
        )
    assert session.get_ids
    failed = session.rows[session.get_ids[-1]]
    assert failed.status == "failed"
    assert "greenlet_spawn" not in failed.validation_json["error"]
    assert failed.validation_json["error"] == "The model provider could not complete the request. Check its configuration and try again."


@pytest.mark.asyncio
async def test_continuation_and_retry_keep_the_starting_prompt(monkeypatch):
    session = GatewaySession()
    snapshot = prompt_snapshot(BASE.read_text(encoding="utf-8") + "\n\n--- OWNER ADDENDUM (version 2) ---\nSTARTING PROMPT")
    responses = [
        LLMResult(text="partial", model="test/model", raw_response={"finish_reason": "length"}),
        LLMResult(text=" output", model="test/model", raw_response={"finish_reason": "stop"}),
        LLMResult(text=valid_output(), model="test/model", raw_response={"finish_reason": "stop"}),
    ]
    systems = []

    async def assembled(_session):
        return snapshot

    async def provider(_model, *, system_prompt, user_message, parameters):
        systems.append(system_prompt)
        return responses.pop(0)

    monkeypatch.setattr(ai_gateway, "buildSystemPrompt", assembled)
    monkeypatch.setattr(ai_gateway, "_call_provider", provider)
    result = await runAI(session, AIRunRequest(mode="adapt_chapter", source_text="A source chapter with enough details.", request="owner request"))
    assert result.status == "completed"
    assert systems == [snapshot.text, snapshot.text, snapshot.text]


@pytest.mark.asyncio
async def test_in_flight_run_never_reloads_prompt(monkeypatch):
    session = GatewaySession()
    calls = 0
    snapshot = prompt_snapshot(BASE.read_text(encoding="utf-8") + "\n\n--- OWNER ADDENDUM (version 3) ---\nVERSION AT START")

    async def assembled(_session):
        nonlocal calls
        calls += 1
        return snapshot

    async def provider(_model, *, system_prompt, user_message, parameters):
        assert system_prompt == snapshot.text
        return LLMResult(text="answer", model="test/model", raw_response={"finish_reason": "stop"})

    monkeypatch.setattr(ai_gateway, "buildSystemPrompt", assembled)
    monkeypatch.setattr(ai_gateway, "_call_provider", provider)
    await runAI(session, AIRunRequest(mode="discuss", request="question"))
    assert calls == 1


@pytest.mark.asyncio
async def test_rerun_uses_verified_stored_prompt_input_model_and_parameters(monkeypatch):
    session = GatewaySession()
    stored_prompt = BASE.read_text(encoding="utf-8") + "\n\n--- OWNER ADDENDUM (version 4) ---\nSTORED VERSION"
    stored_input = build_task_envelope(AIRunRequest(mode="discuss", chapter_number=7, request="original question"))
    source = AIRun(
        mode="discuss", chapter_number=7, model="test/model",
        params_json={"temperature": 0.1, "max_tokens": 1000, "num_retries": 0},
        base_version=1, base_sha256=BASE_SEED_SHA256, addendum_version=4,
        addendum_sha256=hashlib.sha256(b"STORED VERSION").hexdigest(),
        assembled_prompt_sha256=hashlib.sha256(stored_prompt.encode()).hexdigest(),
        assembled_prompt_text=stored_prompt, input_text=stored_input,
        validation_json={}, status="completed",
    )
    session.add(source)
    outbound = []

    async def assembled(_session):
        return prompt_snapshot()

    async def provider(_model, *, system_prompt, user_message, parameters):
        outbound.append((system_prompt, user_message, parameters))
        return LLMResult(text="reproduced answer", model="test/model", raw_response={"finish_reason": "stop"})

    monkeypatch.setattr(ai_gateway, "buildSystemPrompt", assembled)
    monkeypatch.setattr(ai_gateway, "_call_provider", provider)
    execution = await runAI(session, parse_task_envelope(source.input_text), replay=source)
    assert outbound == [(stored_prompt, stored_input, source.params_json)]
    assert execution.run_id != source.id
    assert session.rows[execution.run_id].assembled_prompt_text == stored_prompt


class StalePublishSession:
    def __init__(self, active):
        self.active = active
        self.rolled_back = False

    async def execute(self, _statement):
        return ScalarResult(self.active)

    async def rollback(self):
        self.rolled_back = True


@pytest.mark.asyncio
async def test_stale_publish_returns_409_without_merging():
    session = StalePublishSession(addendum("newer", version=3))
    with pytest.raises(HTTPException) as error:
        await publish_addendum(session, content="mine", note="", expected_active_version=2)
    assert error.value.status_code == 409
    assert session.rolled_back
    assert session.active.content == "newer"


def test_only_run_ai_calls_provider_and_no_literal_system_messages():
    provider_sites = []
    literal_sites = []
    for path in Path("app").rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        if "acompletion(" in text:
            provider_sites.append(str(path))
        if path.name != "ai_gateway.py" and '"role": "system"' in text:
            literal_sites.append(str(path))
    assert provider_sites == ["app/services/ai_gateway.py"]
    assert literal_sites == []
