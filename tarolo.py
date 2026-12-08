"""Tartós tároló (Supabase REST) – titkosítva.

Secrets:
  SUPABASE_URL = "https://<projekt>.supabase.co"
  SUPABASE_KEY = "sb_secret_..."      (szerveroldali Secret key)
  MIRA_TITOK   = "hosszú, véletlen jelmondat" (ebből lesz a titkosító kulcs)

Ha bármelyik hiányzik, a tároló kikapcsol, és minden csak memóriában él.
"""
import base64
import hashlib
import json

import streamlit as st
from cryptography.fernet import Fernet

try:
    import httpx
except ImportError:
    import httpx2 as httpx

TABLA = "mira_tokenek"


def aktiv() -> bool:
    return all(st.secrets.get(k) for k in ("SUPABASE_URL", "SUPABASE_KEY", "MIRA_TITOK"))


def _fernet() -> Fernet:
    kulcs = hashlib.sha256(st.secrets["MIRA_TITOK"].encode()).digest()
    return Fernet(base64.urlsafe_b64encode(kulcs))


def _alap() -> tuple[str, dict]:
    url = st.secrets["SUPABASE_URL"].rstrip("/") + f"/rest/v1/{TABLA}"
    return url, {"apikey": st.secrets["SUPABASE_KEY"], "Content-Type": "application/json"}


def olvas(kulcs: str) -> dict | None:
    if not aktiv():
        return None
    url, h = _alap()
    r = httpx.get(url, params={"kulcs": f"eq.{kulcs}", "select": "adat"}, headers=h, timeout=15)
    r.raise_for_status()
    sorok = r.json()
    if not sorok:
        return None
    return json.loads(_fernet().decrypt(sorok[0]["adat"].encode()))


def ir(kulcs: str, adat: dict) -> None:
    if not aktiv():
        return
    url, h = _alap()
    titkos = _fernet().encrypt(json.dumps(adat).encode()).decode()
    r = httpx.post(url, params={"on_conflict": "kulcs"},
                   headers={**h, "Prefer": "resolution=merge-duplicates,return=minimal"},
                   json={"kulcs": kulcs, "adat": titkos}, timeout=15)
    r.raise_for_status()


def torol(kulcs: str) -> None:
    if not aktiv():
        return
    url, h = _alap()
    httpx.delete(url, params={"kulcs": f"eq.{kulcs}"}, headers=h, timeout=15).raise_for_status()
