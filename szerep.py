"""Ki használja az appot: Tibor (admin) vagy Zsuzsa (személyes link, technikai részek nélkül)."""
import streamlit as st


def admin() -> bool:
    return bool(st.session_state.get("admin"))
