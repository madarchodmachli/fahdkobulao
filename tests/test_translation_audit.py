from app.services.translations import audit_translation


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
