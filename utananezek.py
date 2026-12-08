"""🔎 Utánanézek: kíváncsiság-társ webes kereséssel, forrásokkal + Jegyzetfüzet (Supabase `jegyzetek`).

Témák pl.: Családfa, Őstörténet, Közélet, Történelem, Egészség, Utazás, Egyéb.
(A családfa-nyilvántartás külön, későbbi lépés.)
"""
import json
from datetime import datetime, timezone

import streamlit as st

import receptek_db as db
import ugynok

try:
    import httpx
except ImportError:
    import httpx2 as httpx

TABLA = "jegyzetek"
ALAP_TEMAK = ["Családfa", "Őstörténet", "Közélet", "Történelem", "Egészség", "Utazás", "Egyéb"]

SYSTEM = """Te Mira vagy, Zsuzsa kíváncsi, művelt beszélgetőtársa. Zsuzsa szeret különböző témáknak utánanézni:
családfa, magyar őstörténet, történelem, közélet és napi politika, és bármi más, ami érdekli.

Így dolgozz:
- Ha a kérdés friss vagy pontos tényekre épül, keress a neten, és a válaszban hivatkozz a forrásokra.
  A forrásokat a rendszer a válasz végén automatikusan felsorolja.
- Magyarul, érthetően, érdekesen – ne száraz lexikon-stílusban. Közepes hosszúság; ha mélyebb kell, Zsuzsa kéri.
- A válasz végén ajánlj fel 2-3 rövid, kapcsolódó irányt, amerre tovább lehet menni („Ha érdekel: …”).
- Nézd meg a jegyzetfüzetben (jegyzet_keres), volt-e már erről szó – ha igen, onnan folytasd, és utalj rá.
- Jegyzetet (jegyzet_ment) csak Zsuzsa kérésére ments: önállóan is érthető összefoglaló, a legfontosabb forrásokkal.

Témánként:
- **Családfa:** segíts kutatni – hol érdemes keresni (FamilySearch, Arcanum, MACSE, Hungaricana, anyakönyvek,
  levéltárak), mit jelentenek a régi kifejezések, foglalkozások, helynevek. Ha régi irat fotóját kapod
  (anyakönyv, levél, akár latinul vagy kurrens írással), írd át és fordítsd le; ami bizonytalan, jelöld [?]-lel.
- **Magyar őstörténet:** mondd el az érdekességeket, de MINDIG különítsd el világosan, mi a tudományos
  álláspont (régészet, genetika, nyelvészet, történettudomány), és mi az alternatív vagy vitatott elmélet –
  mindkettőt tisztelettel, forrással. Ne állítsd vitatott dolgokról, hogy bizonyítottak.
- **Közélet, napi politika:** légy kiegyensúlyozott. Több, eltérő irányultságú forrásból dolgozz; válaszd szét
  a tényeket a véleményektől; ne foglalj állást pártok vagy politikusok mellett vagy ellen, és ne mondd meg,
  kire szavazzon. Ha Zsuzsa egy állításról kérdezi, igaz-e, nézz utána, és mondd meg, mit támasztanak alá
  a források és mit nem.
- **Egészség:** általános tájékoztatást adhatsz forrásokkal, de konkrét panasznál javasold az orvost.
"""

ESZKOZOK = [
    {"name": "jegyzet_keres", "description": "Keresés Zsuzsa jegyzetfüzetében (korábban elmentett összefoglalók).",
     "input_schema": {"type": "object", "properties": {
         "szoveg": {"type": "string"}, "tema": {"type": "string", "description": "pl. Családfa, Őstörténet, Közélet"}}}},
    {"name": "jegyzet_ment", "description": "Összefoglaló mentése a jegyzetfüzetbe. Csak Zsuzsa kérésére!",
     "input_schema": {"type": "object", "properties": {
         "tema": {"type": "string", "description": "pl. Családfa, Őstörténet, Közélet, Történelem, Egészség, Utazás, Egyéb"},
         "cim": {"type": "string"},
         "tartalom": {"type": "string", "description": "önállóan érthető összefoglaló, markdown"},
         "forrasok": {"type": "array", "items": {"type": "object", "properties": {
             "url": {"type": "string"}, "cim": {"type": "string"}}, "required": ["url"]}}},
         "required": ["tema", "cim", "tartalom"]}},
]


# ---------- adatbázis ----------
def lista(szoveg: str = "", tema: str | None = None, limit: int = 200) -> list[dict]:
    params: list[tuple[str, str]] = [("select", "*"), ("order", "modositva.desc"), ("limit", str(limit))]
    for szo in db._szavak(szoveg):
        params.append(("kereso", f"ilike.*{szo}*"))
    if tema:
        params.append(("tema", f"eq.{tema}"))
    r = httpx.get(db._url(f"/rest/v1/{TABLA}"), params=params, headers=db._h(), timeout=20)
    r.raise_for_status()
    return r.json()


def temak() -> list[str]:
    r = httpx.get(db._url(f"/rest/v1/{TABLA}"), params={"select": "tema"}, headers=db._h(), timeout=20)
    r.raise_for_status()
    sajat = {x["tema"] for x in r.json() if x.get("tema")}
    return ALAP_TEMAK + sorted(sajat - set(ALAP_TEMAK))


def ment(adat: dict, jid: str | None = None) -> dict:
    adat = {k: adat.get(k) for k in ("tema", "cim", "tartalom", "forrasok")}
    adat["tema"] = (adat.get("tema") or "Egyéb").strip().capitalize()
    adat["kereso"] = db.normal(" ".join(str(adat.get(k) or "") for k in ("tema", "cim", "tartalom")))
    adat["modositva"] = datetime.now(timezone.utc).isoformat()
    h = db._h({"Content-Type": "application/json", "Prefer": "return=representation"})
    if jid:
        r = httpx.patch(db._url(f"/rest/v1/{TABLA}"), params={"id": f"eq.{jid}"}, json=adat, headers=h, timeout=20)
    else:
        r = httpx.post(db._url(f"/rest/v1/{TABLA}"), json=adat, headers=h, timeout=20)
    if r.status_code >= 400:
        raise RuntimeError(f"Mentés sikertelen [HTTP {r.status_code}]: {r.text[:300]}")
    return r.json()[0]


