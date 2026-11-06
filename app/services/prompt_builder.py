from __future__ import annotations

import json
from pathlib import Path

from app.domain.schemas import AdaptationRequest, ContextPack, GeneratedAdaptation, ValidationBundle
from app.services.author_persona import compose_author_system

PROMPT_ROOT = Path(__file__).resolve().parents[1] / "prompts"


def prompt(name: str) -> str:
    return (PROMPT_ROOT / name).read_text(encoding="utf-8")


def render_passages(context: ContextPack) -> str:
    rendered: list[str] = []
    for passage in context.source_passages:
        rendered.append(
            "\n".join(
                [
                    f"[CHUNK ID: {passage.chunk_id}]",
                    f"[SECTION: {passage.section_title}]",
                    f"[POSITION: {passage.section_order}.{passage.chunk_index}]",
                    f"[TARGET: {str(passage.is_target).lower()}]",
                    f"[PAGE RANGE: {passage.page_start}-{passage.page_end}]",
                    "<TEXT>", passage.text, "[/TEXT]",
                ]
            )
        )
    return "\n\n".join(rendered)


def build_adaptation_messages(request: AdaptationRequest, context: ContextPack) -> list[dict[str, str]]:
    user = prompt("adapt_user.txt").format(
        target_mode=context.target_mode,
        target_title=context.target_title,
        profile_name=context.localization_profile.name,
        profile_rules_json=json.dumps(context.localization_profile.rules, ensure_ascii=False, sort_keys=True),
        glossary_json=context.glossary.model_dump_json(),
        operator_instruction_or_none=request.operator_instruction or "None",
        ordered_source_passages=render_passages(context),
    )
    return [
        {"role": "system", "content": compose_author_system(prompt("adapt_system.txt"))},
        {"role": "user", "content": user},
    ]


def build_format_repair_messages(candidate: str) -> list[dict[str, str]]:
    system = compose_author_system(
        "You are the format-repair module. Preserve the candidate's meaning and provenance. "
        "Return only the required valid JSON object."
    )
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": prompt("format_repair.txt").replace("{candidate}", candidate)},
    ]


def build_language_repair_messages(candidate: GeneratedAdaptation, validation: ValidationBundle, context: ContextPack) -> list[dict[str, str]]:
    content = prompt("roman_urdu_repair.txt").format(
        validation_diagnostics=validation.model_dump_json(),
        glossary=context.glossary.model_dump_json(),
        candidate=candidate.model_dump_json(),
    )
    system = compose_author_system(
        "You are the Roman Urdu language-repair module. Correct only the listed validation problems. "
        "Preserve meaning, source IDs, paragraph order, and transformation types. Return JSON only."
    )
    return [{"role": "system", "content": system}, {"role": "user", "content": content}]


def build_integrity_repair_messages(
    candidate: GeneratedAdaptation,
    reviewer_findings: dict,
    context: ContextPack,
) -> list[dict[str, str]]:
    content = prompt("integrity_repair.txt").format(
        reviewer_findings=json.dumps(reviewer_findings, ensure_ascii=False, sort_keys=True),
        ordered_source_passages=render_passages(context),
        candidate=candidate.model_dump_json(),
    )
    system = compose_author_system(
        "You are the source-integrity repair module. Repair only the reviewer's concrete source-fidelity "
        "findings while preserving natural Roman Urdu, valid provenance, and the author persona. Return JSON only."
    )
    return [{"role": "system", "content": system}, {"role": "user", "content": content}]
