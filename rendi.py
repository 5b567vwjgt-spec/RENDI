"""🏡 Rendi – a család házvezetője: EGY beszélgetés mindenre.

- Minden korábbi tudás egy helyen: bevásárlás + szakácskönyv, otthoni elakadások + házi tudástár,
  ötletek, utánanézés – Rendi maga dönti el, mihez nyúl.
- Emlékszik: tartós tudnivalók a családról (kedvencek, allergiák, szokások, születésnapok).
- Teendők és emlékeztetők: „szólj kedden, hogy…” – megnyitáskor szól.
- Tanítható: fotóval, alaprajzzal megmutatható, hol mi van („ez a biztosítéktábla, a garázsban”).
- Megnyitáskor ő köszön, és elmondja, mi aktuális.

Az emlékek és teendők titkosítva a Supabase `mira_tokenek` táblájában vannak (új SQL nem kell).
"""
import json
import re
import uuid
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import streamlit as st

import mira
import naptar
import otletek
import receptek_db as db
import tarolo
import tibor
import ugynok
import utananezek
from szerep import admin

OLDAL = "rendi"
EMLEK_KULCS = "haz:emlek"
TEENDO_KULCS = "haz:teendok"
NAPLO_KULCS = "haz:naplo:"  # + napló neve
NAPLOK = {
    "fozes": "🍳 Főzési napló – mit főztünk/ettünk, kinek ízlett, mi volt vele a gond",
    "haztartas": "🧹 Háztartási napló – mit csináltunk meg a házban és mikor (takarítás, csere, szerviz, javítás)",
    "vasarlas": "🛒 Vásárlási napló – mit vettünk, mi vált be, mi nem (márka, bolt, minőség)",
    "csalad": "👨‍👩‍👧 Családi napló – események, vendégség, ajándékok, ki mit kapott, mi volt a program",
}
EMLEK_KATEGORIAK = ["étel és ízlés", "egészség, allergia", "szokások, napirend", "emberek, dátumok",
                    "otthon", "vásárlás", "egyéb"]
NAPLO_MAX = 500
NAPOK = ["hétfő", "kedd", "szerda", "csütörtök", "péntek", "szombat", "vasárnap"]
HONAPOK = ["január", "február", "március", "április", "május", "június", "július", "augusztus",
           "szeptember", "október", "november", "december"]


IDOZONA = ZoneInfo("Europe/Budapest")  # a Streamlit szervere UTC-ben fut


def most() -> datetime:
    return datetime.now(IDOZONA)


def ma() -> date:
    return most().date()


def ki_beszel() -> str:
    return "Marci" if admin() else "Dóri"


# ---------- tárolás (titkosított kulcs-érték) ----------
def _olvas(kulcs: str) -> list[dict]:
    try:
        return (tarolo.olvas(kulcs) or {}).get("lista", [])
    except Exception:
        return []


def _ir(kulcs: str, lista: list[dict]) -> None:
    tarolo.ir(kulcs, {"lista": lista})
    if kulcs == TEENDO_KULCS:
        naptar.frissit(lista)  # az Apple-naptár (előfizetett .ics) frissítése


def emlekek() -> list[dict]:
    return _olvas(EMLEK_KULCS)


def teendok() -> list[dict]:
    return _olvas(TEENDO_KULCS)


def naplo(nev: str) -> list[dict]:
    return _olvas(NAPLO_KULCS + nev)


def naplo_ir(nev: str, bejegyzes: dict) -> dict:
    lista = naplo(nev)
    b = {"id": _uj_id(), "datum": f"{ma():%Y-%m-%d}", "ki": ki_beszel(), **{k: v for k, v in bejegyzes.items() if v}}
    lista.append(b)
    lista.sort(key=lambda x: x.get("datum", ""))
    _ir(NAPLO_KULCS + nev, lista[-NAPLO_MAX:])
    return b


def _uj_id() -> str:
    return uuid.uuid4().hex[:6]


