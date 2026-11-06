from __future__ import annotations

from pathlib import Path
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import PROJECT_ROOT
from app.db.repositories import corpus_summary
from app.services.asset_loader import load_yaml
from app.services.author_persona import author_persona_manifest

GUIDES_PATH = PROJECT_ROOT / "data/config/component_guides.yaml"
REQUIRED_COMPONENTS = {
    "author_persona", "adapt", "library", "translate", "chat", "compare", "usage", "settings", "api",
}


def component_guides(path: str | Path = GUIDES_PATH) -> dict[str, Any]:
    guide = load_yaml(path)
    components = guide.get("components") or []
    identifiers = {item.get("id") for item in components}
    missing = REQUIRED_COMPONENTS - identifiers
    if missing:
        raise ValueError(f"Knowledge base is missing component guides: {', '.join(sorted(missing))}")
    return guide


async def knowledge_base(session: AsyncSession) -> dict[str, Any]:
    guide = component_guides()
    corpus = await corpus_summary(session)
    corpus["complete"] = bool(
        corpus.get("chunks") == 108
        and corpus.get("sections") == 31
        and corpus.get("chapters") == 27
        and corpus.get("chain_valid")
    )
    return {**guide, "author_persona": author_persona_manifest(include_content=True), "corpus": corpus}

