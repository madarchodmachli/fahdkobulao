from app.services.knowledge_base import REQUIRED_COMPONENTS, component_guides


def test_every_workspace_component_has_an_instruction_guide() -> None:
    guide = component_guides()
    components = {item["id"]: item for item in guide["components"]}
    assert set(components) == REQUIRED_COMPONENTS
    for item in components.values():
        assert item["purpose"]
        assert len(item["instructions"]) >= 3
        assert len(item["guarantees"]) >= 2
        assert item["api"]


def test_chat_guide_states_complete_corpus_contract() -> None:
    chat = next(item for item in component_guides()["components"] if item["id"] == "chat")
    assert any("all 108 passages" in statement for statement in chat["guarantees"])


def test_author_persona_guide_states_every_model_path_uses_one_harness() -> None:
    persona = next(item for item in component_guides()["components"] if item["id"] == "author_persona")
    assert any("integrity review" in statement for statement in persona["guarantees"])
    assert any("permanent first layer" in statement for statement in persona["instructions"])

