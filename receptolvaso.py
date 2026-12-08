"""Recept beolvasása PDF-ből vagy képből (fotó, szkennelt oldal, képernyőkép) – Claude-dal.

Kimenet: receptek listája (egy fájlban több recept is lehet), a receptek_db mezőivel.
Kézírásnál jobb a Sonnet: Secretsben IMPORT_MODEL = "claude-sonnet-5-5".
"""
import base64
import mimetypes

import anthropic
import streamlit as st

import receptek_db

ALAP_MODELL = "claude-haiku-5-5"

RECEPT_SEMA = {
    "type": "object",
    "properties": {
        "cim": {"type": "string"},
        "kategoria": {"type": "string", "enum": receptek_db.KATEGORIAK},
        "leiras": {"type": "string", "description": "1-2 mondatos rövid leírás"},
        "adag": {"type": ["integer", "null"], "description": "hány személyre/adagra"},
        "ido_perc": {"type": ["integer", "null"], "description": "teljes elkészítési idő percben (becsülheted)"},
        "hozzavalok": {"type": "array", "items": {"type": "object", "properties": {
            "nev": {"type": "string"}, "mennyiseg": {"type": "string", "description": "pl. '50 dkg', '2 ek', 'ízlés szerint'"}},
            "required": ["nev"]}},
        "lepesek": {"type": "array", "items": {"type": "string"}, "description": "elkészítés lépésenként"},
        "cimkek": {"type": "array", "items": {"type": "string"},
                   "description": "pl. leves, főétel, sütemény, vegetáriánus, gyors, ünnepi"},
        "jegyzet": {"type": "string", "description": "tippek, változatok, kézírásos megjegyzések"},
    },
    "required": ["cim", "kategoria", "hozzavalok", "lepesek"],
}

ESZKOZ = {
    "name": "receptek_rogzitese",
    "description": "A dokumentumban talált recept(ek) rögzítése strukturáltan.",
    "input_schema": {"type": "object", "properties": {
        "receptek": {"type": "array", "items": RECEPT_SEMA}}, "required": ["receptek"]},
}

UTASITAS = """KÖTELEZŐEN a receptek_rogzitese eszközt hívd meg. Olvasd ki a recepteket ebből a dokumentumból vagy képből, és rögzítsd a receptek_rogzitese eszközzel.
- Magyarul rögzíts; ha idegen nyelvű, fordítsd le, a mértékegységeket hagyd meg.
- A hozzávalókat egyenként, mennyiséggel együtt add meg; a lépéseket a forrás sorrendjében.
- Kézírásnál, ha valami olvashatatlan, írj [?]-t, és a jegyzetben jelezd.
- Ha az idő vagy az adag nincs megadva, becsüld meg, és a jegyzetben írd: „becsült”.
- Ne találj ki hozzávalót vagy lépést, ami nincs a forrásban.
- Ha a képen étel látszik, de recept nincs, adj egy receptet a cim mezőben az étel nevével, és a jegyzetben írd: „csak fotó alapján”."""


def _blokk(adat: bytes, fajlnev: str) -> dict:
    tipus = mimetypes.guess_type(fajlnev)[0] or ""
    if tipus == "application/pdf" or fajlnev.lower().endswith(".pdf"):
        return {"type": "document", "source": {"type": "base64", "media_type": "application/pdf",
                                                "data": base64.b64encode(adat).decode()}}
    kep, tipus = receptek_db.kep_kicsinyit(adat, max_px=1800, minoseg=88)
    return {"type": "image", "source": {"type": "base64", "media_type": tipus,
                                        "data": base64.b64encode(kep).decode()}}


