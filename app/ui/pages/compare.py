import streamlit as st

from app.ui.api_client import ApiError, api
from app.ui.components import load_choices, result_card


def render() -> None:
    st.title("Compare Models")
    client = api()
    try:
        sections, profiles, models = load_choices(client)
    except ApiError as exc:
        st.error(str(exc))
        return
    available = [model for model in models if model["available"] and model["enabled"] and model["role"] == "generator"]
    mode = st.radio("Target mode", ["Section", "Scenario"], horizontal=True, key="compare-mode")
    selected_section = st.selectbox("Section", sections, format_func=lambda item: item["display_title"], disabled=mode != "Section")
    scenario = st.text_area("Scenario", disabled=mode != "Scenario")
    profile = st.selectbox("Localization profile", [item for item in profiles if item["enabled"]], format_func=lambda item: item["name"], key="compare-profile")
    selected_models = st.multiselect("Models", available, default=available[:2], format_func=lambda item: item["display_name"])
    instruction = st.text_area("Optional operator instruction", key="compare-instruction")
    if len(available) < 2:
        st.warning("Configure at least two available generation models to run a comparison.")
    disabled = len(selected_models) < 2 or (mode == "Scenario" and not scenario.strip())
    if st.button("Run comparison", type="primary", disabled=disabled, use_container_width=True):
        payload = {
            "target_mode": mode.lower(),
            "section_id": selected_section["section_id"] if mode == "Section" else None,
            "scenario": scenario if mode == "Scenario" else None,
            "profile_id": profile["id"],
            "model_config_ids": [item["id"] for item in selected_models],
            "operator_instruction": instruction or None,
        }
        try:
            with st.spinner("Running models against one shared context…"):
                st.session_state["compare_result"] = client.post("/compare", payload)
        except ApiError as exc:
            st.error(str(exc))
    if comparison := st.session_state.get("compare_result"):
        st.caption(f"Shared context hash: {comparison['context_hash']}")
        with st.expander("Shared retrieved chunk IDs"):
            st.write(comparison["retrieved_chunk_ids"])
        results = comparison["results"]
        for start in range(0, len(results), 2):
            columns = st.columns(2)
            for column, result in zip(columns, results[start : start + 2], strict=False):
                with column:
                    result_card(result, show_context=False)

