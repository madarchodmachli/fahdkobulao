from __future__ import annotations

import hashlib
import logging
import re
from time import perf_counter
from dataclasses import dataclass
from decimal import Decimal
from typing import Any
from uuid import UUID

from litellm import acompletion, completion_cost
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import PromptGovernanceError, ProviderError
from app.db.models import AIRun, ModelConfig
from app.domain.schemas import AIRunExecution, AIRunRequest, LLMResult, UsageMetrics
from app.services.ai_config import MAX_CONTINUATIONS, PINNED_MODEL_CONFIG_KEY, TRUNCATION_FINISH_REASONS
from app.services.llm_gateway import detailed_provider_message, generation_parameters, safe_provider_message
from app.services.model_registry import resolve_credentials
from app.services.output_validation import retry_failure_block, validate_adapt_chapter
from app.services.system_prompt import buildSystemPrompt

logger = logging.getLogger(__name__)
ENVELOPE_FIELD = re.compile(r"(?ms)^\[([A-Z_]+)\]\n(.*?)\n\[/\1\](?:\n\n|\Z)")


@dataclass(frozen=True)
class ProviderModelSnapshot:
    display_name: str
    litellm_model: str
    api_key_env: str
    api_base_env: str | None


def _value(item: Any, name: str, default: Any = None) -> Any:
    if isinstance(item, dict):
        return item.get(name, default)
    return getattr(item, name, default)


def build_task_envelope(request: AIRunRequest) -> str:
    if request.mode == "adapt_chapter" and not (request.source_text and request.source_text.strip()):
        raise PromptGovernanceError("adapt_chapter requires non-empty source_text; no model call was made")
    fields: list[tuple[str, str]] = [("MODE", request.mode)]
    if request.chapter_number is not None:
        fields.append(("CHAPTER_NUMBER", str(request.chapter_number)))
    if request.source_text is not None:
        fields.append(("SOURCE", request.source_text))
    if request.draft_text is not None:
        fields.append(("DRAFT", request.draft_text))
    if request.request is not None:
        fields.append(("REQUEST", request.request))
    return "\n\n".join(f"[{name}]\n{value}\n[/{name}]" for name, value in fields)


def parse_task_envelope(text: str) -> AIRunRequest:
    fields = {match.group(1): match.group(2) for match in ENVELOPE_FIELD.finditer(text)}
    mode = fields.get("MODE")
    if mode not in {"adapt_chapter", "analyze", "discuss"}:
        raise PromptGovernanceError("Stored AI run has an invalid task envelope")
    chapter = fields.get("CHAPTER_NUMBER")
    try:
        chapter_number = int(chapter) if chapter is not None else None
    except ValueError as exc:
        raise PromptGovernanceError("Stored AI run has an invalid chapter number") from exc
    return AIRunRequest(
        mode=mode,
        chapter_number=chapter_number,
        source_text=fields.get("SOURCE"),
        draft_text=fields.get("DRAFT"),
        request=fields.get("REQUEST"),
    )


def _stitch(existing: str, continuation: str) -> str:
    if not existing:
        return continuation
    if not continuation:
        return existing
    max_overlap = min(len(existing), len(continuation), 8000)
    for size in range(max_overlap, 39, -1):
        if existing[-size:].strip() == continuation[:size].strip():
            return existing + continuation[size:]
    return existing + continuation


async def _call_provider(
    model: ProviderModelSnapshot,
    *,
    system_prompt: str,
    user_message: str,
    parameters: dict[str, Any],
) -> LLMResult:
    api_key, api_base = resolve_credentials(model)
    started = perf_counter()
    try:
        response = await acompletion(
            model=model.litellm_model,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_message},
            ],
            api_key=api_key,
            api_base=api_base,
            **parameters,
        )
    except Exception as exc:
        message = detailed_provider_message(exc, model.litellm_model, perf_counter() - started, parameters.get("timeout"))
        logger.error("Provider call failed: %s", message)
        raise ProviderError(message) from exc
    choices = _value(response, "choices", [])
    if not choices:
        raise ProviderError("Provider response did not contain a completion")
    message = _value(choices[0], "message", {})
    text = _value(message, "content", "") or ""
    if not isinstance(text, str):
        raise ProviderError("The model provider returned an unsupported completion format")
    usage = _value(response, "usage", {}) or {}
    hidden = _value(response, "_hidden_params", {}) or {}
    cost = hidden.get("response_cost") if isinstance(hidden, dict) else None
    if cost is None:
        try:
            cost = completion_cost(completion_response=response, model=model.litellm_model)
        except Exception:
            cost = None
    try:
        cost_decimal = Decimal(str(cost)) if cost is not None else None
        if cost_decimal is not None and (not cost_decimal.is_finite() or cost_decimal < 0):
            cost_decimal = None
    except (ArithmeticError, ValueError):
        cost_decimal = None
    return LLMResult(
        text=text,
        model=_value(response, "model", model.litellm_model),
        input_tokens=_value(usage, "prompt_tokens"),
        output_tokens=_value(usage, "completion_tokens"),
        total_tokens=_value(usage, "total_tokens"),
        estimated_cost_usd=cost_decimal,
        raw_response={"finish_reason": _value(choices[0], "finish_reason")},
    )


def _sum_usage(results: list[LLMResult]) -> UsageMetrics:
    def total(name: str):
        values = [getattr(item, name) for item in results]
        return sum(values) if values and all(value is not None for value in values) else None
    return UsageMetrics(
        input_tokens=total("input_tokens"),
        output_tokens=total("output_tokens"),
        total_tokens=total("total_tokens"),
        estimated_cost_usd=total("estimated_cost_usd"),
    )


