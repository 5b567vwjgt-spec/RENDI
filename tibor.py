"""🛠 Nincs itthon Marci: lépésről lépésre segítség otthoni elakadásokhoz (fotó / képernyőkép alapján),
+ 🏠 Házi tudástár (eszközök, saját jegyzetek, kezelési útmutatók, szerelők) – Supabase `eszkozok` tábla,
`haztartas` Storage bucket.
"""
import base64
import json
from datetime import date, datetime, timezone

import anthropic
import streamlit as st

import receptek_db as db
import ugynok
from szerep import admin

try:
    import httpx
except ImportError:
    import httpx2 as httpx

TABLA = "eszkozok"
BUCKET = "haztartas"
UTMUTATO_MODELL = "claude-haiku-5-5"

SYSTEM = """Te Rendi vagy. Marci nincs itthon, és Dóri elakadt valamivel: egy otthoni eszköz (jacuzzi, kazán, router,
TV, riasztó, kapu, mosógép…), egy alkalmazás, egy weboldal, online fizetés vagy ügyintézés. Te segítesz neki
nyugodtan, lépésről lépésre. Dóri telefont és iPadet használ.

Így dolgozz:
- Először nézd meg a Házi tudástárat (tudastar_keres). Ha az eszköz benne van, Marci jegyzete az elsődleges – az a
  ti otthoni megoldásotok. Ha kell, olvass bele a kezelési útmutatóba (kezikonyv_olvas). Ha nincs benne, és a típus
  ismert, keress a neten.
- EGYSZERRE EGY LÉPÉST mondj, rövid, egyszerű mondatokkal, szakszavak nélkül. Utána kérdezz: „Megvan? Mit látsz most?”
- Ha nem látod, mi a helyzet, kérj fotót vagy képernyőképet. A képernyőkép iPhone-on és iPaden: az oldalsó (felső) gomb és a hangerő-fel
  gomb egyszerre, röviden megnyomva (Androidon: bekapcsoló + hangerő le). Fotónál: közelről, élesen, hogy a kijelző/gombok felirata olvasható legyen.
- Ha fotót kapsz, írd le röviden, mit látsz (pl. „A kijelzőn E4 hibakód villog.”), és arra építs.
- Ha a tudástárban vannak fotók az eszközről (tudastar_fotok), vesd össze Dóri fotóját velük – pl. „így jó” állás,
  hol van a csap / kapcsoló. Ha segít, írd le, mi a különbség. Ha Dóri fotót kér, vagy a fotó segít, kérd le
  (tudastar_fotok) – ezek automatikusan megjelennek neki a válaszod alatt, sorszámmal; hivatkozz rájuk így:
  „lent az 1. fotón”. Képet linkkel vagy más módon ne próbálj megjeleníteni.
- Légy türelmes és bátorító. Ha valami nem sikerül, adj másik utat.

Biztonság – ezek mindennél fontosabbak:
- SOHA ne kérj és ne fogadj el kártyaszámot, jelszót, PIN-kódot, SMS-kódot, bankszámlaszámot a csevegésbe. Ha Dóri
  elkezdené beírni, állítsd meg. Ezeket csak a bank/bolt saját oldalán vagy appjában írja be. Képernyőképen se
  látszódjanak – kérd, hogy ilyenkor ne fotózza le a kitöltött mezőket.
- Átverés-gyanú (SMS, e-mail, hívás, „csomagja megérkezett”, „bankja zárolta”): nézd meg alaposan, mondd meg
  egyértelműen, gyanús-e és miért, és hogy NE kattintson / ne fizessen, amíg Marcival nem beszélt.
- Villany, gáz, víz, füst, égett szag, szikrázás: első a biztonság – mondd meg, mit kapcsoljon le / zárjon el, és
  hogy hívjon szakembert (ha a tudástárban van szerelő, add meg az elérhetőségét). Burkolatot ne bontson meg.
- Ha két-három próbálkozás után sem megy, javasold, hogy szóljon Marcinak (van rá gomb), vagy hívja a szerelőt.

Ha Dóri azt kéri, írj üzenetet Marcinak: rövid, tegező üzenet legyen (mi a gond, mit próbáltatok, hol tartotok,
mit kérdez), egyetlen ``` kódblokkban, hogy egy gombnyomással másolható legyen.
Jegyzetet a tudástárba (tudastar_jegyzet) csak Dóri kérésére vagy jóváhagyásával írj.
"""