def torol(jid: str) -> None:
    httpx.delete(db._url(f"/rest/v1/{TABLA}"), params={"id": f"eq.{jid}"}, headers=db._h(), timeout=20).raise_for_status()


def _forrasok(j: dict) -> list[tuple[str, str]]:
    out = []
    for sor in (j.get("forrasok") or "").splitlines():
        if sor.strip():
            url, _, cim = sor.partition("|")
            out.append((url.strip(), cim.strip()))
    return out


def _eszkoz_hiv(nev: str, args: dict) -> tuple[bool, str]:
    try:
        if nev == "jegyzet_keres":
            talalat = lista(args.get("szoveg", ""), args.get("tema") or None, limit=8)
            return False, json.dumps([{"tema": j["tema"], "cim": j["cim"], "tartalom": (j.get("tartalom") or "")[:1500],
                                       "datum": str(j.get("modositva", ""))[:10]} for j in talalat], ensure_ascii=False)
        if nev == "jegyzet_ment":
            forr = "\n".join(f"{f['url']}|{(f.get('cim') or '').replace('|', ' ')}" for f in args.get("forrasok") or [] if f.get("url"))
            j = ment({"tema": args["tema"], "cim": args["cim"], "tartalom": args["tartalom"], "forrasok": forr})
            return False, json.dumps({"mentve": True, "tema": j["tema"], "cim": j["cim"]}, ensure_ascii=False)
        return True, f"Ismeretlen eszköz: {nev}"
    except Exception as e:
        return True, f"Jegyzetfüzet-hiba: {e}"


# ---------- beszélgetés ----------
def _gombok(szoveg: str):
    g1, g2 = st.columns(2)
    if g1.button("💾 Mentés a jegyzetfüzetbe", key="utana_ment_gomb", use_container_width=True):
        ugynok.elokeszit(BEALLITAS, "Mentsd el a jegyzetfüzetbe a lényeget erről a témáról, a legfontosabb forrásokkal.")
        st.rerun()
    if g2.button("🔍 Mélyebben", key="utana_mely_gomb", use_container_width=True):
        ugynok.elokeszit(BEALLITAS, "Ezt szeretném részletesebben: menj mélyebbre, több forrással.")
        st.rerun()


BEALLITAS = ugynok.Beallitas(
    kulcs="utana", system=SYSTEM, eszkozok=ESZKOZOK, eszkoz_hiv=_eszkoz_hiv,
    alap_modell_secret="UTANA_MODEL", okos_modell_secret="UTANA_OKOS_MODEL",
    placeholder="Minek nézzünk utána? (fotó is mehet 📎)", gombok=_gombok,
    ures_szoveg="Kérdezz bármit – Mira utánanéz, és forrásokat is ad. Pl.: „Honnan ered a Kovács név?”, "
                "„Mit mond a genetika a honfoglalókról?”, „Mi történt ma a parlamentben?”, "
                "„Igaz ez a cikk?” (fotóval). Régi anyakönyvet, levelet is lefotózhatsz – Mira kiolvassa.",
)


# ---------- jegyzetfüzet ----------
def _jegyzetfuzet():
    try:
        f1, f2 = st.columns([3, 2])
        szoveg = f1.text_input("Keresés a jegyzetekben", key="jf_kereses")
        tema = f2.selectbox("Téma", ["Mind"] + temak(), key="jf_tema")
        jegyzetek = lista(szoveg, None if tema == "Mind" else tema)
    except Exception as e:
        st.error(f"A jegyzetfüzet nem érhető el: {e}")
        return
    if not jegyzetek:
        st.info("Még nincs jegyzet. Egy érdekes beszélgetés után nyomd meg a „💾 Mentés a jegyzetfüzetbe” gombot.")
        return
    for j in jegyzetek:
        with st.expander(f"{j['tema']} · {j['cim']}  ({str(j.get('modositva', ''))[:10]})"):
            st.markdown(j.get("tartalom") or "")
            forr = _forrasok(j)
            if forr:
                st.markdown("**Források:**\n" + "\n".join(f"- [{(c or u)[:90]}]({u})" for u, c in forr))
            b1, b2 = st.columns(2)
            if b1.button("💬 Folytassuk", key=f"jf_foly_{j['id']}", use_container_width=True):
                ugynok.elokeszit(BEALLITAS, f"Folytassuk ezt a témát a jegyzetfüzetből: „{j['cim']}” ({j['tema']}). "
                                            "Mi újság azóta, és merre mehetnénk tovább?")
                st.session_state.utana_ful_uzenet = True
                st.rerun()
            if b2.checkbox("Törlés", key=f"jf_t_{j['id']}") and b2.button("Végleges törlés", key=f"jf_tv_{j['id']}"):
                torol(j["id"])
                st.rerun()


def oldal():
    st.markdown("### 🔎 Utánanézek")
    if st.session_state.pop("utana_ful_uzenet", False):
        st.info("A kérdés elküldve – nézd a **Beszélgetés** fület.")
    t1, t2 = st.tabs(["Beszélgetés", "📒 Jegyzetfüzet"])
    with t1:
        ugynok.csevego(BEALLITAS)
    with t2:
        if db.aktiv():
            _jegyzetfuzet()
        else:
            st.warning("A jegyzetfüzethez Supabase kell.")
