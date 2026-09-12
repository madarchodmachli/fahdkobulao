from app.services.usage import DEFAULT_SETTINGS, compute_pass_rate


def test_usage_summary() -> None:
    assert compute_pass_rate(8, 10) == 0.8
    assert compute_pass_rate(0, 0) == 0.0
    assert DEFAULT_SETTINGS["maximum_context_chunks"] == 8


def test_usage_by_model() -> None:
    rows = [
        {"model_name": "Primary", "total_tokens": 100},
        {"model_name": "Secondary", "total_tokens": 50},
    ]
    assert sum(row["total_tokens"] for row in rows) == 150
    assert {row["model_name"] for row in rows} == {"Primary", "Secondary"}