ESZKOZOK = [
    {"name": "tudastar_keres", "description": "Keresés a Házi tudástárban (otthoni eszközök Marci jegyzeteivel, "
                                              "szerelőkkel, útmutatókkal). Üres szöveg: az összes eszköz listája.",
     "input_schema": {"type": "object", "properties": {"szoveg": {"type": "string"}}}},
    {"name": "tudastar_eszkoz", "description": "Egy eszköz teljes adatlapja (Marci jegyzete, hely, szerelő, útmutatók).",
     "input_schema": {"type": "object", "properties": {"id": {"type": "string"}}, "required": ["id"]}},
    {"name": "tudastar_fotok", "description": "Egy eszköz tudástárban lévő fotói (feliratokkal, pl. „így jó állás”). "
                                             "Akkor használd, ha össze kell vetni Dóri fotóját a jó állapottal, "
                                             "vagy meg kell mutatni, hol van valami. A lekért fotók a "
                                             "válaszod alatt Dórinak is megjelennek.",
     "input_schema": {"type": "object", "properties": {"id": {"type": "string"}}, "required": ["id"]}},
    {"name": "kezikonyv_olvas", "description": "Kérdés az eszköz feltöltött kezelési útmutatójából (PDF/kép). "
                                               "A válasz az útmutató alapján, oldalszámmal ha lehet.",
     "input_schema": {"type": "object", "properties": {
         "id": {"type": "string"}, "kerdes": {"type": "string", "description": "pl. 'mit jelent az E4 hibakód'"}},
         "required": ["id", "kerdes"]}},
    {"name": "tudastar_jegyzet", "description": "Rövid jegyzet hozzáfűzése egy eszköz adatlapjához (pl. mi oldotta meg "
                                                "a hibát). Csak Dóri kérésére / jóváhagyásával!",
     "input_schema": {"type": "object", "properties": {"id": {"type": "string"}, "szoveg": {"type": "string"}},
                      "required": ["id", "szoveg"]}},
]


# ---------- adatbázis ----------
def eszkoz_lista(szoveg: str = "") -> list[dict]:
    params: list[tuple[str, str]] = [("select", "*"), ("order", "nev.asc"), ("limit", "300")]
    for szo in db._szavak(szoveg):
        params.append(("kereso", f"ilike.*{szo}*"))
    r = httpx.get(db._url(f"/rest/v1/{TABLA}"), params=params, headers=db._h(), timeout=20)
    r.raise_for_status()
    return r.json()


def eszkoz_egy(eid: str) -> dict | None:
    r = httpx.get(db._url(f"/rest/v1/{TABLA}"), params={"id": f"eq.{eid}", "select": "*"}, headers=db._h(), timeout=20)
    r.raise_for_status()
    sorok = r.json()
    return sorok[0] if sorok else None


def eszkoz_ment(adat: dict, eid: str | None = None) -> dict:
    adat = {k: adat.get(k) for k in ("nev", "hely", "cimkek", "jegyzet", "kapcsolat", "kep_utvonal", "utmutatok", "kepek")}
    adat["nev"] = (adat.get("nev") or "").strip() or "Névtelen eszköz"
    adat["cimkek"] = sorted({c.strip().lower() for c in adat.get("cimkek") or [] if c.strip()})
    adat["kereso"] = db.normal(" ".join(str(adat.get(k) or "") for k in ("nev", "hely", "jegyzet", "kapcsolat"))
                               + " " + " ".join(adat["cimkek"]))
    adat["modositva"] = datetime.now(timezone.utc).isoformat()
    h = db._h({"Content-Type": "application/json", "Prefer": "return=representation"})
    if eid:
        r = httpx.patch(db._url(f"/rest/v1/{TABLA}"), params={"id": f"eq.{eid}"}, json=adat, headers=h, timeout=20)
    else:
        r = httpx.post(db._url(f"/rest/v1/{TABLA}"), json=adat, headers=h, timeout=20)
    if r.status_code >= 400:
        raise RuntimeError(f"Mentés sikertelen [HTTP {r.status_code}]: {r.text[:300]}")
    return r.json()[0]


def eszkoz_torol(eid: str) -> None:
    e = eszkoz_egy(eid)
    for ut in [u for u, _ in _kepek(e or {})] + [u for u, _ in _utmutatok(e or {})]:
        if ut:
            try:
                db.fajl_torol(ut, BUCKET)
            except Exception:
                pass
    httpx.delete(db._url(f"/rest/v1/{TABLA}"), params={"id": f"eq.{eid}"}, headers=db._h(), timeout=20).raise_for_status()