def beolvas(fajlok: list[tuple[bytes, str]], megjegyzes: str = "") -> list[dict]:
    """fajlok: [(bájtok, fájlnév)] – pl. egy recept több oldala. Visszaad: receptek listája."""
    tartalom = [_blokk(adat, nev) for adat, nev in fajlok]
    szoveg = UTASITAS + (f"\n\nA felhasználó megjegyzése: {megjegyzes}" if megjegyzes else "")
    tartalom.append({"type": "text", "text": szoveg})
    client = anthropic.Anthropic(api_key=st.secrets["ANTHROPIC_API_KEY"])
    resp = client.messages.create(
        model=st.secrets.get("IMPORT_MODEL", ALAP_MODELL),
        max_tokens=8000,
        tools=[ESZKOZ],
        tool_choice={"type": "auto"},  # kényszerített eszköz nem fér össze a gondolkodással
        messages=[{"role": "user", "content": tartalom}],
    )
    for b in resp.content:
        if b.type == "tool_use" and b.name == ESZKOZ["name"]:
            return list(b.input.get("receptek") or [])
    return []


# ---------- beolvasás weboldal-linkből ----------
import html as _html
import ipaddress
import json
import re
import socket
from urllib.parse import urlsplit

try:
    import httpx
except ImportError:
    import httpx2 as httpx

_UA = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0) AppleWebKit/605.1.15 (KHTML, like Gecko) "
                     "Version/17.0 Safari/605.1.15", "Accept-Language": "hu-HU,hu;q=0.9,en;q=0.5"}


def _biztonsagos_url(url: str) -> str:
    url = url.strip()
    if not re.match(r"^https?://", url, re.I):
        url = "https://" + url
    host = urlsplit(url).hostname or ""
    if not host or host == "localhost":
        raise ValueError("Érvénytelen link.")
    try:  # belső hálózati címet nem kérünk le
        for info in socket.getaddrinfo(host, None):
            ip = ipaddress.ip_address(info[4][0])
            if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
                raise ValueError("Ez a link nem tölthető le.")
    except socket.gaierror:
        raise ValueError("A weboldal nem található.")
    return url


def _jsonld_receptek(oldal: str) -> list[dict]:
    """schema.org Recipe objektumok a lap JSON-LD blokkjaiból."""
    talalt = []

    def bejar(x):
        if isinstance(x, list):
            for y in x:
                bejar(y)
        elif isinstance(x, dict):
            tipus = x.get("@type")
            tipusok = tipus if isinstance(tipus, list) else [tipus]
            if "Recipe" in tipusok:
                talalt.append(x)
            for k in ("@graph", "mainEntity", "itemListElement"):
                if k in x:
                    bejar(x[k])

    for blokk in re.findall(r'<script[^>]+application/ld\+json[^>]*>(.*?)</script>', oldal, re.S | re.I):
        try:
            bejar(json.loads(blokk.strip()))
        except Exception:
            continue
    return talalt


def _kep_url(recept_ld: dict, oldal: str) -> str | None:
    kep = recept_ld.get("image") if recept_ld else None
    if isinstance(kep, list) and kep:
        kep = kep[0]
    if isinstance(kep, dict):
        kep = kep.get("url")
    if isinstance(kep, str) and kep.startswith("http"):
        return kep
    m = re.search(r'<meta[^>]+property=["\']og:image["\'][^>]+content=["\']([^"\']+)', oldal, re.I)
    return m.group(1) if m else None


def _szoveg(oldal: str) -> str:
    oldal = re.sub(r"<(script|style|noscript|svg|nav|footer|header)[^>]*>.*?</\1>", " ", oldal, flags=re.S | re.I)
    oldal = re.sub(r"<br\s*/?>|</p>|</li>|</h\d>|</div>", "\n", oldal, flags=re.I)
    oldal = _html.unescape(re.sub(r"<[^>]+>", " ", oldal))
    sorok = [re.sub(r"\s+", " ", s).strip() for s in oldal.splitlines()]
    return "\n".join(s for s in sorok if s)


