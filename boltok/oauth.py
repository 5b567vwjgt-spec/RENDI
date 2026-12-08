"""OAuth 2.1 (PKCE + dinamikus kliensregisztráció) MCP-szerverekhez, pl. Kifli.

Folyamat: felderítés (.well-known) → kliens regisztrálása → bejelentkezési link →
a bolt visszairányít az appba ?code=…&state=… paraméterekkel → token csere → frissítés.

A regisztrált kliens és a refresh token titkosítva a Supabase-be kerül (tarolo.py), így
újraindítás után sem kell újra belépni. Supabase nélkül csak memóriában él.
"""
import base64
import hashlib
import secrets as pysecrets
import time
from urllib.parse import urlencode, urlsplit

import streamlit as st

import tarolo

try:
    import httpx
except ImportError:  # az mcp 2.x a httpx2-t hozza
    import httpx2 as httpx


@st.cache_resource
def _tar() -> dict:
    """Folyamat-szintű tár: {boltkód: {...}} és függő bejelentkezések {state: (boltkód, verifier)}."""
    return {"boltok": {}, "fuggo": {}}


# A Kifli dinamikus regisztrációnál csak localhost-os visszatérési címet enged.
# Ilyenkor a böngésző egy be nem töltődő localhost-oldalra jut, és a címsorból kell bemásolni a címet.
ALAP_REDIRECT = "http://localhost:8765/callback"


def redirect_uri() -> str:
    return st.secrets.get("OAUTH_REDIRECT_URI", ALAP_REDIRECT)


def kezi_beillesztes() -> bool:
    """True, ha a visszatérési cím localhost – vagyis a címet kézzel kell bemásolni."""
    host = urlsplit(redirect_uri()).hostname or ""
    return host in ("localhost", "127.0.0.1")


