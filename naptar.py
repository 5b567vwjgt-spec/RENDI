"""📅 Családi naptár: Rendi teendői és időpontjai naptárként – az Apple Naptárral összekötve.

Hogyan jut el az iPhone-ra?
- Minden változáskor elkészül egy szabványos naptárfájl (.ics), ami a Supabase egy nyilvános, de
  kitalálhatatlan nevű helyére kerül (pl. …/naptar/<32 véletlen karakter>.ics).
- Az iPhone / iPad / Mac erre „előfizet”, és magától frissíti (iPhone-on kb. 15 percenként–óránként).
- Egyirányú: ami Rendinél van, az megjelenik az Apple Naptárban. Az Apple Naptárban felvett
  eseményeket Rendi nem látja – azokat Rendinek kell elmondani.
"""
import secrets
from datetime import date, datetime, timedelta

import streamlit as st

try:
    import httpx
except ImportError:
    import httpx2 as httpx

import receptek_db as db
import tarolo

BUCKET = "naptar"
TOKEN_KULCS = "haz:naptar"
NAPTAR_NEV = "Rendi – családi naptár"


# ---------- link (token) ----------
def _token(uj: bool = False) -> str:
    adat = None if uj else tarolo.olvas(TOKEN_KULCS)
    if adat and adat.get("token"):
        return adat["token"]
    regi = (tarolo.olvas(TOKEN_KULCS) or {}).get("token") if uj else None
    token = secrets.token_hex(16)
    tarolo.ir(TOKEN_KULCS, {"token": token})
    if regi:  # a régi link azonnal megszűnik
        try:
            db.fajl_torol(f"{regi}.ics", BUCKET)
        except Exception:
            pass
    return token


def https_cim() -> str:
    return db._url(f"/storage/v1/object/public/{BUCKET}/{_token()}.ics")


def webcal_cim() -> str:
    return "webcal://" + https_cim().split("://", 1)[1]


def uj_link() -> None:
    _token(uj=True)


# ---------- .ics készítése ----------
def _esc(s: str) -> str:
    return (s or "").replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


def _sor(s: str) -> str:
    """RFC 5545: 75 bájtnál hosszabb sorok tördelése."""
    b = s.encode("utf-8")
    if len(b) <= 75:
        return s
    darabok, akt = [], ""
    for ch in s:
        if len((akt + ch).encode("utf-8")) > (75 if not darabok else 74):
            darabok.append(akt)
            akt = ch
        else:
            akt += ch
    darabok.append(akt)
    return "\r\n ".join(darabok)


def _ido(s: str | None) -> tuple[int, int] | None:
    try:
        o, p = (s or "").strip().replace(".", ":").split(":")[:2]
        return int(o), int(p)
    except (ValueError, IndexError):
        return None


def ics(teendok: list[dict]) -> str:
    most = datetime.utcnow().strftime("%Y%m%dT%H%M%SZ")
    hatar = f"{date.today() - timedelta(days=60):%Y-%m-%d}"
    sorok = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Rendi//Csaladi naptar//HU", "CALSCALE:GREGORIAN",
             "METHOD:PUBLISH", f"X-WR-CALNAME:{NAPTAR_NEV}", "X-WR-TIMEZONE:Europe/Budapest",
             "REFRESH-INTERVAL;VALUE=DURATION:PT15M", "X-PUBLISHED-TTL:PT15M"]
    for t in teendok:
        if not t.get("datum") or t.get("datum", "") < hatar:
            continue
        if t.get("kesz") and t.get("tipus") != "esemeny":
            continue  # elvégzett teendő nem kell a naptárba
        try:
            d = date.fromisoformat(t["datum"][:10])
        except ValueError:
            continue
        cim = t["szoveg"] + (f" ({t['kinek']})" if t.get("kinek") and t["kinek"] != "közös" else "")
        sorok += ["BEGIN:VEVENT", f"UID:{t['id']}@rendi", f"DTSTAMP:{most}", _sor(f"SUMMARY:{_esc(cim)}")]
        ido = _ido(t.get("ido"))
        if ido:
            kezd = datetime(d.year, d.month, d.day, *ido)
            vege = kezd + timedelta(minutes=int(t.get("hossz_perc") or 60))
            sorok += [f"DTSTART:{kezd:%Y%m%dT%H%M%S}", f"DTEND:{vege:%Y%m%dT%H%M%S}",
                      "BEGIN:VALARM", "ACTION:DISPLAY", _sor(f"DESCRIPTION:{_esc(cim)}"),
                      f"TRIGGER:-PT{int(t.get('emlekeztet_perc') or 60)}M", "END:VALARM"]
        else:
            sorok += [f"DTSTART;VALUE=DATE:{d:%Y%m%d}", f"DTEND;VALUE=DATE:{d + timedelta(days=1):%Y%m%d}",
                      "BEGIN:VALARM", "ACTION:DISPLAY", _sor(f"DESCRIPTION:{_esc(cim)}"),
                      "TRIGGER:PT9H", "END:VALARM"]  # aznap reggel 9-kor
        if t.get("helyszin"):
            sorok.append(_sor(f"LOCATION:{_esc(t['helyszin'])}"))
        megj = [x for x in (t.get("megjegyzes"), f"Felvette: {t.get('felvette')}" if t.get("felvette") else None) if x]
        if megj:
            sorok.append(_sor(f"DESCRIPTION:{_esc(' · '.join(megj))}"))
        sorok.append("END:VEVENT")
    sorok.append("END:VCALENDAR")
    return "\r\n".join(sorok) + "\r\n"


# ---------- feltöltés ----------
def _bucket_letrehoz() -> None:
    r = httpx.post(db._url("/storage/v1/bucket"), json={"id": BUCKET, "name": BUCKET, "public": True},
                   headers=db._h({"Content-Type": "application/json"}), timeout=20)
    if r.status_code >= 400 and "already exists" not in r.text.lower() and r.status_code != 409:
        raise RuntimeError(f"Naptár-tároló létrehozása sikertelen [HTTP {r.status_code}]: {r.text[:200]}")


def frissit(teendok: list[dict]) -> None:
    """Az .ics újraírása (minden teendő-változás után hívódik). Hibát nem dob tovább."""
    try:
        if not (db.aktiv() and tarolo.aktiv()):
            return
        tartalom = ics(teendok).encode("utf-8")
        utvonal = f"/storage/v1/object/{BUCKET}/{_token()}.ics"
        fej = db._h({"Content-Type": "text/calendar; charset=utf-8", "x-upsert": "true",
                     "cache-control": "max-age=60"})
        r = httpx.post(db._url(utvonal), content=tartalom, headers=fej, timeout=20)
        if r.status_code >= 400 and ("bucket" in r.text.lower() and "not found" in r.text.lower()):
            _bucket_letrehoz()
            r = httpx.post(db._url(utvonal), content=tartalom, headers=fej, timeout=20)
        r.raise_for_status()
        st.session_state.pop("_naptar_hiba", None)
    except Exception as e:
        st.session_state["_naptar_hiba"] = str(e)[:300]
