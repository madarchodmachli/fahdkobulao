from __future__ import annotations

from types import SimpleNamespace
from uuid import uuid4
from decimal import Decimal
import asyncio
import json

import pytest

from app.core.exceptions import ProviderError
from app.domain.schemas import AdaptationRequest, LLMResult, RunResult, ValidationResult
from app.services.generation import generate_validated_candidate, parse_generated_adaptation, run_adaptation
from app.services.llm_gateway import LLMGateway, generation_parameters
from app.services.reviewer import ReviewOutcome


def roman_candidate(chunk_id: str) -> str:
    return (
        '{"title":"Saaf Rishta","paragraphs":['
        f'{{"text":"Aap ka rishta bharosa aur wazahat se behtar ho sakta hai.","source_chunk_ids":["{chunk_id}"],"transformation_type":"direct_adaptation"}}]}}'
    )


class FakeGateway:
    def __init__(self, responses: list[str]):
        self.responses = list(responses)
        self.calls = 0

    async def generate(self, _model, _messages):
        self.calls += 1
        return LLMResult(text=self.responses.pop(0), model="fake")


def request() -> AdaptationRequest:
    return AdaptationRequest(
        target_mode="section", section_id="foreword", profile_id="NEUTRAL_ROMAN_URDU", model_config_id=uuid4()
    )


def test_structured_generation_parser_removes_one_fence(context) -> None:
    parsed = parse_generated_adaptation(f"```json\n{roman_candidate(context.source_passages[0].chunk_id)}\n```")
    assert parsed.title == "Saaf Rishta"


@pytest.mark.asyncio
async def test_format_repair_runs_once(context) -> None:
    fake = FakeGateway(["not json", roman_candidate(context.source_passages[0].chunk_id)])
    result = await generate_validated_candidate(SimpleNamespace(), request(), context, fake)
    assert result.format_repair_attempted is True
    assert fake.calls == 2


@pytest.mark.asyncio
async def test_language_repair_runs_once(context) -> None:
    chunk_id = context.source_passages[0].chunk_id
    english = '{"title":"Relationship Advice","paragraphs":[{"text":"this entire paragraph uses common english words and provides relationship advice for readers","source_chunk_ids":["' + chunk_id + '"],"transformation_type":"direct_adaptation"}]}'
    fake = FakeGateway([english, roman_candidate(chunk_id)])
    result = await generate_validated_candidate(SimpleNamespace(), request(), context, fake)
    assert result.language_repair_attempted is True
    assert fake.calls == 2
    assert result.validation.passed


def test_failed_validation_is_not_exportable() -> None:
    result = RunResult(run_id=uuid4(), status="validation_failed", exportable=False)
    assert result.exportable is False
    assert result.output_markdown is None


@pytest.mark.asyncio
async def test_provider_exception_is_typed(monkeypatch) -> None:
    async def fail(**_kwargs):
        raise RuntimeError("Authorization: Bearer top-secret-key https://private.example/prompt")
    monkeypatch.setattr("app.services.llm_gateway.acompletion", fail)
    model = SimpleNamespace(
        litellm_model="fake/model", parameters={"free_tier": True}, api_key_env="TEST_FAKE_KEY", api_base_env=None, display_name="Fake"
    )
    monkeypatch.setenv("TEST_FAKE_KEY", "secret")
    with pytest.raises(ProviderError) as error:
        await LLMGateway().generate(model, [{"role": "user", "content": "test"}])
    assert "top-secret" not in str(error.value)
    assert "private.example" not in str(error.value)


@pytest.mark.asyncio
async def test_language_repair_cannot_change_provenance(context) -> None:
    chunk_id = context.source_passages[0].chunk_id
    original = json.loads(roman_candidate(chunk_id))
    original["paragraphs"][0]["text"] = "यह पाठ"
    repaired = json.loads(roman_candidate(chunk_id))
    repaired["paragraphs"][0]["transformation_type"] = "localization_addition"
    execution = await generate_validated_candidate(SimpleNamespace(), request(), context, FakeGateway([json.dumps(original), json.dumps(repaired)]))
    assert not execution.validation.passed
    assert "provenance" in str(execution.validation.structure_check.details)


