from __future__ import annotations

from decimal import Decimal
import asyncio
import math
from time import perf_counter
from typing import Any

from litellm import acompletion, completion_cost

from app.core.config import get_settings
from app.core.exceptions import ProviderError
from app.db.models import ModelConfig
from app.domain.schemas import LLMResult
from app.services.model_registry import resolve_credentials

MAX_ATTEMPT_SECONDS = 75.0
ALLOWED_PARAMETERS = {
    "temperature", "top_p", "max_tokens", "max_completion_tokens", "seed", "frequency_penalty",
    "presence_penalty", "stop", "response_format", "reasoning_effort", "timeout", "free_tier",
}


def safe_provider_message(exc: BaseException) -> str:
    """Provider exceptions can contain authorization headers, URLs and prompt text."""
    status = getattr(exc, "status_code", None)
    if isinstance(exc, TimeoutError) or "timeout" in type(exc).__name__.lower():
        return "The model provider timed out. Retry or select another model."
    if status in (401, 403):
        return "The model provider rejected the configured credentials or permissions."
    if status == 429:
        return "The model provider rate limit or quota was reached. Retry later."
    return "The model provider could not complete the request. Check its configuration and try again."


def generation_parameters(parameters: dict[str, Any] | None, model_name: str | None = None) -> dict[str, Any]:
    settings = get_settings()
    configured = {key: value for key, value in (parameters or {}).items() if value is not None}
    if configured.keys() - ALLOWED_PARAMETERS:
        raise ValueError("Model parameters contain unsupported settings")
    free_tier = configured.pop("free_tier", False)
    if getattr(settings, "free_only_mode", True) and free_tier is not True:
        raise ValueError("Free-only mode requires a model explicitly marked as using a free tier")
    timeout = float(configured.pop("timeout", MAX_ATTEMPT_SECONDS))
    if not math.isfinite(timeout) or timeout <= 0:
        raise ValueError("Model timeout must be positive and finite")
    configured["timeout"] = min(timeout, MAX_ATTEMPT_SECONDS)
    output_cap = min(8192, max(1, getattr(settings, "max_output_tokens", 5000)))
    for field in ("max_tokens", "max_completion_tokens"):
        if field in configured:
            limit = configured[field]
            if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= output_cap:
                raise ValueError("Output token limit exceeds the configured maximum")
    if "max_tokens" not in configured and "max_completion_tokens" not in configured:
        # Current OpenAI reasoning models reject the legacy max_tokens field.
        # Other LiteLLM providers continue to use the portable max_tokens name.
        token_field = "max_completion_tokens" if (model_name or "").startswith("openai/gpt-") else "max_tokens"
        configured[token_field] = output_cap
    # Retried calls have an explicit, persisted attempt in the orchestration layer.
    configured["num_retries"] = 0
    return configured


def _value(item: Any, name: str, default: Any = None) -> Any:
    if isinstance(item, dict):
        return item.get(name, default)
    return getattr(item, name, default)


class LLMGateway:
    async def generate(self, model: ModelConfig, messages: list[dict[str, str]]) -> LLMResult:
        if not getattr(model, "enabled", True):
            raise ValueError("Model is disabled")
        api_key, api_base = resolve_credentials(model)
        parameters = generation_parameters(model.parameters, model.litellm_model)
        try:
            async with asyncio.timeout(parameters["timeout"]):
                response = await acompletion(
                    model=model.litellm_model,
                    messages=messages,
                    api_key=api_key,
                    api_base=api_base,
                    **parameters,
                )
        except Exception as exc:
            raise ProviderError(safe_provider_message(exc)) from exc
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

    async def test_connection(self, model: ModelConfig) -> dict[str, Any]:
        started = perf_counter()
        try:
            await self.generate(model, [{"role": "user", "content": "Reply with OK."}])
            return {"available": True, "latency_ms": int((perf_counter() - started) * 1000), "error": None}
        except Exception as exc:
            return {"available": False, "latency_ms": int((perf_counter() - started) * 1000), "error": safe_provider_message(exc)}


gateway = LLMGateway()
