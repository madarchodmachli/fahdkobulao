import streamlit as st

from app.ui.pages import adapt, compare, home, settings, usage

st.set_page_config(page_title="Roman Urdu RAG", page_icon="📖", layout="wide")

navigation = st.navigation(
    [
        st.Page(home.render, title="Home", icon="🏠", url_path="home", default=True),
        st.Page(adapt.render, title="Adapt", icon="✍️", url_path="adapt"),
        st.Page(compare.render, title="Compare Models", icon="⚖️", url_path="compare"),
        st.Page(usage.render, title="Usage Dashboard", icon="📊", url_path="usage"),
        st.Page(settings.render, title="Settings", icon="⚙️", url_path="settings"),
    ]
)
navigation.run()