@pytest.mark.asyncio
async def test_bad_repair_json_is_a_validation_failure(context) -> None:
    execution = await generate_validated_candidate(SimpleNamespace(), request(), context, FakeGateway(["bad initial", "bad repair"]))
    assert execution.generated is None
    assert not execution.validation.passed
    assert execution.initial_candidate == "bad initial"
    assert execution.final_candidate == "bad repair"
    assert len(execution.attempts) == 2


@pytest.mark.parametrize("name", ["model", "messages", "api_key", "api_base", "base_url", "extra_headers", "tools", "num_retries", "fallbacks"])
def test_parameters_cannot_override_routing_or_credentials(name) -> None:
    with pytest.raises(ValueError, match="unsupported"):
        generation_parameters({"free_tier": True, name: "override"})


def test_free_only_mode_rejects_unconfirmed_model() -> None:
    with pytest.raises(ValueError, match="free tier"):
        generation_parameters({})


def test_parameters_bound_time_and_output() -> None:
    parameters = generation_parameters({"free_tier": True, "timeout": 180})
    assert parameters["timeout"] == 75
    assert parameters["num_retries"] == 0
    assert parameters["max_tokens"] <= 5000
    assert "free_tier" not in parameters


def test_openai_reasoning_models_use_max_completion_tokens() -> None:
    parameters = generation_parameters({"free_tier": True}, "openai/gpt-6.1-terra")
    assert parameters["max_completion_tokens"] == 5000
    assert "max_tokens" not in parameters


@pytest.mark.asyncio
async def test_successful_run_retrievable_with_provenance_and_usage(memory_database, context, monkeypatch) -> None:
    req = memory_database.request()
    candidate = roman_candidate(context.source_passages[0].chunk_id)
    async def generate(_model, _messages):
        return LLMResult(text=candidate, model="fake", input_tokens=100, output_tokens=50, total_tokens=150, estimated_cost_usd=Decimal("0.001"))
    monkeypatch.setattr("app.services.generation.gateway.generate", generate)
    result = await run_adaptation(memory_database.session(), req, fixed_context=context)
    assert result.status == "completed"
    assert result.exportable
    assert result.usage.total_tokens == 150
    assert result.usage.estimated_cost_usd == Decimal("0.001")
    assert result.provenance[0].source_chunk_ids == [context.source_passages[0].chunk_id]
    saved = memory_database.saved_runs[result.run_id]
    assert saved["status"] == "completed"
    assert saved["output_text"] == result.output_markdown
    assert saved["metadata_json"]["attempts"][0]["candidate"] == candidate


@pytest.mark.asyncio
async def test_integrity_failure_is_repaired_and_rechecked(memory_database, context, monkeypatch) -> None:
    chunk_id = context.source_passages[0].chunk_id
    initial = roman_candidate(chunk_id)
    repaired = initial.replace(
        "Aap ka rishta bharosa aur wazahat se behtar ho sakta hai.",
        "Asal source ka har daawa aur misaal apni jagah mehfooz rakhi gayi hai.",
    )
    candidates = iter([initial, repaired])
    reviews = iter([
        ValidationResult(passed=False, details={
            "passed": False,
            "omissions": ["A material source fact is missing"],
            "unsupported_additions": [],
            "meaning_changes": [],
        }),
        ValidationResult(passed=True, details={
            "passed": True,
            "omissions": [],
            "unsupported_additions": [],
            "meaning_changes": [],
        }),
    ])

    async def generate(_model, _messages):
        return LLMResult(text=next(candidates), model="fake", input_tokens=100, output_tokens=50, total_tokens=150)

    async def review(_session, _context, _generated):
        return ReviewOutcome(validation=next(reviews), usage=LLMResult(text="{}", model="reviewer", total_tokens=20))

    monkeypatch.setattr("app.services.generation.gateway.generate", generate)
    monkeypatch.setattr("app.services.generation.review_adaptation", review)
    result = await run_adaptation(memory_database.session(), memory_database.request(), fixed_context=context)
    assert result.status == "completed"
    assert "Asal source" in result.output_markdown
    assert [item["kind"] for item in result.metadata["attempts"]] == [
        "generation", "integrity_review", "integrity_repair", "integrity_recheck",
    ]


