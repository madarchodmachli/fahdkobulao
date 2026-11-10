from pathlib import Path

import pytest

from app.services import output_validation
from app.services.output_validation import adapted_text, validate_adapt_chapter

BASE = Path("prompts/harness/base.md").read_text(encoding="utf-8")


LEGACY_BASE = """24. DEFAULT OUTPUT CONTRACT

A. Complete adapted chapter

B. Editorial change log

C. Fidelity report

25. FINAL DIRECTIVE
"""


def hard_codes(value):
    return {item["code"] for item in value["hard_failures"]}


def warning_codes(value):
    return {item["code"] for item in value["warnings"]}


def test_manuscript_only_contract_accepts_plain_output():
    assert validate_adapt_chapter("plain", "source", BASE)["passed"] is True


def test_legacy_missing_contract_is_hard_failure():
    assert "missing_output_contract" in hard_codes(validate_adapt_chapter("plain", "source", LEGACY_BASE))


@pytest.mark.parametrize("script", ["यह पाठ", "یہ متن"])
def test_disallowed_scripts_are_hard_failures(script):
    assert "non_latin_script_in_section_a" in hard_codes(validate_adapt_chapter(script, "source", BASE))


def test_duplicate_long_paragraph_is_hard_failure():
    paragraph = " ".join(f"lafz{i}" for i in range(25))
    value = validate_adapt_chapter(f"{paragraph}\n\n{paragraph}", paragraph, BASE)
    assert "duplicated_paragraph_in_section_a" in hard_codes(value)


def test_configured_marketing_phrase_is_hard_failure(monkeypatch):
    monkeypatch.setattr(output_validation, "CALL_TO_ACTION_PHRASES", ("subscribe now",))
    value = validate_adapt_chapter("Tum subscribe now kar sakti ho.", "source", BASE)
    assert "marketing_phrase_in_section_a" in hard_codes(value)


def test_word_ratio_warning():
    source = " ".join("source" for _ in range(100))
    assert "section_a_word_count_ratio" in warning_codes(validate_adapt_chapter("bohat chhota", source, BASE))


def test_mixed_tum_aap_warning():
    section = "tum tumhein tumhara tumhari tumhare aap aapko aapka"
    assert "mixed_reader_address" in warning_codes(validate_adapt_chapter(section, section, BASE))


def test_missing_number_warning():
    assert "missing_digits_names_or_credentials" in warning_codes(validate_adapt_chapter("koi number nahin", "There are 12 examples.", BASE))


def test_adapted_text_uses_manuscript_only_contract():
    assert adapted_text("reader-facing", BASE) == "reader-facing"


def test_adapted_text_preserves_legacy_heading_contract():
    legacy_output = (
        "A. Complete adapted chapter\n\nreader-facing\n\n"
        "B. Editorial change log\n\nPreserved.\n\n"
        "C. Fidelity report\n\nNo unresolved issue."
    )
    assert adapted_text(legacy_output, LEGACY_BASE) == "reader-facing"
