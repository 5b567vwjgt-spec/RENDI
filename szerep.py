"""Ki használja az appot: Marci (admin) vagy Dóri (személyes link, technikai részek nélkül)."""
import streamlit as st


def admin() -> bool:
    return bool(st.session_state.get("admin"))