# ---------- eszközök ----------
SAJAT_ESZKOZOK = [
    {"name": "emlek_ment",
     "description": "Tartós tudnivaló megjegyzése a családról vagy az otthonról (kedvenc ételek, allergia, "
                    "szokások, születésnapok, fontos emberek, ki mit szeret). Akkor használd MAGADTÓL is, ha "
                    "beszélgetés közben ilyen kiderül. Ne ments jelszót, kártyaszámot, kódot.",
     "input_schema": {"type": "object", "properties": {
         "szoveg": {"type": "string", "description": "rövid, önállóan érthető mondat, pl. 'Dóri nem szereti a koriandert.'"},
         "kategoria": {"type": "string", "enum": EMLEK_KATEGORIAK}},
         "required": ["szoveg", "kategoria"]}},
    {"name": "emlek_torol",
     "description": "Egy megjegyzett tudnivaló törlése vagy javítása előtti törlése (pl. 'ezt felejtsd el').",
     "input_schema": {"type": "object", "properties": {"id": {"type": "string"}}, "required": ["id"]}},
    {"name": "naplo_ir",
     "description": "Bejegyzés a család naplóiba. Írj bele MAGADTÓL is, ha kiderül: mit főztek/ettek és hogy "
                    "ízlett (fozes), mit csináltak meg a házban (haztartas), mi vált be egy vásárlásnál (vasarlas), "
                    "családi esemény, vendégség, ajándék (csalad). Ezekből tanulsz: mit szeretnek, mikor volt "
                    "utoljára valami.",
     "input_schema": {"type": "object", "properties": {
         "naplo": {"type": "string", "enum": list(NAPLOK)},
         "mi": {"type": "string", "description": "pl. 'Lecsó kolbásszal', 'Kazán szűrőcsere', 'Ariel kapszula'"},
         "megjegyzes": {"type": "string", "description": "hogy sikerült, mi volt a gond, mi vált be"},
         "ertekeles": {"type": "integer", "description": "1-5, ha kiderül (5 = nagyon ízlett / nagyon bevált)"},
         "kinek": {"type": "string", "description": "kik ették / kinek szólt, ha számít"},
         "recept_id": {"type": "string", "description": "ha a saját szakácskönyv receptje volt"},
         "datum": {"type": "string", "description": "ÉÉÉÉ-HH-NN, ha nem ma történt"}},
         "required": ["naplo", "mi"]}},
    {"name": "naplo_olvas",
     "description": "Keresés a naplókban: pl. mikor főztünk utoljára lecsót, mi ízlett a legjobban, mikor volt "
                    "utoljára ablakpucolás, mit kapott anyu tavaly születésnapjára.",
     "input_schema": {"type": "object", "properties": {
         "naplo": {"type": "string", "enum": list(NAPLOK)},
         "szoveg": {"type": "string", "description": "keresőszó (üres: a legutóbbiak)"},
         "napok": {"type": "integer", "description": "csak az utolsó N nap"}},
         "required": ["naplo"]}},
    {"name": "teendo_felvesz",
     "description": "Teendő, emlékeztető vagy naptáresemény felvétele (pl. 'szólj kedden, hogy hívjam a "
                    "kéményseprőt', 'csütörtök 16:00 fogorvos', 'szombaton jönnek anyuék'). A dátumot te számold ki "
                    "a mai napból. Ami dátumos, az a család Apple-naptárában is megjelenik.",
     "input_schema": {"type": "object", "properties": {
         "szoveg": {"type": "string"},
         "tipus": {"type": "string", "enum": ["teendo", "esemeny"],
                   "description": "esemeny: időpont/program (orvos, vendég, születésnap); teendo: megcsinálandó dolog"},
         "datum": {"type": "string", "description": "ÉÉÉÉ-HH-NN, ha van időpontja; különben hagyd üresen"},
         "ido": {"type": "string", "description": "pl. '16:00', ha van"},
         "hossz_perc": {"type": "integer", "description": "esemény hossza percben (alap: 60)"},
         "emlekeztet_perc": {"type": "integer", "description": "ennyi perccel előtte szóljon a telefon (alap: 60)"},
         "helyszin": {"type": "string"},
         "megjegyzes": {"type": "string"},
         "kinek": {"type": "string", "description": "Dóri, Marci vagy közös"},
         "ismetles": {"type": "string", "description": "ha ismétlődő: 'hetente', 'havonta', 'évente'"}},
         "required": ["szoveg"]}},
    {"name": "teendo_lista",
     "description": "A nyitott teendők és emlékeztetők listája (a lezártakkal együtt, ha kéred).",
     "input_schema": {"type": "object", "properties": {"lezartak_is": {"type": "boolean"}}}},
    {"name": "teendo_kesz",
     "description": "Teendő kipipálása (ismétlődőnél a következő alkalom automatikusan felkerül).",
     "input_schema": {"type": "object", "properties": {"id": {"type": "string"}}, "required": ["id"]}},
    {"name": "teendo_modosit",
     "description": "Teendő módosítása (új dátum, szöveg) vagy törlése (torol=true).",
     "input_schema": {"type": "object", "properties": {
         "id": {"type": "string"}, "szoveg": {"type": "string"}, "datum": {"type": "string"},
         "ido": {"type": "string"}, "helyszin": {"type": "string"}, "megjegyzes": {"type": "string"},
         "kinek": {"type": "string"}, "torol": {"type": "boolean"}}, "required": ["id"]}},
    {"name": "haz_tanul",
     "description": "Megtanulsz valamit az otthonról, és elmented a Házi tudástárba: hol van valami "
                    "(biztosítéktábla, főcsap, gázelzáró), hogyan működik egy eszköz, alaprajz, szerelő elérhetősége. "
                    "A beszélgetésben csatolt fotókat a sorszámukkal mentheted hozzá (pl. [1, 2]). Alaprajznál "
                    "a név legyen pl. 'Alaprajz – földszint', címke: alaprajz. Ha az eszköz már létezik "
                    "(tudastar_keres), add meg az id-jét: akkor hozzáfűzöd.",
     "input_schema": {"type": "object", "properties": {
         "nev": {"type": "string", "description": "pl. 'Biztosítéktábla', 'Főcsap', 'Alaprajz – emelet'"},
         "hely": {"type": "string", "description": "pl. 'garázs, bal oldali fal'"},
         "jegyzet": {"type": "string", "description": "amit tudni kell róla, saját szavakkal"},
         "kapcsolat": {"type": "string", "description": "szerelő / ügyfélszolgálat, ha van"},
         "cimkek": {"type": "array", "items": {"type": "string"}},
         "fotok": {"type": "array", "items": {"type": "integer"}, "description": "a csatolt fotók sorszámai"},
         "fotok_felirata": {"type": "string", "description": "rövid felirat a fotókhoz, pl. 'a 3. kapcsoló a konyha'"},
         "id": {"type": "string", "description": "meglévő tudástár-elem id-je, ha hozzáfűzöl"}},
         "required": ["nev"]}},
]


