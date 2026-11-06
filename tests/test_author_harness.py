from __future__ import annotations

from copy import deepcopy

import pytest
from pydantic import ValidationError

from app.db.models import AppSetting
from app.domain.schemas import AuthorHarnessSettings
from app.services.author_harness import (
    compose_harness_system,
    default_author_harness,
    harness_manifest,
    load_author_harness,
    save_author_harness,
)


class HarnessSession:
    def __init__(self) -> None:
        self.row: AppSetting | None = None
        self.commits = 0

    async def get(self, model, key):
        assert model is AppSetting
        return self.row if self.row and self.row.key == key else None

    def add(self, row: AppSetting) -> None:
        self.row = row

    async def commit(self) -> None:
        self.commits += 1


def test_defaults_capture_owner_audience_and_component_boundaries() -> None:
    harness = default_author_harness()
    assert "Fahd" in harness.personal_context
    assert "South Asian diaspora" in harness.audience_context
    assert "passage-by-passage" in harness.literal_translation.purpose
    assert "only the section selected" in harness.adaptation.purpose
    assert "complete book" in harness.book_chat.purpose


def test_locked_rules_precede_editable_owner_context() -> None:
    system = compose_harness_system("adaptation", "SOURCE TASK", default_author_harness())
    assert system.index("NON-NEGOTIABLE ADAPTATION RULES") < system.index("OWNER AUTHOR HARNESS")
    assert system.index("OWNER AUTHOR HARNESS") < system.index("SOURCE TASK")
    assert "use only the selected section" in system.lower()


def test_manifest_is_stable_and_changes_with_harness() -> None:
    original = default_author_harness()
    duplicate = AuthorHarnessSettings.model_validate(original.model_dump())
    changed = deepcopy(original)
    changed.brand_voice += " Use concise openings."
    assert harness_manifest(original, "book_chat") == harness_manifest(duplicate, "book_chat")
    assert harness_manifest(original, "book_chat")["sha256"] != harness_manifest(changed, "book_chat")["sha256"]


@pytest.mark.asyncio
async def test_harness_uses_defaults_then_persists_owner_edits() -> None:
    session = HarnessSession()
    default = await load_author_harness(session)
    default.book_chat.instructions += " Prefer 45-second video scripts."
    await save_author_harness(session, default)
    loaded = await load_author_harness(session)
    assert session.commits == 1
    assert "45-second" in loaded.book_chat.instructions


def test_empty_component_instructions_are_rejected() -> None:
    value = default_author_harness().model_dump()
    value["adaptation"]["instructions"] = ""
    with pytest.raises(ValidationError):
        AuthorHarnessSettings.model_validate(value)