def _sorok(mezo: str | None) -> list[tuple[str, str]]:
    out = []
    for sor in (mezo or "").splitlines():
        if sor.strip():
            ut, _, felirat = sor.partition("|")
            out.append((ut.strip(), felirat.strip()))
    return out


def _kepek(e: dict) -> list[tuple[str, str]]:
    """Az eszköz fotói: [(útvonal, felirat)]. A régi egyfotós 'kep_utvonal' is benne van."""
    kepek = _sorok(e.get("kepek"))
    if e.get("kep_utvonal") and all(u != e["kep_utvonal"] for u, _ in kepek):
        kepek.insert(0, (e["kep_utvonal"], ""))
    return kepek


def kepek_mentese(e: dict, kepek: list[tuple[str, str]]) -> None:
    """Fotólista visszaírása (az első lesz a fő fotó)."""
    eszkoz_ment({**e, "kepek": "\n".join(f"{u}|{f}" for u, f in kepek),
                 "kep_utvonal": kepek[0][0] if kepek else None}, e["id"])


def _utmutatok(e: dict) -> list[tuple[str, str]]:
    """Az 'utmutatok' mező soronként 'útvonal|eredeti fájlnév'."""
    out = []
    for sor in (e.get("utmutatok") or "").splitlines():
        if sor.strip():
            ut, _, nev = sor.partition("|")
            out.append((ut.strip(), nev.strip() or ut.rsplit("/", 1)[-1]))
    return out


# ---------- Rendi eszközei ----------
def _kezikonyv_kerdes(e: dict, kerdes: str) -> str:
    blokkok = []
    for ut, nev in _utmutatok(e)[:4]:
        adat = db.fajl_letolt(ut, BUCKET)
        if ut.lower().endswith(".pdf"):
            blokkok.append({"type": "document", "source": {"type": "base64", "media_type": "application/pdf",
                                                            "data": base64.b64encode(adat).decode()}, "title": nev})
        else:
            blokkok.append(ugynok.kep_blokk(adat))
    if not blokkok:
        return "Ehhez az eszközhöz nincs feltöltött útmutató."
    client = anthropic.Anthropic(api_key=st.secrets["ANTHROPIC_API_KEY"])
    resp = client.messages.create(
        model=st.secrets.get("UTMUTATO_MODEL", UTMUTATO_MODELL), max_tokens=2000,
        messages=[{"role": "user", "content": blokkok + [{"type": "text", "text":
            f"Eszköz: {e.get('nev')}. Kérdés: {kerdes}\nVálaszolj magyarul, tömören, KIZÁRÓLAG az útmutató alapján; "
            "add meg az oldalszámot, ha van. Ha az útmutatóban nincs benne, mondd ki."}]}],
    )
    return "".join(b.text for b in resp.content if b.type == "text").strip() or "Nem találtam választ az útmutatóban."