class OAuthKezelo:
    def __init__(self, bolt_kod: str, mcp_url: str, kliens_nev: str = "RENDI"):
        self.kod, self.mcp_url, self.kliens_nev = bolt_kod, mcp_url.rstrip("/"), kliens_nev

    @property
    def _allapot(self) -> dict:
        boltok = _tar()["boltok"]
        if self.kod not in boltok:
            boltok[self.kod] = {}
            try:  # tartós tárolóból: regisztrált kliens + refresh token
                mentett = tarolo.olvas(f"oauth:{self.kod}") or {}
                boltok[self.kod].update({k: v for k, v in mentett.items() if k in ("kliens", "refresh_token")})
            except Exception:
                pass
        return boltok[self.kod]

    def _ment(self) -> None:
        a = self._allapot
        try:
            tarolo.ir(f"oauth:{self.kod}", {k: a[k] for k in ("kliens", "refresh_token") if k in a})
        except Exception as e:
            st.toast(f"A belépést nem sikerült tartósan elmenteni: {e}")

    # ---------- felderítés és regisztráció ----------
    def _meta(self) -> dict:
        a = self._allapot
        if "meta" not in a:
            u = urlsplit(self.mcp_url)
            prm = httpx.get(f"{u.scheme}://{u.netloc}/.well-known/oauth-protected-resource{u.path}", timeout=20)
            prm.raise_for_status()
            prm = prm.json()
            as_url = prm["authorization_servers"][0].rstrip("/")
            asm = httpx.get(f"{as_url}/.well-known/oauth-authorization-server", timeout=20)
            if asm.status_code >= 400:
                asm = httpx.get(f"{as_url}/.well-known/openid-configuration", timeout=20)
            asm.raise_for_status()
            a["meta"] = {**asm.json(),
                         "_resource": prm.get("resource", self.mcp_url),
                         "_scope": " ".join(prm.get("scopes_supported") or [])}
        return a["meta"]

    def _kliens(self) -> dict:
        a = self._allapot
        redirect = redirect_uri()
        if a.get("kliens", {}).get("redirect") != redirect:
            r = httpx.post(self._meta()["registration_endpoint"], json={
                "client_name": self.kliens_nev,
                "redirect_uris": [redirect],
                "grant_types": ["authorization_code", "refresh_token"],
                "response_types": ["code"],
                "token_endpoint_auth_method": "none",
            }, timeout=20)
            if r.status_code >= 400:
                raise RuntimeError(f"Kliensregisztráció sikertelen [HTTP {r.status_code}]: {r.text[:500]}")
            j = r.json()
            a["kliens"] = {"client_id": j["client_id"], "client_secret": j.get("client_secret"), "redirect": redirect}
            a.pop("refresh_token", None)  # új klienshez a régi token nem jó
            self._ment()
        return a["kliens"]

    # ---------- bejelentkezés ----------
    def bejelentkezesi_url(self) -> str:
        meta, kliens = self._meta(), self._kliens()
        verifier = pysecrets.token_urlsafe(64)
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
        state = pysecrets.token_hex(16)  # csak 0-9a-f: a Kifli érzékeny a state formátumára
        fuggo = _tar()["fuggo"]
        for k in [k for k, v in fuggo.items() if time.time() - v[2] > 1800]:  # 30 percnél régebbiek törlése
            fuggo.pop(k, None)
        fuggo[state] = (self.kod, verifier, time.time())
        params = {
            "response_type": "code", "client_id": kliens["client_id"], "redirect_uri": kliens["redirect"],
            "code_challenge": challenge, "code_challenge_method": "S256", "state": state,
            "resource": meta["_resource"],
        }
        if meta["_scope"]:
            params["scope"] = meta["_scope"]
        return meta["authorization_endpoint"] + "?" + urlencode(params)

    def _token_keres(self, adat: dict) -> None:
        meta, kliens = self._meta(), self._kliens()
        adat = {**adat, "client_id": kliens["client_id"], "resource": meta["_resource"]}
        if kliens.get("client_secret"):
            adat["client_secret"] = kliens["client_secret"]
        r = httpx.post(meta["token_endpoint"], data=adat, timeout=20)
        if r.status_code >= 400:
            raise RuntimeError(f"Token kérés sikertelen [HTTP {r.status_code}]: {r.text[:500]}")
        j = r.json()
        a = self._allapot
        a["access_token"] = j["access_token"]
        a["lejar"] = time.time() + int(j.get("expires_in", 3600)) - 60
        if j.get("refresh_token") and j["refresh_token"] != a.get("refresh_token"):
            a["refresh_token"] = j["refresh_token"]
            self._ment()

    def kod_csere(self, code: str, verifier: str) -> None:
        self._token_keres({"grant_type": "authorization_code", "code": code,
                           "redirect_uri": self._kliens()["redirect"], "code_verifier": verifier})

    # ---------- használat ----------
    def token(self) -> str | None:
        a = self._allapot
        if a.get("access_token") and time.time() < a.get("lejar", 0):
            return a["access_token"]
        if a.get("refresh_token"):
            try:
                self._token_keres({"grant_type": "refresh_token", "refresh_token": a["refresh_token"]})
                return a["access_token"]
            except Exception:
                a.pop("refresh_token", None)
                self._ment()
        a.pop("access_token", None)
        return None

    def bejelentkezve(self) -> bool:
        return self.token() is not None

    def kijelentkezes(self) -> None:
        for k in ("access_token", "refresh_token", "lejar"):
            self._allapot.pop(k, None)
        self._ment()


def _feldolgoz(qp: dict) -> str:
    """Közös: code/state/error paraméterekből token csere. Visszaad: ✅/❌ üzenet."""
    fuggo = _tar()["fuggo"].pop(qp.get("state", ""), None)
    if "error" in qp:
        return f"❌ A bejelentkezés nem sikerült: {qp.get('error')} {qp.get('error_description', '')}"
    if not qp.get("code"):
        return "❌ A bemásolt címben nincs belépési kód (code=…)."
    if not fuggo:
        return "❌ Lejárt vagy ismeretlen bejelentkezési kérés – nyomd meg újra a Belépés gombot."
    from . import bolt  # körkörös import elkerülése
    kod, verifier, _ = fuggo
    try:
        bolt(kod).oauth.kod_csere(qp["code"], verifier)
        return f"✅ Sikeres bejelentkezés: {bolt(kod).nev}."
    except Exception as e:
        return f"❌ {e}"


def visszahivas_kezelese() -> str | None:
    """Ha az app URL-jében OAuth visszahívás van (nem-localhost redirect esetén), elvégzi a cserét."""
    qp = st.query_params
    if "state" not in qp or ("code" not in qp and "error" not in qp):
        return None
    uzenet = _feldolgoz({k: qp.get(k) for k in ("code", "state", "error", "error_description") if k in qp})
    st.query_params.clear()
    return uzenet


def beillesztett_cim(cim: str) -> str:
    """A localhost-ra visszairányított, címsorból bemásolt URL feldolgozása."""
    from urllib.parse import parse_qs
    qs = urlsplit(cim.strip()).query or cim.strip().lstrip("?")
    qp = {k: v[0] for k, v in parse_qs(qs).items()}
    return _feldolgoz(qp)
