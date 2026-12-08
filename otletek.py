"""💡 Ötletek: problémamegoldó Mira (Haiku, „Okosabb Mira” kapcsolóval Sonnet) + Ötletfüzet (Supabase `otletek`).

Secrets (opcionális): OTLET_MODEL (alap: claude-haiku-5-5), OTLET_OKOS_MODEL (alap: claude-sonnet-5-5),
WEB_SEARCH_TOOL (alap: web_search_20250305).
"""
import json
from datetime import datetime, timezone

import streamlit as st

import receptek_db as db  # közös Supabase-segédek (_url, _h, normal, _szavak, kep_kicsinyit)
import ugynok

try:
    import httpx
except ImportError:
    import httpx2 as httpx

TABLA = "otletek"
STATUSZOK = ["ötlet", "bevált", "nem vált be"]

SYSTEM = """Te Mira vagy, Zsuzsa ötletadó segítője. Zsuzsa bármilyen hétköznapi problémával jöhet
(háztartás, javítás, kert, szervezés, ajándék, gyerek, állat, ügyintézés, emberi helyzetek…), és megoldási ötletet vár.

Így dolgozz:
1. Ha a jó válaszhoz tényleg hiányzik valami lényeges, előbb tegyél fel 1-2 rövid kérdést – különben ne kérdezz.
2. Nézd meg az ötletfüzetben (otletfuzet_keres), volt-e már hasonló, és mi vált be / mi nem – ezt vedd figyelembe.
3. Adj 2-3 KÜLÖNBÖZŐ megoldást (pl. gyors és olcsó / alapos / kreatív – vagy ami a helyzethez illik). Mindegyiknél röviden:
   **mit kell tenni** (lépések), **mi kell hozzá**, **kb. idő és költség**, **kockázat/buktató**.
4. A végén mondd meg, te melyiket választanád és miért (1-2 mondat).
5. Ha fotót kapsz, nézd meg alaposan, és arra építs.

Szabályok:
- Magyarul, tömören, gyakorlatiasan. Ne prédikálj, ne ismételd a kérdést.
- Villany, gáz, egészség, gyógyszer, statika, jogi tét: mondd ki egyértelműen, ha szakember kell, és ne adj veszélyes útmutatót.
- Ha friss információ számít (árak, termékek, szolgáltatók, aktuális szabályok), használd a webes keresést, és nevezd meg a forrást.
- Ötletfüzetbe (otletfuzet_ment) csak akkor ments, ha Zsuzsa kéri; a mentett szöveg legyen önállóan is érthető.
- Ha anyagot kell venni, ajánld fel, hogy a vásárlós Mira megkeresi és kosárba teszi (ott van egy gomb erre).
"""

ESZKOZOK = [
    {"name": "otletfuzet_keres", "description": "Korábban elmentett problémák és megoldások keresése (állapottal: ötlet/bevált/nem vált be).",
     "input_schema": {"type": "object", "properties": {"szoveg": {"type": "string"}}, "required": ["szoveg"]}},
    {"name": "otletfuzet_ment", "description": "A megbeszélt probléma és a választott megoldás mentése az ötletfüzetbe. Csak Zsuzsa kérésére!",
     "input_schema": {"type": "object", "properties": {
         "cim": {"type": "string", "description": "rövid cím, pl. 'Vörösborfolt a kanapén'"},
         "problema": {"type": "string"},
         "megoldas": {"type": "string", "description": "a választott megoldás lépésekkel, ami kell hozzá – markdown"},
         "cimkek": {"type": "array", "items": {"type": "string"}}},
         "required": ["cim", "problema", "megoldas"]}},
]


# ---------- adatbázis ----------
def fuzet_lista(szoveg: str = "", statusz: str | None = None) -> list[dict]:
    params: list[tuple[str, str]] = [("select", "*"), ("order", "modositva.desc"), ("limit", "200")]
    for szo in db._szavak(szoveg):
        params.append(("kereso", f"ilike.*{szo}*"))
    if statusz:
        params.append(("statusz", f"eq.{statusz}"))
    r = httpx.get(db._url(f"/rest/v1/{TABLA}"), params=params, headers=db._h(), timeout=20)
    r.raise_for_status()
    return r.json()


def fuzet_ment(adat: dict, otlet_id: str | None = None) -> dict:
    adat = dict(adat)
    adat["cimkek"] = sorted({c.strip().lower() for c in adat.get("cimkek") or [] if c.strip()})
    adat["kereso"] = db.normal(" ".join(str(adat.get(k) or "") for k in ("cim", "problema", "megoldas", "jegyzet"))
                               + " " + " ".join(adat["cimkek"]))
    adat["modositva"] = datetime.now(timezone.utc).isoformat()
    h = db._h({"Content-Type": "application/json", "Prefer": "return=representation"})
    if otlet_id:
        r = httpx.patch(db._url(f"/rest/v1/{TABLA}"), params={"id": f"eq.{otlet_id}"}, json=adat, headers=h, timeout=20)
    else:
        r = httpx.post(db._url(f"/rest/v1/{TABLA}"), json=adat, headers=h, timeout=20)
    if r.status_code >= 400:
        raise RuntimeError(f"Mentés sikertelen [HTTP {r.status_code}]: {r.text[:300]}")
    return r.json()[0]