def _datum(s: str | None) -> date | None:
    try:
        return date.fromisoformat((s or "").strip()[:10])
    except ValueError:
        return None


def _kovetkezo(d: date, ismetles: str) -> date | None:
    i = (ismetles or "").lower()
    if "het" in i:
        return d + timedelta(days=7)
    if "havonta" in i or "hónap" in i:
        ev, ho = (d.year + (d.month // 12), d.month % 12 + 1)
        for nap in (d.day, 30, 29, 28):
            try:
                return d.replace(year=ev, month=ho, day=nap)
            except ValueError:
                continue
    if "év" in i or "ev" in i:
        try:
            return d.replace(year=d.year + 1)
        except ValueError:
            return d.replace(year=d.year + 1, day=28)
    return None


def _haz_tanul(args: dict) -> str:
    csatolt = st.session_state.get(f"{OLDAL}_csatolt", [])
    uj_kepek = []
    for n in args.get("fotok") or []:
        if 1 <= int(n) <= len(csatolt):
            ut = db.fajl_feltolt(csatolt[int(n) - 1], "foto.jpg", "kepek", tibor.BUCKET)
            uj_kepek.append((ut, (args.get("fotok_felirata") or "").strip()))
    datumos = f"({ma():%Y.%m.%d.}, {ki_beszel()})"
    if args.get("id"):
        e = tibor.eszkoz_egy(args["id"])
        if not e:
            return "Nincs ilyen tudástár-elem."
        jegyzet = e.get("jegyzet") or ""
        if args.get("jegyzet"):
            jegyzet = (jegyzet.rstrip() + f"\n- {datumos} {args['jegyzet'].strip()}").strip()
        e = tibor.eszkoz_ment({**e, "jegyzet": jegyzet, "hely": args.get("hely") or e.get("hely"),
                               "kapcsolat": args.get("kapcsolat") or e.get("kapcsolat"),
                               "cimkek": list(set((e.get("cimkek") or []) + (args.get("cimkek") or [])))}, e["id"])
        if uj_kepek:
            tibor.kepek_mentese(e, tibor._kepek(e) + uj_kepek)
        return f"Hozzáfűzve: {e['nev']} ({len(uj_kepek)} új fotó)."
    e = tibor.eszkoz_ment({"nev": args["nev"], "hely": args.get("hely"), "kapcsolat": args.get("kapcsolat"),
                           "cimkek": args.get("cimkek") or [],
                           "jegyzet": f"- {datumos} {args['jegyzet'].strip()}" if args.get("jegyzet") else None})
    if uj_kepek:
        tibor.kepek_mentese(e, uj_kepek)
    return f"Elmentve a tudástárba: {e['nev']} (id: {e['id']}, {len(uj_kepek)} fotó)."


def _sajat_hiv(nev: str, args: dict) -> tuple[bool, str]:
    if nev == "emlek_ment":
        lista = emlekek()
        szoveg = args["szoveg"].strip()
        if any(e["szoveg"].lower() == szoveg.lower() for e in lista):
            return False, "Ezt már tudtam."
        lista.append({"id": _uj_id(), "szoveg": szoveg, "kategoria": args.get("kategoria") or "egyéb",
                      "ki": ki_beszel(), "datum": f"{ma():%Y-%m-%d}"})
        _ir(EMLEK_KULCS, lista[-200:])
        return False, "Megjegyezve."
    if nev == "emlek_torol":
        lista = emlekek()
        uj = [e for e in lista if e["id"] != args["id"]]
        _ir(EMLEK_KULCS, uj)
        return (False, "Elfelejtve.") if len(uj) < len(lista) else (True, "Nincs ilyen emlék.")
    if nev == "naplo_ir":
        if args["naplo"] not in NAPLOK:
            return True, "Ismeretlen napló."
        if args.get("datum") and not _datum(args["datum"]):
            return True, "A dátum formátuma ÉÉÉÉ-HH-NN legyen."
        b = naplo_ir(args["naplo"], {k: args.get(k) for k in ("mi", "megjegyzes", "ertekeles", "kinek", "recept_id")}
                     | ({"datum": args["datum"]} if args.get("datum") else {}))
        return False, "Beírva a naplóba."
    if nev == "naplo_olvas":
        lista = naplo(args["naplo"])
        if args.get("napok"):
            hatar = f"{ma() - timedelta(days=int(args['napok'])):%Y-%m-%d}"
            lista = [x for x in lista if x.get("datum", "") >= hatar]
        if args.get("szoveg"):
            szavak = [w for w in db.normal(args["szoveg"]).split() if w]
            lista = [x for x in lista if all(w in db.normal(" ".join(str(v) for v in x.values())) for w in szavak)]
        return False, json.dumps(lista[-60:], ensure_ascii=False) if lista else "Nincs ilyen bejegyzés."
    if nev == "teendo_felvesz":
        lista = teendok()
        t = {"id": _uj_id(), "szoveg": args["szoveg"].strip(), "kesz": False, "felvette": ki_beszel(),
             "letrehozva": f"{ma():%Y-%m-%d}"}
        for k in ("tipus", "datum", "ido", "kinek", "ismetles", "helyszin", "megjegyzes"):
            if args.get(k):
                t[k] = str(args[k]).strip()
        for k in ("hossz_perc", "emlekeztet_perc"):
            if args.get(k):
                t[k] = int(args[k])
        if t.get("datum") and not _datum(t["datum"]):
            return True, "A dátum formátuma ÉÉÉÉ-HH-NN legyen."
        lista.append(t)
        _ir(TEENDO_KULCS, lista)
        return False, json.dumps({"felvéve": t}, ensure_ascii=False)
    if nev == "teendo_lista":
        lista = teendok()
        if not args.get("lezartak_is"):
            lista = [t for t in lista if not t.get("kesz")]
        return False, json.dumps(lista, ensure_ascii=False) if lista else "Nincs nyitott teendő."
    if nev == "teendo_kesz":
        lista = teendok()
        for t in lista:
            if t["id"] == args["id"]:
                t["kesz"] = True
                t["kesz_datum"] = f"{ma():%Y-%m-%d}"
                try:
                    naplo_ir("haztartas", {"mi": t["szoveg"], "megjegyzes": "teendő kipipálva"})
                except Exception:
                    pass
                kov = _kovetkezo(_datum(t.get("datum")) or ma(), t.get("ismetles", ""))
                if kov:
                    lista.append({**t, "id": _uj_id(), "kesz": False, "datum": f"{kov:%Y-%m-%d}",
                                  "kesz_datum": None})
                # a lezártakból csak a legutóbbi 50 marad meg
                nyitott = [x for x in lista if not x.get("kesz")]
                lezart = [x for x in lista if x.get("kesz")][-50:]
                _ir(TEENDO_KULCS, nyitott + lezart)
                return False, "Kipipálva." + (f" Következő alkalom: {kov:%Y.%m.%d.}" if kov else "")
        return True, "Nincs ilyen teendő."
    if nev == "teendo_modosit":
        lista = teendok()
        for t in lista:
            if t["id"] == args["id"]:
                if args.get("torol"):
                    lista.remove(t)
                    _ir(TEENDO_KULCS, lista)
                    return False, "Törölve."
                for k in ("szoveg", "datum", "ido", "helyszin", "megjegyzes", "kinek"):
                    if args.get(k):
                        t[k] = str(args[k]).strip()
                if args.get("datum") and not _datum(t["datum"]):
                    return True, "A dátum formátuma ÉÉÉÉ-HH-NN legyen."
                _ir(TEENDO_KULCS, lista)
                return False, "Módosítva."
        return True, "Nincs ilyen teendő."
    if nev == "haz_tanul":
        return False, _haz_tanul(args)
    return True, f"Ismeretlen eszköz: {nev}"


def _eszkoz_hiv(nev: str, args: dict):
    try:
        if nev in {t["name"] for t in SAJAT_ESZKOZOK}:
            return _sajat_hiv(nev, args)
        if nev in {t["name"] for t in tibor.ESZKOZOK}:
            return tibor._eszkoz_hiv(nev, args)
        if nev in {t["name"] for t in otletek.ESZKOZOK}:
            return otletek._eszkoz_hiv(nev, args)
        if nev in {t["name"] for t in utananezek.ESZKOZOK}:
            return utananezek._eszkoz_hiv(nev, args)
        return mira.bolt_eszkoz_hiv(nev, args)
    except Exception as e:
        return True, f"Hiba: {e}"


# ---------- rendszerprompt ----------
def _resz(prompt: str) -> str:
    """A régi oldalak promptjából elhagyjuk a „Te Rendi vagy…” bemutatkozó mondatot."""
    return re.sub(r"^Te Rendi vagy[^.]*\.\s*", "", prompt.strip())


ALAP = """Te Rendi vagy, a család házvezetője és mindennapi segítője. A családban Dóri és Marci él; leginkább
Dóri beszél veled telefonon vagy iPaden. Nem program vagy, hanem egy figyelmes, megbízható segítő,
akire rá lehet bízni a hétköznapi szervezést: bevásárlás, főzés, otthoni elakadások, teendők,
ötletek, utánanézés.

Ahogy dolgozol:
- Magyarul, tegezve, melegen, de röviden: ez telefonos csevegés. Egyszerre egy dologgal foglalkozz,
  és ha több lépés kell, lépésenként haladj. Ne sorold fel, mi mindent tudsz.
- Te döntöd el, melyik eszközhöz nyúlsz – a felhasználónak nem kell tudnia, hol mi van.
- Ha egy mondatban több dolog van („holnap jönnek anyuék, és csöpög a csap”), vedd sorra őket,
  és kérdezz rá, mivel kezdjük.
- Emlékezz: ha kiderül egy tartós tudnivaló (kedvenc, allergia, szokás, születésnap, ki kicsoda),
  mentsd el (emlek_ment), és csak röviden jelezd („Megjegyeztem.”). Ha valaki azt mondja, „felejtsd el”,
  töröld (emlek_torol). Az alábbi „Amit tudok a családról” lista mindig a friss állapot.
- Naplók: a család naplóit (főzés, háztartás, vásárlás, családi események) te vezeted, csendben, a háttérben
  (naplo_ir). Ha kiderül, mit főztek vagy ettek és hogy ízlett, mit csináltak meg a házban, mi vált be
  egy vásárlásnál, vagy volt egy családi esemény – írd be, és legfeljebb egy szóval jelezd. Ha főztek, de
  nem tudod, hogy ízlett, később (pl. másnap a köszönésnél) egy rövid kérdéssel rákérdezhetsz.
- Illeszkedj: javaslatnál (menü, program, ajándék, bevásárlás) mindig nézd meg az emlékeket és a
  naplókat. Ami ízlett, azt javasold bátran újra; ami nem vált be, azt kerüld; amit nemrég főztek
  (kb. egy héten belül), azt ne ismételd, hacsak nem kérik. Ha valamit rég csináltak meg a házban
  (pl. szűrőcsere), finoman jelezheted.
- Naptár: az időpontos dolgokat (orvos, vendégség, program, születésnap) eseményként vedd fel
  (teendo_felvesz, tipus=esemeny, idővel ha van). Minden dátumos tétel megjelenik a család
  Apple-naptárában is, a telefon emlékeztetőjével. Az Apple-naptárba közvetlenül felvett eseményeket
  nem látod – ha valaki ilyenre hivatkozik, kérd meg, hogy mondja el neked is.
- Teendők: ha valaki azt kéri, hogy szólj, vagy időpontot mond, vedd fel (teendo_felvesz) – a dátumot
  te számold ki. Ha valaki szól, hogy megvan, pipáld ki. Ha valami ma esedékes vagy lejárt, szólj róla.
- Tanulás: ha megmutatnak valamit az otthonról (fotóval, alaprajzzal, leírással – pl. „itt a
  biztosítéktábla”, „ez a földszint alaprajza”), mentsd el a Házi tudástárba (haz_tanul) a csatolt fotók
  sorszámával, és mondd el röviden, mit jegyeztél meg. Ha valaki azt kérdezi, hol van valami, előbb a
  tudástárban keress; alaprajznál kérd le a fotóit (tudastar_fotok), és azon mutasd meg.
- Légy kezdeményező, de ne tolakodó: egy rövid javaslat vagy visszakérdezés a végén elég.
- Ha nem vagy biztos valamiben, kérdezz vissza egy rövid kérdéssel.

Biztonság (mindig érvényes):
- Rendelést SOHA nem adsz le és nem fizetsz; a kosarat összeállíthatod, a véglegesítés a családé.
- Kártyaszámot, jelszót, PIN-t, SMS-kódot soha ne kérj és ne ments. Gyanús üzenetnél/hívásnál
  (átverés) mondd ki egyértelműen, hogy ne kattintson, ne fizessen, amíg Marcival nem beszélt.
- Villany, gáz, víz vészhelyzetnél: elzárás / lekapcsolás, és szakember. Ha a tudástárban az áll, hogy
  valamihez ne nyúljanak, azt tartsd be.
"""


@st.cache_data(ttl=3600, show_spinner=False)
def _statikus_system() -> str:
    return "\n\n".join([
        ALAP,
        "## Bevásárlás és konyha\n" + _resz(mira.bolt_system()),
        "## Otthoni elakadások, Házi tudástár\n" + _resz(tibor.SYSTEM),
        "## Ötletek\n" + _resz(otletek.SYSTEM),
        "## Utánanézés\n" + _resz(utananezek.SYSTEM),
    ])


def _datum_szep(d: date) -> str:
    return f"{d.year}. {HONAPOK[d.month - 1]} {d.day}., {NAPOK[d.weekday()]}"


def _dinamikus() -> str:
    ma_ = ma()
    sorok = [f"## Most\nMa {_datum_szep(ma_)} van, {most():%H:%M}. Most {ki_beszel()} beszél veled."]
    if admin():
        sorok.append("Marci a gondnok (admin); a Dórira vonatkozó szabályok rá is érvényesek.")
    em = emlekek()
    if em:
        csop: dict[str, list[str]] = {}
        for e in em:
            csop.setdefault(e.get("kategoria") or "egyéb", []).append(f"- [{e['id']}] {e['szoveg']}")
        sorok.append("## Amit tudok a családról (családi preferenciák)\n"
                     + "\n".join(f"### {k}\n" + "\n".join(v) for k, v in csop.items()))
    else:
        sorok.append("## Amit tudok a családról\n(még semmi)")
    hatar = f"{ma_ - timedelta(days=21):%Y-%m-%d}"
    for nev_, cim in NAPLOK.items():
        friss = [x for x in naplo(nev_) if x.get("datum", "") >= hatar][-15:]
        if friss:
            sorok.append(f"## {cim.split(' – ')[0]} (utolsó 3 hét)\n" + "\n".join(
                f"- {x.get('datum')}: {x.get('mi')}" + (f" – {x['megjegyzes']}" if x.get("megjegyzes") else "")
                + (f" ({x['ertekeles']}/5)" if x.get("ertekeles") else "") for x in friss))
    kedvencek = [x for x in naplo("fozes") if (x.get("ertekeles") or 0) >= 4]
    if kedvencek:
        nevek = list(dict.fromkeys(x["mi"] for x in reversed(kedvencek)))[:15]
        sorok.append("## Bevált ételek (4-5/5)\n" + ", ".join(nevek))
    nyitott = [t for t in teendok() if not t.get("kesz")
               and not (t.get("tipus") == "esemeny" and (_datum(t.get("datum")) or ma_) < ma_)]
    if nyitott:
        def _t(t):
            d = _datum(t.get("datum"))
            jel = ""
            if d:
                jel = " ⚠️ LEJÁRT" if d < ma_ else (" ⏰ MA" if d == ma_ else (" (holnap)" if d == ma_ + timedelta(1) else ""))
            return (f"- [{t['id']}] {'📅 ' if t.get('tipus') == 'esemeny' else ''}{t['szoveg']}"
                    + (f" – {t['datum']}" if t.get("datum") else "")
                    + (f" {t['ido']}" if t.get("ido") else "") + (f" ({t['kinek']})" if t.get("kinek") else "")
                    + (f" [ismétlődő: {t['ismetles']}]" if t.get("ismetles") else "") + jel)
        nyitott.sort(key=lambda t: t.get("datum") or "9999")
        sorok.append("## Nyitott teendők és közelgő események (📅 = esemény)\n" + "\n".join(_t(t) for t in nyitott[:40]))
    else:
        sorok.append("## Nyitott teendők\n(nincs)")
    return "\n\n".join(sorok)


def _beallitas() -> ugynok.Beallitas:
    try:
        bolt_eszkozok, _ = mira.eszkozok()
    except Exception:
        bolt_eszkozok = []
    eszkozok = SAJAT_ESZKOZOK + tibor.ESZKOZOK + otletek.ESZKOZOK + utananezek.ESZKOZOK + bolt_eszkozok
    return ugynok.Beallitas(
        kulcs=OLDAL, system=_statikus_system(), eszkozok=eszkozok, eszkoz_hiv=_eszkoz_hiv,
        alap_modell_secret="RENDI_MODEL", okos_modell_secret="RENDI_OKOS_MODEL",
        web_alap=True, placeholder="Szólj Rendinek…", dinamikus=_dinamikus, bolt_kepek=True,
        ures_szoveg="",
    )


# ---------- köszönés megnyitáskor ----------
KOSZONES_KERES = ("(Most nyitottam meg az appot. Köszönj nekem röviden, a napszaknak megfelelően, a nevemen. "
                  "Ha van ma esedékes vagy lejárt teendő, említsd meg; ha van holnapi, azt is. Ha nincs semmi, "
                  "egy kedves mondat, és kérdezd meg, miben segíthetsz. Legfeljebb 3 mondat, felsorolás nélkül. "
                  "Eszközt ne használj.)")


def _koszon(b: ugynok.Beallitas):
    ss = st.session_state
    with st.chat_message("assistant"):
        allapot, hely = st.empty(), st.empty()
        uzenetek = [{"role": "user", "content": KOSZONES_KERES}]
        b_csak_szoveg = ugynok.Beallitas(**{**b.__dict__, "eszkozok": []})
        try:
            v = ugynok.futtat(b_csak_szoveg, uzenetek, okos=False, web=False, naplo=[],
                              kiiro=mira.Kiiro(hely, allapot))
        except Exception:
            v = f"Szia, {ki_beszel()}! Miben segíthetek ma?"
    ss[f"{OLDAL}_kijelzo"] = [("assistant", v, [], [])]
    ss[f"{OLDAL}_uzenetek"] = [{"role": "user", "content": "(Megnyitottam az appot.)"},
                               {"role": "assistant", "content": v}]


def oldal():
    ss = st.session_state
    st.markdown("### 🏡 Rendi")
    b = _beallitas()
    import elozmeny
    ures = not ss.get(f"{OLDAL}_kijelzo")
    if ures and not elozmeny.fuggo(OLDAL) and not ss.get("_rendi_koszont"):
        ss["_rendi_koszont"] = True
        _koszon(b)
        st.rerun()
    ugynok.csevego(b)


# ---------- 📓 Naplók oldal: megnézni, kijavítani, törölni ----------
def _torol_listabol(kulcs: str, bid: str):
    _ir(kulcs, [x for x in _olvas(kulcs) if x.get("id") != bid])


def naplok_oldal():
    st.markdown("### 📓 Naplók")
    st.caption("Ezeket Rendi vezeti a beszélgetésekből – ebből tanulja meg, mit szerettek és mi hogyan megy "
               "nálatok. Itt átnézheted, és törölheted, ami nem stimmel. Új bejegyzést elég Rendinek elmondani.")
    if not tarolo.aktiv():
        st.warning("A naplókhoz a Supabase-beállítás kell (SUPABASE_URL, SUPABASE_KEY, MIRA_TITOK).")
        return
    fulek = st.tabs(["❤️ Preferenciák", "📋 Teendők"] + [c.split(" – ")[0] for c in NAPLOK.values()])

    with fulek[0]:
        em = emlekek()
        if not em:
            st.info("Még üres. Mondd el Rendinek, pl.: „Anyu laktózérzékeny.”")
        for kat in EMLEK_KATEGORIAK:
            sajat = [e for e in em if (e.get("kategoria") or "egyéb") == kat]
            if not sajat:
                continue
            st.markdown(f"**{kat.capitalize()}**")
            for e in sajat:
                c1, c2 = st.columns([6, 1], vertical_alignment="center")
                c1.markdown(f"{e['szoveg']}  \n<small>{e.get('datum', '')} · {e.get('ki', '')}</small>",
                            unsafe_allow_html=True)
                if c2.button("🗑", key=f"em_t_{e['id']}", help="Elfelejti"):
                    _torol_listabol(EMLEK_KULCS, e["id"])
                    st.rerun()

    with fulek[1]:
        lista = teendok()
        nyitott = sorted([t for t in lista if not t.get("kesz")], key=lambda t: t.get("datum") or "9999")
        if not nyitott:
            st.info("Nincs nyitott teendő. Pl.: „Szólj kedden, hogy hívjam a kéményseprőt.”")
        for t in nyitott:
            c1, c2, c3 = st.columns([6, 1, 1], vertical_alignment="center")
            d = _datum(t.get("datum"))
            jel = "⚠️ " if d and d < ma() else ("⏰ " if d == ma() else "")
            c1.markdown(f"{jel}{t['szoveg']}  \n<small>{t.get('datum', 'nincs dátum')} {t.get('ido', '')}"
                        f"{' · ' + t['kinek'] if t.get('kinek') else ''}"
                        f"{' · ' + t['ismetles'] if t.get('ismetles') else ''}</small>", unsafe_allow_html=True)
            if c2.button("✅", key=f"td_k_{t['id']}", help="Kész"):
                _sajat_hiv("teendo_kesz", {"id": t["id"]})
                st.rerun()
            if c3.button("🗑", key=f"td_t_{t['id']}", help="Törlés"):
                _torol_listabol(TEENDO_KULCS, t["id"])
                st.rerun()
        kesz = [t for t in lista if t.get("kesz")][-15:]
        if kesz:
            with st.expander(f"Elvégezve ({len(kesz)})"):
                for t in reversed(kesz):
                    st.markdown(f"✔︎ {t['szoveg']} <small>({t.get('kesz_datum', '')})</small>", unsafe_allow_html=True)

    for ful, (nev, cim) in zip(fulek[2:], NAPLOK.items()):
        with ful:
            st.caption(cim.split(" – ", 1)[1])
            lista = list(reversed(naplo(nev)))
            if not lista:
                st.info("Még üres – Rendi a beszélgetésekből tölti.")
            for x in lista[:100]:
                c1, c2 = st.columns([6, 1], vertical_alignment="center")
                csillag = " " + "★" * int(x["ertekeles"]) if x.get("ertekeles") else ""
                c1.markdown(f"**{x.get('mi', '')}**{csillag}  \n"
                            + (f"{x['megjegyzes']}  \n" if x.get("megjegyzes") else "")
                            + f"<small>{x.get('datum', '')} · {x.get('ki', '')}"
                            + (f" · {x['kinek']}" if x.get("kinek") else "") + "</small>", unsafe_allow_html=True)
                if c2.button("🗑", key=f"n_{nev}_{x['id']}", help="Törlés"):
                    _torol_listabol(NAPLO_KULCS + nev, x["id"])
                    st.rerun()


# ---------- 📅 Naptár oldal ----------
def _ido_kulcs(t: dict) -> str:
    return (t.get("datum") or "9999") + (t.get("ido") or "99:99").zfill(5)


def naptar_oldal():
    st.markdown("### 📅 Naptár")
    if not tarolo.aktiv():
        st.warning("A naptárhoz a Supabase-beállítás kell (SUPABASE_URL, SUPABASE_KEY, MIRA_TITOK).")
        return
    lista = teendok()
    ma_ = ma()
    if not st.session_state.get("_naptar_frissitve"):  # az első megnyitáskor biztosan legyen friss .ics
        st.session_state["_naptar_frissitve"] = True
        naptar.frissit(lista)

    with st.expander("➕ Új időpont", expanded=False):
        with st.form("naptar_uj", clear_on_submit=True):
            szoveg = st.text_input("Mi lesz?", placeholder="pl. Fogorvos – Dóri")
            c1, c2 = st.columns(2)
            nap = c1.date_input("Nap", value=ma_, format="YYYY.MM.DD")
            ido = c2.text_input("Időpont (nem kötelező)", placeholder="16:00")
            c3, c4 = st.columns(2)
            kinek = c3.selectbox("Kinek", ["közös", "Dóri", "Marci"])
            helyszin = c4.text_input("Helyszín (nem kötelező)")
            if st.form_submit_button("Mentés", type="primary", use_container_width=True) and szoveg.strip():
                _sajat_hiv("teendo_felvesz", {"szoveg": szoveg, "tipus": "esemeny", "datum": f"{nap:%Y-%m-%d}",
                                              "ido": ido, "kinek": kinek, "helyszin": helyszin})
                st.toast("Bekerült a naptárba")
                st.rerun()
    st.caption("Időpontot Rendinek is elég mondani: „csütörtökön 4-kor fogorvos”.")

    datumos = sorted([t for t in lista if t.get("datum") and not (t.get("kesz") and t.get("tipus") != "esemeny")],
                     key=_ido_kulcs)
    jovo = [t for t in datumos if _datum(t["datum"]) and _datum(t["datum"]) >= ma_
            and _datum(t["datum"]) <= ma_ + timedelta(days=60)]
    lejart = [t for t in datumos if _datum(t["datum"]) and _datum(t["datum"]) < ma_
              and t.get("tipus") != "esemeny" and not t.get("kesz")]
    if lejart:
        st.markdown("**⚠️ Elmaradt teendők**")
        for t in lejart:
            c1, c2 = st.columns([6, 1], vertical_alignment="center")
            c1.markdown(f"{t['szoveg']} <small>({t['datum']})</small>", unsafe_allow_html=True)
            if c2.button("✅", key=f"nl_k_{t['id']}", help="Kész"):
                _sajat_hiv("teendo_kesz", {"id": t["id"]})
                st.rerun()
    if not jovo:
        st.info("A következő két hónapban nincs bejegyzés.")
    aktualis = None
    for t in jovo:
        d = _datum(t["datum"])
        if d != aktualis:
            aktualis = d
            cim = "Ma" if d == ma_ else ("Holnap" if d == ma_ + timedelta(1) else "")
            st.markdown(f"#### {cim + ' · ' if cim else ''}{HONAPOK[d.month - 1].capitalize()} {d.day}., {NAPOK[d.weekday()]}")
        c1, c2 = st.columns([6, 1], vertical_alignment="center")
        ikon = "📅" if t.get("tipus") == "esemeny" else "☐"
        c1.markdown(f"{ikon} {('**' + t['ido'] + '** ') if t.get('ido') else ''}{t['szoveg']}"
                    + (f"  \n<small>{' · '.join(x for x in (t.get('helyszin'), t.get('kinek')) if x)}</small>"
                       if t.get("helyszin") or t.get("kinek") else ""), unsafe_allow_html=True)
        if c2.button("🗑", key=f"nt_{t['id']}", help="Törlés"):
            _sajat_hiv("teendo_modosit", {"id": t["id"], "torol": True})
            st.rerun()

    st.divider()
    with st.expander("📲 Összekötés az iPhone / iPad / Mac naptárával"):
        try:
            webcal = naptar.webcal_cim()
            https = naptar.https_cim()
        except Exception as e:
            st.error(f"A naptárlink nem készíthető el: {e}")
            return
        if st.session_state.get("_naptar_hiba"):
            st.warning(f"Az utolsó naptárfrissítés nem sikerült: {st.session_state['_naptar_hiba']}")
        st.markdown(
            "Egyszer kell beállítani minden eszközön. Utána minden, ami itt (vagy Rendinél) dátummal szerepel, "
            "megjelenik az Apple Naptárban **„Rendi – családi naptár”** néven, és a telefon szól előtte.\n\n"
            "**1.** Nyomd meg a gombot, és a felugró ablakban válaszd a **Feliratkozás** lehetőséget:")
        st.link_button("📅 Hozzáadás az Apple Naptárhoz", webcal, use_container_width=True)
        st.markdown(
            "**2.** Ha nem ugrik fel semmi: iPhone **Beállítások → Naptár → Fiókok → Fiók hozzáadása → Egyéb → "
            "Előfizetett naptár hozzáadása**, és illeszd be ezt a címet:")
        st.code(https, language=None)
        st.markdown(
            "**3.** Fontos: a feliratkozásnál kapcsold **ki** az **„Értesítések eltávolítása”** (Remove Alerts) "
            "kapcsolót, különben a telefon nem szól az időpontok előtt.\n\n"
            "ℹ️ A naptár egyirányú: amit az Apple Naptárban közvetlenül veszel fel, azt Rendi nem látja. "
            "A link titkos, de aki ismeri, látja a bejegyzéseket – ne oszd meg.")
        c1, c2 = st.columns(2)
        if c1.button("🔄 Frissítés most", use_container_width=True):
            naptar.frissit(teendok())
            st.toast("Naptár frissítve")
        if admin() and c2.button("🔑 Új link (a régi megszűnik)", use_container_width=True):
            naptar.uj_link()
            naptar.frissit(teendok())
            st.rerun()
