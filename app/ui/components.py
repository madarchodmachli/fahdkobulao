from __future__ import annotations

from typing import Any

import streamlit as st


def validation_badges(validation: dict[str, Any]) -> None:
    labels = [
        ("Script", "script_check"),
        ("English ratio", "english_ratio_check"),
        ("Glossary", "glossary_check"),
        ("Structure", "structure_check"),
    ]
    columns = st.columns(len(labels))
    for column, (label, key) in zip(columns, labels, strict=True):
        passed = validation.get(key, {}).get("passed")
        column.metric(label, "Pass" if passed else "Fail" if passed is False else "—")


def result_card(result: dict[str, Any], show_context: bool = True) -> None:
    st.subheader(result.get("model_name") or result.get("title") or "Result")
    status = result.get("status", "unknown")
    if status == "completed":
        st.success("Validated Roman Urdu output")
        st.markdown(result.get("output_markdown") or "")
    else:
        st.error(f"Status: {status}")
        if result.get("error"):
            st.json(result["error"])
    validation_badges(result.get("validation") or {})
    usage = result.get("usage") or {}
    cols = st.columns(4)
    cols[0].metric("Latency", f"{usage.get('latency_ms') or 0} ms")
    cols[1].metric("Input tokens", usage.get("input_tokens") or 0)
    cols[2].metric("Output tokens", usage.get("output_tokens") or 0)
    cost = usage.get("estimated_cost_usd")
    cols[3].metric("Cost", f"${cost:.6f}" if isinstance(cost, (int, float)) else "—")
    if show_context:
        with st.expander("Retrieved context"):
            st.json(result.get("retrieved_chunks") or [])
        with st.expander("Provenance"):
            st.json(result.get("provenance") or [])
    if status == "completed":
        output = result.get("output_markdown") or ""
        st.text_area("Copy-ready Markdown", output, height=220, key=f"copy-{result.get('run_id')}")
        st.download_button("Download Markdown", output, file_name=f"roman-urdu-{result.get('run_id')}.md", mime="text/markdown", key=f"download-{result.get('run_id')}")
    elif result.get("candidate_output"):
        with st.expander("Diagnostic candidate (not validated)"):
            st.code(result["candidate_output"])


def load_choices(client: Any) -> tuple[list[dict], list[dict], list[dict]]:
    return client.get("/sections"), client.get("/profiles"), client.get("/models")

