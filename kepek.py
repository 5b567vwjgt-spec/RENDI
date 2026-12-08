"""Termékképek: Rendi válaszában ![név](/images/...) relatív útvonal jön a boltból;
ezt teljes címmé alakítjuk, és kis képként jelenítjük meg."""
import html
import re

import streamlit as st

try:
    import httpx
except ImportError:
    import httpx2 as httpx

# A Kifli csak relatív útvonalat ad (pl. /images/grocery/products/74048/...jpeg).
# Az első képnél kipróbáljuk ezeket, és a működőt megjegyezzük.
KEP_ALAP_JELOLTEK = ["https://cdn.kifli.hu", "https://www.kifli.hu", "https://cdn.rohlik.cz"]

_MD_KEP = re.compile(r"!\[([^\]]*)\]\(([^)\s]+)\)")


@st.cache_resource
def _alap_tar() -> dict:
    return {}


def _alap(utvonal: str) -> str | None:
    tar = _alap_tar()
    if "alap" in tar:
        return tar["alap"]
    for jelolt in KEP_ALAP_JELOLTEK:
        try:
            r = httpx.get(jelolt + utvonal, timeout=8, follow_redirects=True)
            if r.status_code == 200 and r.headers.get("content-type", "").startswith("image/"):
                tar["alap"] = jelolt
                return jelolt
        except Exception:
            continue
    return None


def teljes_url(url: str) -> str | None:
    if url.startswith("http"):
        return url
    if not url.startswith("/"):
        url = "/" + url
    alap = _alap(url)
    return alap + url if alap else None


def megjelenit(szoveg: str) -> None:
    """Rendi válaszának kirajzolása; a markdown-képek kicsi, kerekített képek lesznek."""
    def csere(m):
        url = teljes_url(m.group(2))
        if not url:
            return ""
        alt = html.escape(m.group(1))
        return (f'<img src="{html.escape(url)}" alt="{alt}" title="{alt}" '
                f'style="height:84px;border-radius:8px;margin:2px 6px 2px 0;vertical-align:middle">')

    if _MD_KEP.search(szoveg):
        st.markdown(_MD_KEP.sub(csere, szoveg), unsafe_allow_html=True)
    else:
        st.markdown(szoveg)
