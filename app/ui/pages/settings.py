import json

import streamlit as st

from app.ui.api_client import ApiError, api


def render() -> None:
    st.title("Settings")
    client = api()
    try:
        models = client.get("/models")
        profiles = client.get("/profiles")
        settings = client.get("/settings")
    except ApiError as exc:
        st.error(str(exc))
        return
    st.subheader("Model status")
    for model in models:
        with st.container(border=True):
            columns = st.columns([3, 2, 1])
            columns[0].write(f"**{model['display_name']}**")
            columns[0].caption(model["litellm_model"] or "Model ID not configured")
            columns[1].write("Available" if model["available"] else "Unavailable")
            if columns[2].button("Test", key=f"test-{model['id']}", disabled=not model["litellm_model"]):
                st.json(client.post(f"/models/{model['id']}/test"))
    st.subheader("Profile editor")
    profile = st.selectbox("Profile", profiles, format_func=lambda item: item["name"])
    description = st.text_area("Description", profile.get("description") or "")
    rules = st.text_area("Rules (JSON)", json.dumps(profile["rules"], indent=2), height=260)
    enabled = st.checkbox("Enabled", profile["enabled"])
    left, right = st.columns(2)
    if left.button("Save profile", use_container_width=True):
        try:
            client.put(f"/profiles/{profile['id']}", {"description": description, "rules": json.loads(rules), "enabled": enabled})
            st.success("Profile saved")
        except (ApiError, json.JSONDecodeError) as exc:
            st.error(str(exc))
    if right.button("Reset to YAML seed", use_container_width=True):
        st.json(client.post(f"/profiles/{profile['id']}/reset"))
    st.subheader("Roman Urdu glossary")
    glossary_text = st.text_area("Glossary (JSON)", json.dumps(settings["glossary"], indent=2), height=320)
    if st.button("Save glossary"):
        try:
            client.put("/settings/glossary", {"glossary": json.loads(glossary_text)})
            st.success("Glossary saved")
        except (ApiError, json.JSONDecodeError) as exc:
            st.error(str(exc))
    st.subheader("Validation thresholds")
    values = settings["values"]
    ratio = st.number_input("Maximum English ratio", 0.0, 1.0, float(values.get("english_ratio_threshold", 0.25)), 0.01)
    consecutive = st.number_input("Maximum consecutive English words", 0, 20, int(values.get("maximum_consecutive_english_words", 5)))
    if st.button("Save thresholds"):
        client.put("/settings", {"values": {"english_ratio_threshold": ratio, "maximum_consecutive_english_words": consecutive}})
        st.success("Thresholds saved")
    st.subheader("Dense retrieval")
    st.write("Enabled" if settings["dense_retrieval_enabled"] else "Disabled (lexical retrieval active)")
    st.caption("Embedding credentials configured" if settings["embedding_model_configured"] else "No embedding credentials configured")
