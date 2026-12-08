"""Szakácskönyv adatréteg: Supabase tábla (receptek) + Storage bucket (receptek).

Recept mezők: id, cim, leiras, adag, ido_perc, hozzavalok [{nev, mennyiseg}], lepesek [str],
cimkek [str], jegyzet, forras, kep_utvonal, eredeti_utvonal, kedvenc, kereso, letrehozva, modositva.
A `kereso` mező ékezet nélküli, kisbetűs szöveg – ezen fut a keresés.
"""
import io
import mimetypes
import re
import unicodedata
import uuid
from datetime import datetime, timezone

import streamlit as st

try:
    import httpx
except ImportError:
    import httpx2 as httpx

TABLA = "receptek"
BUCKET = "receptek"
KATEGORIAK = ["Levesek", "Előételek", "Főételek", "Köretek", "Saláták", "Szószok, mártások",
              "Sütemények, desszertek", "Kenyér, pékáru", "Reggeli", "Italok", "Befőttek, tartósítás", "Egyéb"]
MEZOK = ("cim", "kategoria", "leiras", "adag", "ido_perc", "hozzavalok", "lepesek", "cimkek", "jegyzet",
         "forras", "kep_utvonal", "eredeti_utvonal", "kedvenc")


def aktiv() -> bool:
    return bool(st.secrets.get("SUPABASE_URL") and st.secrets.get("SUPABASE_KEY"))


def _url(utvonal: str) -> str:
    return st.secrets["SUPABASE_URL"].rstrip("/") + utvonal


def _h(extra: dict | None = None) -> dict:
    return {"apikey": st.secrets["SUPABASE_KEY"], **(extra or {})}


def normal(szoveg: str) -> str:
    """Kisbetű, ékezet nélkül – kereséshez."""
    s = unicodedata.normalize("NFKD", (szoveg or "").lower())
    return "".join(c for c in s if not unicodedata.combining(c))


def _szavak(szoveg: str) -> list[str]:
    """Keresőszavak – csak betű és szám marad, hogy a PostgREST-szűrő ne törjön el."""
    return [w for w in re.sub(r"[^a-z0-9]+", " ", normal(szoveg)).split() if len(w) >= 2]


def _kereso_szoveg(r: dict) -> str:
    reszek = [r.get("cim", ""), r.get("kategoria", "") or "", r.get("leiras", ""), " ".join(r.get("cimkek") or []),
              " ".join(h.get("nev", "") for h in r.get("hozzavalok") or []), r.get("jegyzet", "")]
    return normal(" ".join(p for p in reszek if p))


def _tisztit(r: dict) -> dict:
    adat = {k: r[k] for k in MEZOK if k in r}
    adat["cim"] = (adat.get("cim") or "").strip() or "Névtelen recept"
    adat["hozzavalok"] = [
        {"nev": str(h.get("nev", "")).strip(), "mennyiseg": str(h.get("mennyiseg", "") or "").strip()}
        for h in (adat.get("hozzavalok") or []) if str(h.get("nev", "")).strip()
    ]
    adat["lepesek"] = [str(x).strip() for x in (adat.get("lepesek") or []) if str(x).strip()]
    adat["cimkek"] = sorted({str(c).strip().lower() for c in (adat.get("cimkek") or []) if str(c).strip()})
    for k in ("adag", "ido_perc"):
        if k in adat:
            try:
                adat[k] = int(adat[k]) if adat[k] not in (None, "") else None
            except (TypeError, ValueError):
                adat[k] = None
    if "kategoria" in adat and adat["kategoria"] not in KATEGORIAK:
        adat["kategoria"] = None
    adat["kereso"] = _kereso_szoveg(adat)
    adat["modositva"] = datetime.now(timezone.utc).isoformat()
    return adat


# ---------- receptek ----------
def lista(szoveg: str = "", max_ido: int | None = None, cimke: str | None = None,
          csak_kedvenc: bool = False, limit: int = 200, kategoria: str | None = None) -> list[dict]:
    params: list[tuple[str, str]] = [("select", "*"), ("order", "kedvenc.desc,modositva.desc"),
                                     ("limit", str(limit))]
    for szo in _szavak(szoveg):
        params.append(("kereso", f"ilike.*{szo}*"))
    if max_ido:
        params.append(("ido_perc", f"lte.{int(max_ido)}"))
    if cimke:
        params.append(("cimkek", f"cs.{{{cimke.strip().lower()}}}"))
    if csak_kedvenc:
        params.append(("kedvenc", "is.true"))
    if kategoria:
        params.append(("kategoria", f"eq.{kategoria}"))
    r = httpx.get(_url(f"/rest/v1/{TABLA}"), params=params, headers=_h(), timeout=20)
    r.raise_for_status()
    return r.json()


def osszetevokbol(osszetevok: list[str], max_ido: int | None = None, limit: int = 10) -> list[dict]:
    """Receptek, amelyekben a megadott összetevők közül minél több szerepel (legjobb elöl)."""
    szavak = [" ".join(_szavak(o)) for o in osszetevok]
    szavak = [s for s in szavak if s]
    if not szavak:
        return []
    params: list[tuple[str, str]] = [("select", "*"), ("limit", "300"),
                                     ("or", "(" + ",".join(f"kereso.ilike.*{s.split()[0]}*" for s in szavak) + ")")]
    if max_ido:
        params.append(("ido_perc", f"lte.{int(max_ido)}"))
    r = httpx.get(_url(f"/rest/v1/{TABLA}"), params=params, headers=_h(), timeout=20)
    r.raise_for_status()
    eredmeny = []
    for rec in r.json():
        hv = normal(" ".join(h.get("nev", "") for h in rec.get("hozzavalok") or []))
        talalt = [s for s in szavak if s in hv or s.split()[0] in hv]
        if talalt:
            rec["_talalat"] = len(talalt)
            rec["_hianyzik"] = len(rec.get("hozzavalok") or []) - len(talalt)
            eredmeny.append(rec)
    eredmeny.sort(key=lambda x: (-x["_talalat"], x["_hianyzik"], x.get("ido_perc") or 999))
    return eredmeny[:limit]


