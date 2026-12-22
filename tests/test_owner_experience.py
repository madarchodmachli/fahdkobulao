from pathlib import Path

import yaml


def test_adapt_ui_is_section_model_and_generate_only():
    html = Path("app/web/index.html").read_text(encoding="utf-8")
    adapt = html.split('<section id="page-adapt"', 1)[1].split('<section id="page-library"', 1)[0]
    assert 'id="adapt-section"' in adapt
    assert 'id="adapt-model"' in adapt
    assert "Generate adaptation" in adapt
    assert "adapt-profile" not in adapt
    assert "adapt-instruction" not in adapt
    assert "adapt-scenario" not in adapt


def test_user_instructions_and_ai_harness_are_separate_pages():
    html = Path("app/web/index.html").read_text(encoding="utf-8")
    assert 'id="page-instructions"' in html
    assert "These instructions are for you. They are never sent to an AI model." in html
    assert 'id="page-harness"' in html
    assert "This is the only instruction layer sent to the AI." in html
    assert 'data-page="translate"' not in html


def test_revision_ui_calls_audited_revision_endpoint():
    script = Path("app/web/app.js").read_text(encoding="utf-8")
    assert "/adaptations/${encodeURIComponent(run.run_id)}/revise" in script
    assert "same verified harness" in script


def test_adaptation_registry_pins_the_owner_selected_text_models():
    models = yaml.safe_load(Path("models.yaml").read_text(encoding="utf-8"))["models"]
    assert [(model["config_key"], model["display_name"], model["litellm_model"]) for model in models] == [
        ("primary", "GPT-6.3 Astra · Adaptation", "openai/gpt-6.3-astra"),
        ("sol_high", "GPT-5.6 Sol · Adaptation · High", "openai/gpt-5.6-sol"),
        ("sonnet_high", "Claude Sonnet 5.5 · Adaptation · High", "anthropic/claude-sonnet-5-5"),
        ("opus_5_6", "Claude Opus 5.6 · Adaptation", "anthropic/claude-opus-5-6"),
        ("gemini_carbon", "Gemini 4 Carbon · Adaptation · Medium", "gemini/gemini-4-carbon"),
    ]
    assert [model["api_key_env"] for model in models] == [
        "PRIMARY_LLM_API_KEY", "PRIMARY_LLM_API_KEY", "SECONDARY_LLM_API_KEY", "SECONDARY_LLM_API_KEY",
        "REVIEWER_LLM_API_KEY",
    ]
    for model in models:
        assert model["role"] == "generator"
        assert model["enabled"] is True
        expected_effort = "low" if model["config_key"] == "primary" else "medium" if model["config_key"] == "gemini_carbon" else "high"
        assert model["parameters"]["reasoning_effort"] == expected_effort
        assert "temperature" not in model["parameters"]
        assert "top_p" not in model["parameters"]
