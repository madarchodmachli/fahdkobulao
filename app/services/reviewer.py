from __future__ import annotations

import re
from dataclasses import dataclass

import orjson
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import AppSetting, ModelConfig
from app.domain.schemas import ContextPack, GeneratedAdaptation, LLMResult, ValidationResult
from app.services.llm_gateway import gateway, safe_provider_message
from app.services.prompt_builder import prompt

JSON_FENCE = re.compile(r"^\s*```(?:json)?\s*(.*?)\s*```\s*$", re.I | re.S)


@dataclass
class ReviewOutcome:
    validation: ValidationResult | None
    usage: LLMResult | None


def parse_integrity_review(candidate: str) -> ValidationResult:
    cleaned = candidate.strip()
    match = JSON_FENCE.match(cleaned)
    if match:
        cleaned = match.group(1).strip()
    try:
        payload = orjson.loads(cleaned)
    except orjson.JSONDecodeError:
        return ValidationResult(passed=False, details={"error": "Reviewer returned invalid JSON"})
    required_lists = ("omissions", "unsupported_additions", "meaning_changes")
    if not isinstance(payload, dict) or type(payload.get("passed")) is not bool:
        return ValidationResult(
            passed=False,
            details={"error": "Reviewer response is missing a boolean passed field"},
        )
    if any(
        not isinstance(payload.get(name), list)
        or any(not isinstance(item, str) for item in payload[name])
        for name in required_lists
    ):
        return ValidationResult(
            passed=False,
            details={"error": "Reviewer issue fields must be lists of strings"},
        )
    issues = sum((payload.get(name, []) for name in required_lists), [])
    passed = payload["passed"] and not issues
    return ValidationResult(passed=passed, details={**payload, "passed": passed})


async def _review(
    session: AsyncSession,
    *,
    task: str,
    source_material: str,
    candidate: str,
) -> ReviewOutcome:
    setting = await session.get(AppSetting, "reviewer_enabled")
    if setting is None or setting.value is not True:
        return ReviewOutcome(validation=None, usage=None)
    reviewer = (await session.execute(select(ModelConfig).where(
        ModelConfig.role == "reviewer",
        ModelConfig.enabled.is_(True),
        ModelConfig.available.is_(True),
    ).order_by(ModelConfig.priority).limit(1))).scalar_one_or_none()
    if reviewer is None:
        return ReviewOutcome(
            validation=ValidationResult(
                passed=False,
                details={"error": "Integrity reviewer is enabled but unavailable"},
            ),
            usage=None,
        )
    message = prompt("roman_urdu_review.txt").format(
        task=task,
        source_material=source_material,
        candidate=candidate,
    )
    try:
        result = await gateway.generate(reviewer, [
            {
                "role": "system",
                "content": "You are a strict bilingual source-integrity auditor. Return JSON only.",
            },
            {"role": "user", "content": message},
        ])
    except Exception as exc:
        return ReviewOutcome(
            validation=ValidationResult(
                passed=False,
                details={"error": safe_provider_message(exc)},
            ),
            usage=None,
        )
    return ReviewOutcome(validation=parse_integrity_review(result.text), usage=result)


async def review_adaptation(
    session: AsyncSession,
    context: ContextPack,
    generated: GeneratedAdaptation,
) -> ReviewOutcome:
    required = [item for item in context.source_passages if item.is_target] or context.source_passages
    source = "\n\n".join(f"[CHUNK {item.chunk_id}]\n{item.text}" for item in required)
    return await _review(
        session,
        task="Check this Roman Urdu adaptation for material source loss, unsupported claims, or meaning changes.",
        source_material=source,
        candidate=generated.markdown(),
    )


async def review_translation(
    session: AsyncSession,
    *,
    chunk_id: str,
    source: str,
    translated: str,
) -> ReviewOutcome:
    return await _review(
        session,
        task=(
            f"Check literal translation segment {chunk_id}. Every source claim, example, qualification, "
            "name, number, repetition, and paragraph must be preserved in Roman Urdu."
        ),
        source_material=source,
        candidate=translated,
    )