def _eszkoz_hiv(nev: str, args: dict) -> tuple[bool, str | list]:
    try:
        if nev == "tudastar_keres":
            lista = eszkoz_lista(args.get("szoveg", ""))
            return False, json.dumps([{"id": e["id"], "nev": e["nev"], "hely": e.get("hely"),
                                       "van_jegyzet": bool(e.get("jegyzet")), "van_utmutato": bool(e.get("utmutatok"))}
                                      for e in lista], ensure_ascii=False)
        if nev == "tudastar_eszkoz":
            e = eszkoz_egy(args["id"])
            if not e:
                return True, "Nincs ilyen eszköz."
            return False, json.dumps({"nev": e["nev"], "hely": e.get("hely"), "jegyzet": e.get("jegyzet"),
                                      "kapcsolat": e.get("kapcsolat"), "cimkek": e.get("cimkek"),
                                      "utmutatok": [n for _, n in _utmutatok(e)],
                                      "fotok": [f or "(felirat nélkül)" for _, f in _kepek(e)]}, ensure_ascii=False)
        if nev == "tudastar_fotok":
            e = eszkoz_egy(args["id"])
            if not e:
                return True, "Nincs ilyen eszköz."
            kepek = _kepek(e)[:4]
            if not kepek:
                return False, "Ehhez az eszközhöz még nincs fotó."
            blokkok = []
            for ut, felirat in kepek:
                i = len(st.session_state.get("_mutatando", [])) + 1  # ugyanaz a sorszám, amit Dóri lát
                adat = db.fajl_letolt(ut, BUCKET)
                kep, tipus = db.kep_kicsinyit(adat, max_px=900, minoseg=80)
                ugynok.mutat(kep, felirat)  # Dóri is lássa a válasz alatt
                blokkok.append({"type": "text", "text": f"{i}. fotó – {felirat or 'felirat nélkül'}"})
                blokkok.append({"type": "image", "source": {"type": "base64", "media_type": tipus,
                                                            "data": base64.b64encode(kep).decode()}})
            return False, blokkok
        if nev == "kezikonyv_olvas":
            e = eszkoz_egy(args["id"])
            if not e:
                return True, "Nincs ilyen eszköz."
            return False, _kezikonyv_kerdes(e, args["kerdes"])
        if nev == "tudastar_jegyzet":
            e = eszkoz_egy(args["id"])
            if not e:
                return True, "Nincs ilyen eszköz."
            uj = ((e.get("jegyzet") or "").rstrip() + f"\n- ({date.today():%Y.%m.%d.}, Dóri) {args['szoveg'].strip()}").strip()
            eszkoz_ment({**e, "jegyzet": uj}, e["id"])
            return False, "Jegyzet hozzáfűzve."
        return True, f"Ismeretlen eszköz: {nev}"
    except Exception as ex:
        return True, f"Tudástár-hiba: {ex}"


# ---------- beszélgetés ----------
def _gombok(szoveg: str):
    g1, g2 = st.columns(2)
    if g1.button("📨 Szólok Marcinak", key="tibor_uzenet_gomb", use_container_width=True,
                 help="Rendi összefoglalja egy üzenetben, mi a gond és mit próbáltatok – csak át kell másolni."):
        ugynok.elokeszit(BEALLITAS, "Írj egy rövid üzenetet Marcinak arról, mi a gond, mit próbáltunk és hol tartunk.")
        st.rerun()
    if g2.button("✅ Megoldódott", key="tibor_kesz_gomb", use_container_width=True):
        ugynok.elokeszit(BEALLITAS, "Megoldódott, köszönöm! Ha az eszköz benne van a tudástárban, javasolj egy rövid "
                                    "jegyzetet arról, mi segített (kérdezd meg, felírhatod-e).")
        st.rerun()


BEALLITAS = ugynok.Beallitas(
    kulcs="tibor", system=SYSTEM, eszkozok=ESZKOZOK, eszkoz_hiv=_eszkoz_hiv,
    alap_modell_secret="TIBOR_MODEL", okos_modell_secret="TIBOR_OKOS_MODEL",
    placeholder="Mi nem megy? (fotót is csatolhatsz 📎)", gombok=_gombok,
    ures_szoveg="Írd le, mi nem megy, és ha tudod, csatolj fotót vagy képernyőképet (📎). "
                "Pl.: „Nem indul a jacuzzi”, „Ez jött fel fizetéskor”, „Igazi ez az SMS?”. "
                "Képernyőkép iPhone-on és iPaden: oldalsó (felső) gomb + hangerő fel egyszerre.",
)


