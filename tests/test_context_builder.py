from app.services.context_builder import calculate_context_hash


def test_context_hash_is_stable(context) -> None:
    args = (context.source_passages, context.localization_profile, "mvp-v1", "section", None)
    assert calculate_context_hash(*args) == calculate_context_hash(*args)


def test_compare_reuses_same_context_hash(context) -> None:
    left = context.model_copy(deep=True)
    right = context.model_copy(deep=True)
    assert left.context_hash == right.context_hash