def linkbol(url: str, megjegyzes: str = "") -> tuple[list[dict], bytes | None]:
    """Recept(ek) egy weboldalról. Visszaad: (receptek, ételfotó bájtjai vagy None)."""
    url = _biztonsagos_url(url)
    r = httpx.get(url, headers=_UA, timeout=25, follow_redirects=True)
    r.raise_for_status()
    oldal = r.text
    ld = _jsonld_receptek(oldal)
    if ld:  # tömör, géppel olvasható recept – ebből strukturálunk
        forras = json.dumps([{k: v for k, v in x.items() if k in (
            "name", "description", "recipeIngredient", "recipeInstructions", "recipeYield", "totalTime",
            "cookTime", "prepTime", "recipeCategory", "recipeCuisine", "keywords")} for x in ld], ensure_ascii=False)
        bemenet = f"Weboldal: {url}\nA lap géppel olvasható recept-adatai (JSON-LD):\n{forras[:30000]}"
    else:
        bemenet = f"Weboldal: {url}\nA lap szövege:\n{_szoveg(oldal)[:40000]}"
    szoveg = UTASITAS + "\n- Az idő ISO formátumú lehet (pl. PT1H30M = 90 perc)." + \
        (f"\n\nA felhasználó megjegyzése: {megjegyzes}" if megjegyzes else "")
    client = anthropic.Anthropic(api_key=st.secrets["ANTHROPIC_API_KEY"])
    resp = client.messages.create(
        model=st.secrets.get("IMPORT_MODEL", ALAP_MODELL), max_tokens=8000, tools=[ESZKOZ],
        tool_choice={"type": "auto"},
        messages=[{"role": "user", "content": f"{bemenet}\n\n{szoveg}"}],
    )
    receptek = []
    for b in resp.content:
        if b.type == "tool_use" and b.name == ESZKOZ["name"]:
            receptek = list(b.input.get("receptek") or [])
    for rec in receptek:
        rec["forras"] = url
    kep = None
    if receptek and (kep_url := _kep_url(ld[0] if ld else {}, oldal)):
        try:
            kr = httpx.get(_biztonsagos_url(kep_url), headers=_UA, timeout=20, follow_redirects=True)
            if kr.status_code == 200 and kr.headers.get("content-type", "").startswith("image/"):
                kep = kr.content
        except Exception:
            kep = None
    return receptek, kep


# ---------- meglévő receptek besorolása ----------
def besorol(receptek: list[dict]) -> dict[str, str]:
    """{recept_id: kategória} a cím, leírás és hozzávalók alapján (egy hívás az összesre)."""
    if not receptek:
        return {}
    lista = [{"id": r["id"], "cim": r["cim"], "leiras": (r.get("leiras") or "")[:200],
              "hozzavalok": [h.get("nev") for h in (r.get("hozzavalok") or [])][:15]} for r in receptek]
    eszkoz = {"name": "besorolas", "description": "Receptek kategóriába sorolása.",
              "input_schema": {"type": "object", "properties": {"besorolas": {"type": "array", "items": {
                  "type": "object", "properties": {"id": {"type": "string"},
                                                   "kategoria": {"type": "string", "enum": receptek_db.KATEGORIAK}},
                  "required": ["id", "kategoria"]}}}, "required": ["besorolas"]}}
    client = anthropic.Anthropic(api_key=st.secrets["ANTHROPIC_API_KEY"])
    resp = client.messages.create(
        model=st.secrets.get("IMPORT_MODEL", ALAP_MODELL), max_tokens=4000, tools=[eszkoz],
        tool_choice={"type": "auto"},
        messages=[{"role": "user", "content": "KÖTELEZŐEN a besorolas eszközt hívd meg: sorold be mindegyik receptet "
                   "a legjobban illő kategóriába.\n" + json.dumps(lista, ensure_ascii=False)}],
    )
    for b in resp.content:
        if b.type == "tool_use" and b.name == "besorolas":
            return {x["id"]: x["kategoria"] for x in b.input.get("besorolas") or []
                    if x.get("kategoria") in receptek_db.KATEGORIAK}
    return {}