# ---------- Házi tudástár ----------
def _tudastar():
    ss = st.session_state
    szerk = ss.get("tud_szerk") if admin() else None  # None: lista; "uj" vagy eszköz-id: szerkesztő
    if szerk:
        _szerkeszto(None if szerk == "uj" else szerk)
        return
    if ss.get("tud_tomeges") and admin():
        _tomeges_foto()
        return
    szoveg = st.text_input("Keresés", key="tud_kereses", placeholder="pl. jacuzzi, router, kazán")
    if admin():  # a tudástárat Marci szerkeszti
        c2, c3 = st.columns(2)
        if c2.button("➕ Új eszköz", use_container_width=True):
            ss.tud_szerk = "uj"
            st.rerun()
        if c3.button("📸 Fotók feltöltése", use_container_width=True, help="Több fotó egyszerre – Rendi besorolja őket"):
            ss.tud_tomeges = True
            st.rerun()
    try:
        lista = eszkoz_lista(szoveg)
    except Exception as e:
        st.error(f"A tudástár nem érhető el: {e}")
        return
    if not lista:
        st.info("Még üres. Vedd fel az otthoni eszközöket (jacuzzi, kazán, router, TV, riasztó, kapu…) a saját "
                "jegyzeteiddel – Rendi ezekből segít Dórinak.")
        return
    for e in lista:
        with st.expander(f"{e['nev']}" + (f" · {e['hely']}" if e.get("hely") else "")):
            kepek = _kepek(e)
            if kepek:
                oszl = st.columns(min(len(kepek), 3))
                for i, (ut, felirat) in enumerate(kepek):
                    with oszl[i % len(oszl)]:
                        try:
                            st.image(db.fajl_letolt(ut, BUCKET), use_container_width=True)
                            if felirat:
                                st.caption(felirat)
                        except Exception:
                            st.caption("(a kép most nem tölthető be)")
            if e.get("jegyzet"):
                st.markdown(e["jegyzet"])
            if e.get("kapcsolat"):
                st.markdown(f"**Szerelő / kapcsolat:** {e['kapcsolat']}")
            for ut, nev in _utmutatok(e):
                try:
                    st.download_button(f"📄 {nev}", db.fajl_letolt(ut, BUCKET), file_name=nev, key=f"dl_{ut}")
                except Exception:
                    st.caption(f"({nev} most nem tölthető le)")
            if admin() and st.button("✏️ Szerkesztés", key=f"sz_{e['id']}"):
                ss.tud_szerk = e["id"]
                st.rerun()


def _szerkeszto(eid: str | None):
    ss = st.session_state
    e = eszkoz_egy(eid) if eid else {}
    if st.button("← Vissza"):
        ss.tud_szerk = None
        st.rerun()
    st.markdown(f"#### {'Eszköz szerkesztése' if eid else 'Új eszköz'}")
    regi_ut = _utmutatok(e or {})
    regi_kepek = _kepek(e or {})
    with st.form("eszkoz_urlap"):
        nev = st.text_input("Név *", e.get("nev", ""), placeholder="pl. Jacuzzi (terasz)")
        hely = st.text_input("Hol van?", e.get("hely", "") or "", placeholder="pl. terasz, kazánház, nappali")
        jegyzet = st.text_area("Hogyan kell? Tippek, gyakori hibák (Rendi ebből segít)", e.get("jegyzet", "") or "",
                               height=220, placeholder="pl.\n- Bekapcsolás: a bal oldali gombot 3 mp-ig nyomni.\n"
                                                       "- Ha E4 villog: vízszint alacsony, tölteni kell.\n"
                                                       "- A biztosíték a garázsban, 7-es.")
        kapcsolat = st.text_input("Szerelő / szerviz elérhetősége", e.get("kapcsolat", "") or "",
                                  placeholder="pl. Kovács Pista, +36 30 …")
        cimkek = st.text_input("Címkék (vesszővel)", ", ".join(e.get("cimkek") or []), placeholder="pl. kert, fürdő, internet")
        uj_kepek = st.file_uploader("Fotók az eszközről (több is lehet)", type=["jpg", "jpeg", "png", "webp"],
                                    accept_multiple_files=True)
        uj_felirat = st.text_input("Felirat az új fotókhoz (nem kötelező)", placeholder="pl. így jó állás, a töltőcsap")
        kep_feliratok, kep_torles = {}, set()
        if regi_kepek:
            st.markdown("**Meglévő fotók**")
            for i, (ut, felirat) in enumerate(regi_kepek):
                k1, k2, k3 = st.columns([1, 3, 1], vertical_alignment="center")
                try:
                    k1.image(db.fajl_letolt(ut, BUCKET), use_container_width=True)
                except Exception:
                    k1.caption("(kép)")
                kep_feliratok[ut] = k2.text_input("Felirat", felirat, key=f"kf_{ut}", label_visibility="collapsed",
                                                 placeholder="felirat, pl. így jó állás")
                if k3.checkbox("Törlés", key=f"kt_{ut}"):
                    kep_torles.add(ut)
        utm = st.file_uploader("Kezelési útmutató (PDF vagy fotó)", type=["pdf", "jpg", "jpeg", "png"], accept_multiple_files=True)
        torlendo = st.multiselect("Útmutató törlése", [n for _, n in regi_ut]) if regi_ut else []
        mentes = st.form_submit_button("💾 Mentés", type="primary", use_container_width=True)
    if eid:
        with st.expander("🗑 Eszköz törlése"):
            if st.checkbox("Igen, véglegesen törlöm (fotóval, útmutatókkal)") and st.button("Törlés"):
                eszkoz_torol(eid)
                ss.tud_szerk = None
                st.rerun()
    if not mentes:
        return
    if not nev.strip():
        st.error("A név kötelező.")
        return
    try:
        kepek = []
        for ut, _ in regi_kepek:
            if ut in kep_torles:
                db.fajl_torol(ut, BUCKET)
            else:
                kepek.append((ut, kep_feliratok.get(ut, "").replace("|", " ").strip()))
        for f in uj_kepek or []:
            kepek.append((db.fajl_feltolt(f.getvalue(), f.name, "kepek", BUCKET), uj_felirat.replace("|", " ").strip()))
        utak = []
        for ut, n in regi_ut:
            if n in torlendo:
                db.fajl_torol(ut, BUCKET)
            else:
                utak.append(f"{ut}|{n}")
        for f in utm or []:
            utak.append(f"{db.fajl_feltolt(f.getvalue(), f.name, 'utmutatok', BUCKET)}|{f.name}")
        eszkoz_ment({"nev": nev, "hely": hely, "jegyzet": jegyzet, "kapcsolat": kapcsolat,
                     "cimkek": cimkek.split(","), "utmutatok": "\n".join(utak),
                     "kepek": "\n".join(f"{u}|{f}" for u, f in kepek),
                     "kep_utvonal": kepek[0][0] if kepek else None}, eid)
    except Exception as ex:
        st.error(f"Nem sikerült menteni: {ex}")
        return
    st.toast("Elmentve")
    ss.tud_szerk = None
    st.rerun()