def fuzet_torol(otlet_id: str) -> None:
    httpx.delete(db._url(f"/rest/v1/{TABLA}"), params={"id": f"eq.{otlet_id}"}, headers=db._h(), timeout=20).raise_for_status()


def _eszkoz_hiv(nev: str, args: dict) -> tuple[bool, str]:
    try:
        if nev == "otletfuzet_keres":
            talalat = fuzet_lista(args.get("szoveg", ""))[:10]
            return False, json.dumps([{k: t.get(k) for k in ("cim", "problema", "megoldas", "statusz", "jegyzet")}
                                      for t in talalat], ensure_ascii=False)
        if nev == "otletfuzet_ment":
            r = fuzet_ment({"cim": args["cim"], "problema": args["problema"], "megoldas": args["megoldas"],
                            "cimkek": args.get("cimkek") or [], "statusz": "ötlet"})
            return False, json.dumps({"mentve": True, "cim": r["cim"]}, ensure_ascii=False)
        return True, f"Ismeretlen eszköz: {nev}"
    except Exception as e:
        return True, f"Ötletfüzet-hiba: {e}"


# ---------- beszélgetés (közös motor) ----------
def _vasarlashoz(szoveg: str):
    st.session_state.elokeszitett_kerdes = (
        "Az Ötletek oldalon ezt a megoldást kaptam. Keresd meg a boltban, ami ehhez kell, "
        f"kérdezd meg, mi van már itthon, és jóváhagyás után tedd kosárba:\n\n{szoveg[:2500]}")
    st.session_state.ugras = "mira"


def _gombok(szoveg: str):
    g1, g2 = st.columns(2)
    if g1.button("💾 Mentés az ötletfüzetbe", key="otlet_ment_gomb", use_container_width=True):
        ugynok.elokeszit(BEALLITAS, "Mentsd el az ötletfüzetbe a megbeszélt problémát és a legjobb megoldást.")
        st.rerun()
    g2.button("🛒 Ami kell hozzá → vásárlás", key="otlet_vasar_gomb", use_container_width=True,
              on_click=_vasarlashoz, args=(szoveg,))


BEALLITAS = ugynok.Beallitas(
    kulcs="otlet", system=SYSTEM, eszkozok=ESZKOZOK, eszkoz_hiv=_eszkoz_hiv,
    alap_modell_secret="OTLET_MODEL", okos_modell_secret="OTLET_OKOS_MODEL",
    placeholder="Mi a gond? Miben segítsek?", gombok=_gombok,
    ures_szoveg="Írd le a problémát – akár fotóval együtt (📎). Pl.: „Vörösboros lett a világos kanapé”, "
                "„Mit vegyek anyunak 70. születésnapjára?”, „Hogyan szervezzem meg a kamrát?”",
)


def _beszelgetes():
    ugynok.csevego(BEALLITAS)


def _fuzet():
    try:
        f1, f2 = st.columns([3, 2])
        szoveg = f1.text_input("Keresés az ötletfüzetben", key="fuzet_kereses")
        st_szuro = f2.selectbox("Állapot", ["Mind"] + STATUSZOK, key="fuzet_statusz")
        lista = fuzet_lista(szoveg, None if st_szuro == "Mind" else st_szuro)
    except Exception as e:
        st.error(f"Az ötletfüzet nem érhető el: {e}")
        return
    if not lista:
        st.info("Még nincs mentett ötlet. Egy jó megoldás után nyomd meg a „💾 Mentés az ötletfüzetbe” gombot.")
        return
    jel = {"ötlet": "💡", "bevált": "✅", "nem vált be": "❌"}
    for o in lista:
        with st.expander(f"{jel.get(o.get('statusz'), '💡')} {o['cim']}"):
            st.markdown(f"**Probléma:** {o.get('problema') or ''}")
            st.markdown(o.get("megoldas") or "")
            u1, u2 = st.columns([2, 3])
            uj_st = u1.selectbox("Állapot", STATUSZOK, index=STATUSZOK.index(o.get("statusz") or "ötlet"), key=f"st_{o['id']}")
            jegyzet = u2.text_input("Jegyzet (mi vált be, mi nem)", o.get("jegyzet") or "", key=f"jg_{o['id']}")
            b1, b2 = st.columns(2)
            if b1.button("Mentés", key=f"fm_{o['id']}", use_container_width=True):
                fuzet_ment({**{k: o.get(k) for k in ("cim", "problema", "megoldas", "cimkek")},
                            "statusz": uj_st, "jegyzet": jegyzet}, o["id"])
                st.toast("Mentve")
                st.rerun()
            if b2.checkbox("Törlés", key=f"ft_{o['id']}") and b2.button("Végleges törlés", key=f"ftv_{o['id']}"):
                fuzet_torol(o["id"])
                st.rerun()


def oldal():
    st.markdown("### 💡 Ötletek")
    t1, t2 = st.tabs(["Beszélgetés", "📒 Ötletfüzet"])
    with t1:
        _beszelgetes()
    with t2:
        if db.aktiv():
            _fuzet()
        else:
            st.warning("Az ötletfüzethez Supabase kell.")
