from __future__ import annotations

import math
import re
from typing import Any

from app.core.config import get_settings
from app.core.exceptions import ProviderError

MAX_ATTEMPT_SECONDS = 380.0
ALLOWED_PARAMETERS = {
    "temperature", "top_p", "max_tokens", "max_completion_tokens", "seed", "frequency_penalty",
    "presence_penalty", "stop", "response_format", "reasoning_effort", "timeout", "free_tier",
}


def safe_provider_message(exc: BaseException) -> str:
    """Provider exceptions can contain authorization headers, URLs and prompt text."""
    if isinstance(exc, ProviderError):
        return str(exc)
    status = getattr(exc, "status_code", None)
    if isinstance(exc, TimeoutError) or "timeout" in type(exc).__name__.lower():
        return "The model provider timed out. Retry or select another model."
    if status in (401, 403):
        return "The model provider rejected the configured credentials or permissions."
    if status == 429:
        return "The model provider rate limit or quota was reached. Retry later."
    return "The model provider could not complete the request. Check its configuration and try again."


SECRET_PATTERN = re.compile(r"(?i)bearer\s+\S+|\b(?:sk-|AIza)[\w*-]+|https?://\S+|\b(?:api[_-]?key|token)=\S+")


def detailed_provider_message(exc: BaseException, model: str, seconds: float, limit: float | None) -> str:
    """Owner-facing diagnosis with credentials and URLs removed."""
    detail = SECRET_PATTERN.sub("[redacted]", " ".join(str(exc).split()))[:400]
    status = getattr(exc, "status_code", None)
    return (
        f"{safe_provider_message(exc)} "
        f"[model={model} | error={type(exc).__name__} | http={status or 'none'} | "
        f"failed after {seconds:.1f}s | per-call limit {limit or 'none'}s] "
        f"Provider detail: {detail or 'none returned'}"
    )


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
    if (model_name or "").startswith("openai/gpt-") and "max_tokens" in configured:
        configured["max_completion_tokens"] = configured.pop("max_tokens")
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
