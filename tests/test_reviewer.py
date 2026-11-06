from app.services.prompt_builder import prompt
from app.services.reviewer import parse_integrity_review


def test_integrity_review_passes_only_without_material_issues() -> None:
    result = parse_integrity_review(
        '{"passed":true,"score":0.98,"omissions":[],"unsupported_additions":[],"meaning_changes":[],"notes":[]}'
    )
    assert result.passed is True


def test_integrity_review_fails_when_reviewer_lists_an_omission() -> None:
    result = parse_integrity_review(
        '{"passed":true,"score":0.7,"omissions":["A numeric example is missing"],"unsupported_additions":[],"meaning_changes":[],"notes":[]}'
    )
    assert result.passed is False
    assert result.details["omissions"]


def test_integrity_review_fails_closed_on_invalid_json() -> None:
    result = parse_integrity_review("not json")
    assert result.passed is False
    assert "error" in result.details


def test_integrity_review_prompt_formats_source_and_candidate() -> None:
    rendered = prompt("roman_urdu_review.txt").format(
        task="Check completeness.", source_material="Original source.", candidate="Roman Urdu candidate.",
    )
    assert '"passed": true' in rendered
    assert "Original source." in rendered
    assert "Roman Urdu candidate." in rendered