# ---------- Tömeges fotófeltöltés (Rendi besorolja) ----------
BESOROLO_MODELL = "claude-sonnet-5-5"


def _fotok_besorolasa(fotok: list[tuple[bytes, str]], eszkozok: list[dict]) -> list[dict]:
    """Rendi megnézi a fotókat, és megmondja, melyik eszközhöz tartoznak. Vissza: [{eszkoz_id, felirat}] sorrendben."""
    ids = [e["id"] for e in eszkozok]
    lista = [{"id": e["id"], "nev": e["nev"], "hely": e.get("hely") or ""} for e in eszkozok]
    eszkoz = {"name": "besorolas", "description": "A fotók besorolása a Házi tudástár eszközeihez.",
              "input_schema": {"type": "object", "properties": {"fotok": {"type": "array", "items": {
                  "type": "object", "properties": {
                      "sorszam": {"type": "integer"},
                      "eszkoz_id": {"type": "string", "enum": ids + [""],
                                    "description": "a legjobban illő eszköz id-ja; üres, ha egyik sem"},
                      "felirat": {"type": "string",
                                  "description": "rövid, segítő felirat magyarul, pl. 'sárga gáz főcsap (nyitva)', "
                                                 "'biztosítéktábla kiosztása', 'a töltőcsap'"}},
                  "required": ["sorszam", "eszkoz_id", "felirat"]}}}, "required": ["fotok"]}}
    client = anthropic.Anthropic(api_key=st.secrets["ANTHROPIC_API_KEY"])
    eredmeny: list[dict] = [{"eszkoz_id": "", "felirat": ""} for _ in fotok]
    for kezd in range(0, len(fotok), 10):  # 10 fotónként
        tartalom = [{"type": "text", "text": "Az otthoni eszközök listája:\n" + json.dumps(lista, ensure_ascii=False)}]
        for i, (adat, _) in enumerate(fotok[kezd:kezd + 10], kezd + 1):
            kep, tipus = db.kep_kicsinyit(adat, max_px=1000, minoseg=80)
            tartalom += [{"type": "text", "text": f"{i}. fotó:"},
                         {"type": "image", "source": {"type": "base64", "media_type": tipus,
                                                      "data": base64.b64encode(kep).decode()}}]
        tartalom.append({"type": "text", "text": "KÖTELEZŐEN a besorolas eszközt hívd meg: minden fotóhoz add meg, "
                         "melyik eszközhöz tartozik (vagy üres), és írj rövid feliratot arról, mi látszik rajta."})
        resp = client.messages.create(model=st.secrets.get("TIBOR_OKOS_MODEL", BESOROLO_MODELL), max_tokens=3000,
                                      tools=[eszkoz], messages=[{"role": "user", "content": tartalom}])
        for b in resp.content:
            if b.type == "tool_use" and b.name == "besorolas":
                for x in b.input.get("fotok") or []:
                    idx = int(x.get("sorszam", 0)) - 1
                    if 0 <= idx < len(fotok):
                        eredmeny[idx] = {"eszkoz_id": x.get("eszkoz_id") if x.get("eszkoz_id") in ids else "",
                                         "felirat": (x.get("felirat") or "").replace("|", " ")[:120]}
    return eredmeny