def egy(recept_id: str) -> dict | None:
    r = httpx.get(_url(f"/rest/v1/{TABLA}"), params={"id": f"eq.{recept_id}", "select": "*"},
                  headers=_h(), timeout=20)
    r.raise_for_status()
    sorok = r.json()
    return sorok[0] if sorok else None


def ment(recept: dict, recept_id: str | None = None) -> dict:
    """Új recept (recept_id nélkül) vagy meglévő módosítása. Visszaadja a mentett sort."""
    adat = _tisztit(recept)
    h = _h({"Content-Type": "application/json", "Prefer": "return=representation"})
    if recept_id:
        r = httpx.patch(_url(f"/rest/v1/{TABLA}"), params={"id": f"eq.{recept_id}"}, json=adat, headers=h, timeout=20)
    else:
        r = httpx.post(_url(f"/rest/v1/{TABLA}"), json=adat, headers=h, timeout=20)
    if r.status_code >= 400:
        raise RuntimeError(f"Mentés sikertelen [HTTP {r.status_code}]: {r.text[:300]}")
    return r.json()[0]


def kategoriat_allit(recept_id: str, kategoria: str) -> None:
    rec = egy(recept_id)
    if rec:
        ment({**rec, "kategoria": kategoria}, recept_id)  # a keresőszöveg is frissül


def besorolatlanok() -> list[dict]:
    r = httpx.get(_url(f"/rest/v1/{TABLA}"), params={"kategoria": "is.null", "select": "*"}, headers=_h(), timeout=20)
    r.raise_for_status()
    return r.json()


def kedvenc(recept_id: str, ertek: bool) -> None:
    httpx.patch(_url(f"/rest/v1/{TABLA}"), params={"id": f"eq.{recept_id}"}, json={"kedvenc": ertek},
                headers=_h({"Content-Type": "application/json"}), timeout=20).raise_for_status()


def torol(recept_id: str) -> None:
    rec = egy(recept_id)
    if rec:
        for ut in (rec.get("kep_utvonal"), rec.get("eredeti_utvonal")):
            if ut:
                try:
                    fajl_torol(ut)
                except Exception:
                    pass
    httpx.delete(_url(f"/rest/v1/{TABLA}"), params={"id": f"eq.{recept_id}"}, headers=_h(), timeout=20).raise_for_status()


def osszes_cimke() -> list[str]:
    r = httpx.get(_url(f"/rest/v1/{TABLA}"), params={"select": "cimkek"}, headers=_h(), timeout=20)
    r.raise_for_status()
    return sorted({c for sor in r.json() for c in (sor.get("cimkek") or [])})


# ---------- fájlok (Storage) ----------
def kep_kicsinyit(adat: bytes, max_px: int = 1600, minoseg: int = 85) -> tuple[bytes, str]:
    """Nagy fotók kicsinyítése JPEG-be (iPad-fotók több MB-osak)."""
    from PIL import Image, ImageOps

    kep = Image.open(io.BytesIO(adat))
    kep = ImageOps.exif_transpose(kep)
    if kep.mode not in ("RGB", "L"):
        kep = kep.convert("RGB")
    kep.thumbnail((max_px, max_px))
    ki = io.BytesIO()
    kep.save(ki, format="JPEG", quality=minoseg, optimize=True)
    return ki.getvalue(), "image/jpeg"


def fajl_feltolt(adat: bytes, fajlnev: str, mappa: str, bucket: str = BUCKET) -> str:
    """Feltölt a bucketbe, visszaadja az útvonalat (pl. kepek/<uuid>.jpg)."""
    kit = (fajlnev.rsplit(".", 1)[-1] if "." in fajlnev else "bin").lower()
    tipus = mimetypes.guess_type(fajlnev)[0] or "application/octet-stream"
    if tipus.startswith("image/"):
        adat, tipus = kep_kicsinyit(adat)
        kit = "jpg"
    utvonal = f"{mappa}/{uuid.uuid4().hex}.{kit}"
    r = httpx.post(_url(f"/storage/v1/object/{bucket}/{utvonal}"), content=adat,
                   headers=_h({"Content-Type": tipus, "x-upsert": "true"}), timeout=60)
    if r.status_code >= 400:
        raise RuntimeError(f"Fájlfeltöltés sikertelen [HTTP {r.status_code}]: {r.text[:300]}")
    return utvonal


@st.cache_data(ttl=3600, show_spinner=False, max_entries=200)
def fajl_letolt(utvonal: str, bucket: str = BUCKET) -> bytes:
    r = httpx.get(_url(f"/storage/v1/object/{bucket}/{utvonal}"), headers=_h(), timeout=60)
    r.raise_for_status()
    return r.content


def fajl_torol(utvonal: str, bucket: str = BUCKET) -> None:
    httpx.request("DELETE", _url(f"/storage/v1/object/{bucket}"), json={"prefixes": [utvonal]},
                  headers=_h({"Content-Type": "application/json"}), timeout=20).raise_for_status()
