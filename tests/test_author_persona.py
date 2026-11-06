from pathlib import Path
from uuid import UUID

from app.domain.schemas import AdaptationRequest
from app.services.author_persona import (
    PERSONA_MODULES,
    PERSONA_VERSION,
    author_persona_harness,
    author_persona_manifest,
    compose_author_system,
)
from app.services.prompt_builder import (
    build_adaptation_messages,
    build_format_repair_messages,
    build_integrity_repair_messages,
    build_language_repair_messages,
)
from app.services.generation import parse_generated_adaptation


def test_harness_is_versioned_and_contains_voice_and_integrity_contracts() -> None:
    content = author_persona_harness()
    assert "Version 1.0" in content
    assert "Behaviour is evidence" in content
    assert 'The word "sweetheart"' in content
    assert "Never invent statistics" in content
    assert "Modules supply the task. This harness supplies the person." in content


def test_module_instructions_are_appended_after_permanent_harness() -> None:
    system = compose_author_system("BOOK CHAT MODULE")
    assert system.startswith("# AUTHOR PERSONA HARNESS: BOOK PROJECT")
    assert system.index("BOOK CHAT MODULE") > system.index("# MODULE INSTRUCTIONS")


def test_manifest_is_stable_and_covers_every_model_path() -> None:
    manifest = author_persona_manifest(include_content=True)
    assert manifest["version"] == PERSONA_VERSION
    assert len(manifest["sha256"]) == 64
    assert set(manifest["applied_modules"]) == set(PERSONA_MODULES)
    assert manifest["content"] == author_persona_harness()


def test_adaptation_and_repairs_receive_harness(context) -> None:
    request = AdaptationRequest(
        target_mode="section",
        section_id="foreword",
        profile_id="NEUTRAL_ROMAN_URDU",
        model_config_id=UUID("00000000-0000-0000-0000-000000000001"),
    )
    adaptation = build_adaptation_messages(request, context)
    assert adaptation[0]["role"] == "system"
    assert "# AUTHOR PERSONA HARNESS: BOOK PROJECT" in adaptation[0]["content"]
    assert "controlled book-localization engine" in adaptation[0]["content"]

    format_repair = build_format_repair_messages("candidate")
    assert format_repair[0]["role"] == "system"
    assert "format-repair module" in format_repair[0]["content"]

    generated = type("Candidate", (), {"model_dump_json": lambda self: "{}"})()
    validation = type("Validation", (), {"model_dump_json": lambda self: "{}"})()
    language_repair = build_language_repair_messages(generated, validation, context)
    assert language_repair[0]["role"] == "system"
    assert "Roman Urdu language-repair module" in language_repair[0]["content"]

    parsed = parse_generated_adaptation(
        '{"title":"Saaf Baat","paragraphs":[{"text":"Source ka daawa mehfooz hai.",'
        f'"source_chunk_ids":["{context.source_passages[0].chunk_id}"],'
        '"transformation_type":"direct_adaptation"}]}'
    )
    integrity_repair = build_integrity_repair_messages(
        parsed,
        {"omissions": ["A source fact is missing"]},
        context,
    )
    assert integrity_repair[0]["role"] == "system"
    assert "source-integrity repair module" in integrity_repair[0]["content"]
    assert "source author's biography" in integrity_repair[1]["content"]


def test_failed_run_ui_renders_readable_draft_and_findings() -> None:
    script = (Path(__file__).resolve().parents[1] / "app/web/app.js").read_text()
    assert "function readableCandidate" in script
    assert "What the source-integrity checker found" in script
    assert "Raw candidate JSON" in script
