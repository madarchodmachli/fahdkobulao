import pandas as pd
import streamlit as st

from app.ui.api_client import ApiError, api


@st.fragment(run_every="2s")
def live_dashboard() -> None:
    client = api()
    try:
        summary = client.get("/usage/summary")
        by_model = client.get("/usage/by-model")
        validation = client.get("/usage/validation")
        recent = client.get("/usage/recent-runs")
    except ApiError as exc:
        st.error(str(exc))
        return
    labels = [
        ("Requests today", "requests_today"), ("Active", "active_runs"),
        ("Completed", "completed_runs"), ("Validation failures", "validation_failures"),
        ("Provider failures", "provider_failures"), ("Tokens today", "total_tokens_today"),
        ("Cost today", "estimated_cost_today"), ("Average latency", "average_latency_ms"),
        ("Roman Urdu pass", "roman_urdu_pass_rate"),
    ]
    for start in range(0, len(labels), 3):
        columns = st.columns(3)
        for column, (label, key) in zip(columns, labels[start : start + 3], strict=False):
            value = summary.get(key, 0)
            if key == "estimated_cost_today":
                value = f"${value:.6f}"
            elif key == "average_latency_ms":
                value = f"{value:.0f} ms"
            elif key == "roman_urdu_pass_rate":
                value = f"{value:.1%}"
            column.metric(label, value)
    st.subheader("Usage by model")
    if by_model:
        frame = pd.DataFrame(by_model)
        st.dataframe(frame, use_container_width=True, hide_index=True)
        st.bar_chart(frame.set_index("model_name")[["requests", "total_tokens"]])
    st.subheader("Validation failures by check")
    st.bar_chart(pd.DataFrame([validation]).T.rename(columns={0: "failures"}))
    st.subheader("Recent runs")
    st.dataframe(pd.DataFrame(recent), use_container_width=True, hide_index=True)


def render() -> None:
    st.title("Usage Dashboard")
    live_dashboard()

