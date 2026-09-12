from __future__ import annotations

import hashlib
import json

from app.domain.schemas import ContextPack, LocalizationProfileData, RomanUrduGlossary, SourcePassage


def calculate_context_hash(
    passages: list[SourcePassage],
    profile: LocalizationProfileData,
    prompt_version: str,
    target_mode: str,
    operator_instruction: str | None,
    *,
    glossary: RomanUrduGlossary | None = None,
    target_section_id: str | None = None,
    target_title: str | None = None,
) -> str:
    payload = {
        "chunks": [
            {"id": item.chunk_id, "text_hash": hashlib.sha256(item.text.encode("utf-8")).hexdigest(),
             "is_target": item.is_target, "section_title": item.section_title,
             "section_order": item.section_order, "chunk_index": item.chunk_index,
             "page_start": item.page_start, "page_end": item.page_end}
            for item in passages
        ],
        "profile": profile.model_dump(mode="json"),
        "glossary": glossary.model_dump(mode="json") if glossary is not None else None,
        "target_section_id": target_section_id,
        "target_title": target_title,
        "prompt_version": prompt_version,
        "target_mode": target_mode,
        "operator_instruction": operator_instruction or "",
    }
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def build_context_pack(
    *,
    target_mode: str,
    target_section_id: str | None,
    target_title: str,
    passages: list[SourcePassage],
    profile: LocalizationProfileData,
    glossary: RomanUrduGlossary,
    prompt_version: str,
    operator_instruction: str | None,
    retrieval_mode: str,
) -> ContextPack:
    return ContextPack(
        target_mode=target_mode,
        target_section_id=target_section_id,
        target_title=target_title,
        source_passages=passages,
        localization_profile=profile,
        glossary=glossary,
        context_hash=calculate_context_hash(
            passages, profile, prompt_version, target_mode, operator_instruction,
            glossary=glossary, target_section_id=target_section_id, target_title=target_title,
        ),
        retrieval_mode=retrieval_mode,
    )
