from pathlib import Path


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
