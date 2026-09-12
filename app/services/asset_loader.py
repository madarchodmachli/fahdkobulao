from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import yaml

from app.core.config import get_settings
from app.core.exceptions import AssetValidationError
from app.domain.schemas import RomanUrduGlossary

EXPECTED_FIRST_ID = "talking-to-men-joao-nogueira-foreword-chunk-001"
EXPECTED_LAST_ID = "talking-to-men-joao-nogueira-chapter-27-chunk-005"


def load_jsonl(path: str | Path | None = None) -> list[dict[str, Any]]:
    source = Path(path or get_settings().chunks_path)
    if not source.exists():
        raise AssetValidationError(f"Corpus not found at {source}")
    with source.open("r", encoding="utf-8") as handle:
        records = [json.loads(line) for line in handle if line.strip()]
    validate_records(records)
    return records


def validate_records(records: list[dict[str, Any]]) -> None:
    if len(records) != 108:
        raise AssetValidationError(f"Expected 108 records, found {len(records)}")
    ids = [row["id"] for row in records]
    if len(set(ids)) != 108:
        raise AssetValidationError("Chunk IDs must be unique")
    ordered = sorted(records, key=lambda row: (row["section_order"], row["chunk_index"]))
    if ordered[0]["id"] != EXPECTED_FIRST_ID or ordered[-1]["id"] != EXPECTED_LAST_ID:
        raise AssetValidationError("Unexpected corpus boundary IDs")
    if len({row["section_id"] for row in records}) != 31:
        raise AssetValidationError("Expected 31 sections")
    if len({row["chapter_number"] for row in records if row.get("chapter_number") is not None}) != 27:
        raise AssetValidationError("Expected 27 chapters")


def load_json(path: str | Path) -> Any:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def load_yaml(path: str | Path) -> dict[str, Any]:
    return yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}


def load_profiles_seed(path: str | Path | None = None) -> dict[str, dict[str, Any]]:
    return load_yaml(path or get_settings().profiles_path).get("profiles", {})


def load_glossary(path: str | Path | None = None) -> RomanUrduGlossary:
    return RomanUrduGlossary.model_validate(load_yaml(path or get_settings().glossary_path))


def load_lexicon(path: str | Path | None = None) -> set[str]:
    source = Path(path or get_settings().roman_urdu_lexicon_path)
    return {line.strip().lower() for line in source.read_text(encoding="utf-8").splitlines() if line.strip()}

