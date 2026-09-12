import streamlit as st

from app.ui.api_client import ApiError, api


def render() -> None:
    st.title("Roman Urdu Book Localization")
    st.write("Adapt the supplied *Talking To Men* corpus into validated, Latin-script Roman Urdu.")
    try:
        health = api().get("/health")
        corpus = api().get("/corpus/summary")
    except ApiError as exc:
        st.error(f"The API is unavailable. {exc}")
        return
    columns = st.columns(5)
    columns[0].metric("Application", health["status"])
    columns[1].metric("Database", health["database"])
    columns[2].metric("Corpus", "Ready" if health["corpus_loaded"] else "Not ready")
    columns[3].metric("Chunks", health["chunk_count"])
    columns[4].metric("Models", health["available_models"])
    st.caption(f"{corpus.get('book_title')} by {corpus.get('author')} · {corpus.get('sections')} sections")
    st.info("Use Adapt for one model, Compare Models for side-by-side output, and Usage Dashboard for operational metrics.")

