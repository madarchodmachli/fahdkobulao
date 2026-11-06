from __future__ import annotations

import hashlib
from functools import lru_cache
from pathlib import Path
from typing import Any

PERSONA_VERSION = "1.0"
PERSONA_PATH = Path(__file__).resolve().parents[1] / "prompts" / "author_persona_harness.txt"
PERSONA_MODULES = (
    "adaptation",
    "comparison",
    "book_chat",
    "literal_translation",
    "format_repair",
    "language_repair",
    "integrity_review",
)


@lru_cache
def author_persona_harness() -> str:
    return PERSONA_PATH.read_text(encoding="utf-8").strip()


def compose_author_system(module_instructions: str) -> str:
    return (
        f"{author_persona_harness()}\n\n"
        "# MODULE INSTRUCTIONS\n"
        f"{module_instructions.strip()}"
    )


def author_persona_manifest(*, include_content: bool = False) -> dict[str, Any]:
    content = author_persona_harness()
    manifest: dict[str, Any] = {
        "name": "AUTHOR PERSONA HARNESS: BOOK PROJECT",
        "version": PERSONA_VERSION,
        "permanent": True,
        "sha256": hashlib.sha256(content.encode("utf-8")).hexdigest(),
        "applied_modules": list(PERSONA_MODULES),
    }
    if include_content:
        manifest["content"] = content
    return manifest
