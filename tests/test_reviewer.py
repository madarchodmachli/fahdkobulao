from app.services.prompt_builder import prompt
from app.services.reviewer import parse_integrity_review, review_adaptation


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


async def test_adaptation_review_requires_target_passages_not_continuity(context, monkeypatch) -> None:
    from app.domain.schemas import GeneratedAdaptation, GeneratedParagraph
    continuity = context.source_passages[0].model_copy(update={
        "chunk_id": "continuity-chunk", "text": "Continuity only.", "is_target": False,
    })
    target = context.source_passages[0].model_copy(update={"text": "Required source.", "is_target": True})
    captured = {}

    async def fake_review(_session, *, task, source_material, candidate):
        captured.update(task=task, source_material=source_material, candidate=candidate)
        return None

    monkeypatch.setattr("app.services.reviewer._review", fake_review)
    generated = GeneratedAdaptation(title="Title", paragraphs=[
        GeneratedParagraph(text="Candidate", source_chunk_ids=[target.chunk_id], transformation_type="direct_adaptation")
    ])
    await review_adaptation(object(), context.model_copy(update={"source_passages": [target, continuity]}), generated)
    assert "Required source." in captured["source_material"]
    assert "Continuity only." not in captured["source_material"]

