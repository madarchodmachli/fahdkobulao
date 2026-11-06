from decimal import Decimal
from types import SimpleNamespace

from app.services.translations import _combined_usage, audit_translation


def test_translation_audit_accepts_complete_structural_translation():
    source = "There are 3 ideas here.\n\nKeep every one."
    translated = "Yahan 3 khayalat hain.\n\nHar aik ko rakho."
    flags, details = audit_translation(source, translated, "stop")
    assert flags == []
    assert details["source_paragraphs"] == details["translated_paragraphs"] == 2
    assert details["missing_numbers"] == []


def test_translation_audit_flags_omission_and_provider_truncation():
    source = "First paragraph contains 12 examples and enough detail.\n\nSecond paragraph must remain intact."
    flags, details = audit_translation(source, "Sirf 1 para", "length")
    assert {"paragraph_count_mismatch", "missing_numbers", "suspiciously_short", "provider_truncation"} <= set(flags)
    assert details["missing_numbers"] == ["12"]


def test_translation_audit_flags_urdu_script():
    flags, _details = audit_translation("Keep this text.", "یہ متن رکھیں۔")
    assert "non_latin_script" in flags


def test_translation_usage_includes_integrity_reviewer():
    generator = SimpleNamespace(total_tokens=120, estimated_cost_usd=Decimal("0.002"))
    reviewer = SimpleNamespace(total_tokens=30, estimated_cost_usd=Decimal("0.0002"))
    assert _combined_usage(generator, reviewer, "total_tokens", review_attempted=True) == 150
    assert _combined_usage(generator, reviewer, "estimated_cost_usd", review_attempted=True) == Decimal("0.0022")


def test_translation_usage_is_unknown_when_enabled_reviewer_usage_is_missing():
    generator = SimpleNamespace(total_tokens=120)
    assert _combined_usage(generator, None, "total_tokens", review_attempted=True) is None
    assert _combined_usage(generator, None, "total_tokens", review_attempted=False) == 120
