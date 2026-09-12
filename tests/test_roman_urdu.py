from app.domain.schemas import GeneratedAdaptation
from app.services.roman_urdu import english_ratio_check, glossary_check, script_check, structure_check


def test_arabic_script_is_rejected() -> None:
    assert not script_check("یہ عبارت").passed


def test_devanagari_script_is_rejected() -> None:
    assert not script_check("यह पाठ").passed


def test_latin_roman_urdu_is_accepted() -> None:
    assert script_check("Aap ka rishta bharosa aur wazahat se mazboot hota hai.").passed


def test_glossary_variant_is_detected() -> None:
    result = glossary_check("Yeh baat nahi honi chahiye.")
    assert not result.passed
    assert result.details["violations"][0] == {"found": "nahi", "expected": "nahin"}


def test_english_ratio_threshold() -> None:
    result = english_ratio_check("this entire sentence contains common english words only", lexicon=set(), threshold=0.25)
    assert not result.passed
    assert result.details["ratio"] > 0.25


def test_consecutive_english_words_check() -> None:
    result = english_ratio_check(
        "this entire sentence contains many common english words together aap hai",
        lexicon={"aap", "hai"}, threshold=1.0, maximum_consecutive=5,
    )
    assert not result.passed
    assert result.details["longest_english_run"] > 5


def test_invalid_source_chunk_id_is_rejected(context) -> None:
    candidate = {
        "title": "Saaf Rishta",
        "paragraphs": [{"text": "Aap ka rishta saaf ho.", "source_chunk_ids": ["unknown"], "transformation_type": "direct_adaptation"}],
    }
    assert not structure_check(candidate, {context.source_passages[0].chunk_id}).passed


def test_invalid_transformation_type_is_rejected(context) -> None:
    candidate = {
        "title": "Saaf Rishta",
        "paragraphs": [{"text": "Aap ka rishta saaf ho.", "source_chunk_ids": [context.source_passages[0].chunk_id], "transformation_type": "invented"}],
    }
    assert not structure_check(candidate, {context.source_passages[0].chunk_id}).passed