async def _complete(
    model: ModelConfig,
    request: AIRunRequest,
    *,
    system_prompt: str,
    parameters: dict[str, Any],
    initial_user_message: str | None = None,
) -> tuple[str, str | None, list[LLMResult]]:
    assembled = ""
    results: list[LLMResult] = []
    current = request
    for attempt in range(MAX_CONTINUATIONS + 1):
        result = await _call_provider(
            model,
            system_prompt=system_prompt,
            user_message=initial_user_message if attempt == 0 and initial_user_message is not None else build_task_envelope(current),
            parameters=parameters,
        )
        results.append(result)
        assembled = _stitch(assembled, result.text)
        finish_reason = (result.raw_response or {}).get("finish_reason")
        if finish_reason not in TRUNCATION_FINISH_REASONS:
            return assembled, finish_reason, results
        current = request.model_copy(update={"draft_text": assembled})
    return assembled, "continuation_limit", results


async def runAI(
    session: AsyncSession,
    request: AIRunRequest,
    *,
    model_config_id: UUID | None = None,
    replay: AIRun | None = None,
) -> AIRunExecution:
    input_text = replay.input_text if replay is not None else build_task_envelope(request)
    current_prompt = await buildSystemPrompt(session)
    if replay is not None:
        if hashlib.sha256(replay.assembled_prompt_text.encode("utf-8")).hexdigest() != replay.assembled_prompt_sha256:
            raise PromptGovernanceError("Stored AI run prompt hash verification failed")
        prompt = current_prompt.model_copy(update={
            "text": replay.assembled_prompt_text,
            "baseVersion": replay.base_version,
            "baseSha256": replay.base_sha256,
            "addendumVersion": replay.addendum_version,
            "addendumSha256": replay.addendum_sha256,
            "assembledSha256": replay.assembled_prompt_sha256,
        })
    else:
        prompt = current_prompt
    model_filters = [
        ModelConfig.enabled.is_(True),
        ModelConfig.available.is_(True),
    ]
    if replay is None:
        if model_config_id is None:
            model_filters.append(ModelConfig.config_key == PINNED_MODEL_CONFIG_KEY)
        else:
            model_filters.append(ModelConfig.id == model_config_id)
    else:
        model_filters.append(ModelConfig.litellm_model == replay.model)
    model = (await session.execute(select(ModelConfig).where(*model_filters))).scalar_one_or_none()
    if model is None:
        raise ProviderError("The selected AI model is unavailable")
    parameters = dict(replay.params_json) if replay is not None else generation_parameters(model.parameters, model.litellm_model)
    provider_model = ProviderModelSnapshot(
        display_name=getattr(model, "display_name", model.litellm_model),
        litellm_model=model.litellm_model,
        api_key_env=getattr(model, "api_key_env", ""),
        api_base_env=getattr(model, "api_base_env", None),
    )
    row = AIRun(
        mode=request.mode,
        chapter_number=request.chapter_number,
        model=model.litellm_model,
        params_json=parameters,
        base_version=prompt.baseVersion,
        base_sha256=prompt.baseSha256,
        addendum_version=prompt.addendumVersion,
        addendum_sha256=prompt.addendumSha256,
        assembled_prompt_sha256=prompt.assembledSha256,
        assembled_prompt_text=prompt.text,
        input_text=input_text,
        validation_json={},
        status="started",
    )
    session.add(row)
    await session.commit()
    await session.refresh(row)
    row_id = row.id
    all_results: list[LLMResult] = []
    try:
        output, finish_reason, results = await _complete(
            provider_model,
            request,
            system_prompt=prompt.text,
            parameters=parameters,
            initial_user_message=input_text,
        )
        all_results.extend(results)
        if finish_reason == "continuation_limit":
            row.output_text = output
            row.finish_reason = finish_reason
            row.status = "incomplete"
            row.validation_json = {"error": "Output remained truncated after automatic continuations"}
            await session.commit()
            return AIRunExecution(
                run_id=row.id,
                text=output,
                status=row.status,
                finish_reason=finish_reason,
                validation=row.validation_json,
                usage=_sum_usage(all_results),
            )

        validation: dict[str, Any] = {"passed": True, "hard_failures": [], "warnings": []}
        attempts = [output]
        if request.mode == "adapt_chapter":
            validation = validate_adapt_chapter(output, request.source_text or "", prompt.text)
            if validation["hard_failures"]:
                retry_request = request.model_copy(update={
                    "request": "\n\n".join(filter(None, [
                        request.request,
                        retry_failure_block(validation),
                    ])),
                })
                retry_output, retry_finish, retry_results = await _complete(
                    provider_model,
                    retry_request,
                    system_prompt=prompt.text,
                    parameters=parameters,
                )
                all_results.extend(retry_results)
                attempts.append(retry_output)
                output = retry_output
                finish_reason = retry_finish
                validation = validate_adapt_chapter(output, request.source_text or "", prompt.text)
        validation["attempt_outputs"] = attempts
        row.output_text = output
        row.finish_reason = finish_reason
        row.validation_json = validation
        row.status = "completed" if validation.get("passed", False) else "failed"
        await session.commit()
        return AIRunExecution(
            run_id=row.id,
            text=output,
            status=row.status,
            finish_reason=finish_reason,
            validation=validation,
            usage=_sum_usage(all_results),
        )
    except Exception as exc:
        await session.rollback()
        row = await session.get(AIRun, row_id)
        if row is not None:
            row.status = "failed"
            row.validation_json = {
                "error": safe_provider_message(exc) if isinstance(exc, ProviderError) else str(exc),
            }
            await session.commit()
        logger.exception("AI run failed", extra={"ai_run_id": str(row.id) if row else None})
        raise
