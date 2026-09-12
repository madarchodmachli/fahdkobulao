import streamlit as st

from app.ui.api_client import ApiError, api
from app.ui.components import load_choices, result_card


def render() -> None:
    st.title("Adapt")
    client = api()
    try:
        sections, profiles, models = load_choices(client)
    except ApiError as exc:
        st.error(str(exc))
        return
    available = [model for model in models if model["available"] and model["enabled"] and model["role"] == "generator"]
    mode = st.radio("Target mode", ["Section", "Scenario"], horizontal=True)
    selected_section = None
    scenario = None
    if mode == "Section":
        selected_section = st.selectbox("Section", sections, format_func=lambda item: item["display_title"])
    else:
        scenario = st.text_area("Scenario", placeholder="Describe the situation to retrieve relevant passages.")
    enabled_profiles = [profile for profile in profiles if profile["enabled"]]
    profile = st.selectbox("Localization profile", enabled_profiles, format_func=lambda item: item["name"])
    model = st.selectbox("Model", available, format_func=lambda item: item["display_name"], disabled=not available)
    instruction = st.text_area("Optional operator instruction")
    if not available:
        st.warning("No generation model is available. Add a LiteLLM model ID and API key to .env, then restart the API.")
    invalid_scenario = mode == "Scenario" and not (scenario and scenario.strip())
    if st.button("Generate", type="primary", disabled=not available or invalid_scenario, use_container_width=True):
        payload = {
            "target_mode": mode.lower(),
            "section_id": selected_section["section_id"] if selected_section else None,
            "scenario": scenario,
            "profile_id": profile["id"],
            "model_config_id": model["id"],
            "operator_instruction": instruction or None,
        }
        try:
            with st.spinner("Generating and validating Roman Urdu…"):
                st.session_state["adapt_result"] = client.post("/generate", payload)
        except ApiError as exc:
            st.error(str(exc))
    if result := st.session_state.get("adapt_result"):
        result_card(result)