@pytest.mark.asyncio
async def test_repair_provider_failure_keeps_initial_candidate_and_known_cost(memory_database, context, monkeypatch) -> None:
    calls = 0
    async def generate(_model, _messages):
        nonlocal calls
        calls += 1
        if calls == 2:
            raise ProviderError("Authorization: Bearer secret-provider-token")
        return LLMResult(text="bad initial", model="fake", input_tokens=100, output_tokens=20, total_tokens=120, estimated_cost_usd=Decimal("0.002"))
    monkeypatch.setattr("app.services.generation.gateway.generate", generate)
    result = await run_adaptation(memory_database.session(), memory_database.request(), fixed_context=context)
    assert result.status == "provider_failed"
    assert not result.exportable
    assert result.candidate_output == "bad initial"
    assert result.usage.estimated_cost_usd is None
    saved = memory_database.saved_runs[result.run_id]
    assert saved["format_repair_attempted"]
    assert saved["metadata_json"]["known_usage"]["estimated_cost_usd"] == "0.002"
    assert saved["metadata_json"]["usage_complete"]["estimated_cost_usd"] is False
    assert len(saved["metadata_json"]["attempts"]) == 2
    assert "secret-provider-token" not in str(saved)


@pytest.mark.asyncio
async def test_invalid_json_repair_persists_every_attempt_and_full_usage(memory_database, context, monkeypatch) -> None:
    candidates = iter(["bad initial", "bad repair"])
    async def generate(_model, _messages):
        return LLMResult(text=next(candidates), model="fake", input_tokens=100, output_tokens=20, total_tokens=120, estimated_cost_usd=Decimal("0.002"))
    monkeypatch.setattr("app.services.generation.gateway.generate", generate)
    result = await run_adaptation(memory_database.session(), memory_database.request(), fixed_context=context)
    assert result.status == "validation_failed"
    assert not result.exportable
    assert result.candidate_output == "bad repair"
    assert result.usage.total_tokens == 240
    assert result.usage.estimated_cost_usd == Decimal("0.004")
    saved = memory_database.saved_runs[result.run_id]
    assert saved["structure_check_passed"] is False
    assert [attempt["candidate"] for attempt in saved["metadata_json"]["attempts"]] == ["bad initial", "bad repair"]


@pytest.mark.asyncio
async def test_request_deadline_persists_timeout(memory_database, context, monkeypatch) -> None:
    async def generate(_model, _messages):
        await asyncio.Event().wait()
    monkeypatch.setattr("app.services.generation.gateway.generate", generate)
    monkeypatch.setattr("app.services.generation.REQUEST_TIMEOUT_SECONDS", 0.02)
    result = await run_adaptation(memory_database.session(), memory_database.request(), fixed_context=context)
    assert result.status == "provider_failed"
    assert result.error["type"] == "request_timeout"
    assert result.usage.estimated_cost_usd is None
    assert memory_database.saved_runs[result.run_id]["metadata_json"]["attempts"][0]["status"] == "interrupted"


@pytest.mark.integration
@pytest.mark.asyncio
async def test_optional_provider_call_is_skipped_without_credentials() -> None:
    pytest.skip("Set provider credentials and replace this marker with an environment-specific integration test")