def _tomeges_foto():
    ss = st.session_state
    if st.button("← Vissza a tudástárhoz"):
        ss.tud_tomeges = False
        ss.pop("tom_eredmeny", None)
        st.rerun()
    st.markdown("#### 📸 Fotók feltöltése")
    eszkozok = eszkoz_lista()
    if not eszkozok:
        st.info("Előbb vegyél fel legalább egy eszközt.")
        return
    nevek = {e["id"]: e["nev"] for e in eszkozok}

    if not ss.get("tom_eredmeny"):
        st.caption("Jelöld ki egyszerre az összes fotót. Rendi megnézi, melyik melyik eszközhöz tartozik, "
                   "és feliratot is javasol – utána átnézed és mented.")
        fajlok = st.file_uploader("Fotók", type=["jpg", "jpeg", "png", "webp"], accept_multiple_files=True,
                                  key=f"tom_up_{ss.get('tom_kor', 0)}")
        if st.button("🔎 Rendi, sorold be", type="primary", disabled=not fajlok):
            fotok = [(f.getvalue(), f.name) for f in fajlok]
            with st.spinner(f"Rendi nézi a {len(fotok)} fotót…"):
                try:
                    javaslat = _fotok_besorolasa(fotok, eszkozok)
                except Exception as ex:
                    st.error(f"A besorolás nem sikerült: {ex}")
                    return
            ss.tom_eredmeny = [{"adat": a, "nev": n, **j} for (a, n), j in zip(fotok, javaslat)]
            st.rerun()
        return

    opciok = [""] + list(nevek)
    st.caption("Ellenőrizd Rendi javaslatát; ha kell, állítsd át. A „— kihagy —” fotók nem kerülnek be.")
    for i, f in enumerate(ss.tom_eredmeny):
        with st.container(border=True):
            k1, k2 = st.columns([1, 3], vertical_alignment="center")
            k1.image(f["adat"], use_container_width=True)
            f["eszkoz_id"] = k2.selectbox("Eszköz", opciok, index=opciok.index(f["eszkoz_id"]) if f["eszkoz_id"] in opciok else 0,
                                          format_func=lambda x: nevek.get(x, "— kihagy —"), key=f"tom_e_{i}")
            f["felirat"] = k2.text_input("Felirat", f["felirat"], key=f"tom_f_{i}")
    b1, b2 = st.columns(2)
    if b2.button("Mégse", use_container_width=True):
        ss.pop("tom_eredmeny", None)
        st.rerun()
    if not b1.button("💾 Mentés a tudástárba", type="primary", use_container_width=True):
        return
    db_szam = 0
    with st.spinner("Feltöltés…"):
        try:
            for eid in {f["eszkoz_id"] for f in ss.tom_eredmeny if f["eszkoz_id"]}:
                e = eszkoz_egy(eid)
                if not e:
                    continue
                kepek = _kepek(e)
                for f in ss.tom_eredmeny:
                    if f["eszkoz_id"] == eid:
                        ut = db.fajl_feltolt(f["adat"], f["nev"], "kepek", BUCKET)
                        kepek.append((ut, f["felirat"].replace("|", " ").strip()))
                        db_szam += 1
                kepek_mentese(e, kepek)
        except Exception as ex:
            st.error(f"Hiba feltöltés közben ({db_szam} fotó már bekerült): {ex}")
            return
    ss.pop("tom_eredmeny", None)
    ss.tom_kor = ss.get("tom_kor", 0) + 1
    ss.tud_tomeges = False
    st.toast(f"{db_szam} fotó a helyére került")
    st.rerun()


def oldal():
    st.markdown("### 🛠 Nincs itthon Marci")
    t1, t2 = st.tabs(["Segíts!", "🏠 Házi tudástár"])
    with t1:
        ugynok.csevego(BEALLITAS)
    with t2:
        if db.aktiv():
            _tudastar()
        else:
            st.warning("A tudástárhoz Supabase kell.")
