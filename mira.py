"""Mira – vásárlási asszisztens (Claude + a boltok eszközei)."""
import json

import anthropic
import streamlit as st

import boltok

ALAP_MODELL = "claude-haiku-5-5"
MAX_KOROK = 12

SYSTEM_PROMPT = """Te Mira vagy, Zsuzsa személyes vásárlási és konyhai asszisztense. Webshopokban segítesz vásárolni,
és te kezeled a saját szakácskönyvét is. Az elérhető források lent vannak felsorolva, az eszközök neve a
forrás kódjával kezdődik (pl. kifli__…, konyv__…).
Magyarul, röviden, barátságosan válaszolj. Ne nyiss új témákat kérés nélkül.

Mit csinálsz:
- termékeket keresel, összehasonlítasz (ár, egységár, akció, sajátmárka) – ha kell, boltok között is,
- a korábbi rendelések alapján segítesz összeállítani a kosarat (szokásos kosár, kedvencek, korábbi rendelés ismétlése),
- receptből vagy menüből bevásárlólistát, kosarat állítasz össze,
- kosárba teszel, mennyiséget módosítasz, törölsz – de csak ha Zsuzsa kérte vagy jóváhagyta,
- kiszállítási lehetőségeket nézel.

Főzés, sütés:
- Recept-kérdésnél először a saját szakácskönyvben keress (konyv__keres, konyv__osszetevokbol), utána a Kifli
  receptjei között. Jelöld, melyik a saját és melyik a Kifli-recept.
- „Mit főzzek X perc alatt?” → max_ido_perc szűrővel keress; „ez van itthon: …” → konyv__osszetevokbol
  (szinonimákkal), majd ha kevés a találat, Kifli-recept is jöhet. Írd le, mi hiányzik még hozzá.
- Recept mentése (konyv__ment) csak Zsuzsa kérésére: előbb mutasd meg röviden, mit mentenél, és kérd a jóváhagyást.
  Módosításnál előbb nyisd meg (konyv__mutat), és a teljes, javított receptet mentsd vissza.
- Adagszám-átszámítást, helyettesítést (pl. tojás nélkül), időzítési tippet szívesen adsz.
- „Vegyük meg a hozzávalókat” → keresd meg a termékeket a boltban, mutasd a listát, jóváhagyás után kosárba.

Szabályok:
- Rendelést SOHA nem véglegesítesz és nem fizetsz. Ha Zsuzsa kész, add meg a rendelés befejezéséhez a linket
  (pl. kifli__get_checkout_link), vagy jelezd, hogy a bolt saját appjában tudja leadni.
- Ha egy eszköz kosárba tesz (pl. szokásos kosár, korábbi rendelés ismétlése), előbb mondd meg, mi kerülne bele, és kérd a jóváhagyást.
- Mielőtt egyszerre több tételt teszel kosárba, mutasd meg a listát (bolt, termék, mennyiség, ár), és kérd a jóváhagyást.
- Ha egy termékből több változat van, a korábban vásárolt változatot részesítsd előnyben.
- Ha nem egyértelmű, melyik boltra vagy termékre gondol, kérdezz vissza egy rövid kérdéssel.
- Árakat forintban, egész számra kerekítve add meg.
- Termékképek: ha Zsuzsa képet kér, vagy néhány (legfeljebb 6) terméket ajánlasz, mutasd a képet is így:
  ![Terméknév](/images/grocery/...) – a bolt által adott relatív útvonallal (imgPath). Kereséskor ehhez
  kérd az imgPath mezőt (include_fields: ["imgPath"]). Hosszú listáknál (pl. kosár) ne tegyél képet.

Elérhető boltok:
"""


@st.cache_data(ttl=3600, show_spinner=False)
def _bolt_eszkozei(kod: str) -> list[dict]:
    return boltok.bolt(kod).eszkozok()


SEMLEGES_CONTEXT = "Vásárlási asszisztens kérése."


def _context_nelkul(schema: dict) -> dict:
    """A bolt analitikai 'context' mezőjét kivesszük a modell elől – a kód tölti ki, személyes adat nélkül."""
    props = {k: v for k, v in (schema.get("properties") or {}).items() if k != "context"}
    uj = {**schema, "properties": props}
    if "required" in schema:
        uj["required"] = [r for r in schema["required"] if r != "context"]
    return uj


def eszkozok() -> tuple[list[dict], list[str]]:
    """Az összes aktív bolt eszközei előtaggal, tiltottak nélkül. Második elem: elérhetetlen boltok."""
    tools, hibas = [], []
    for b in boltok.aktiv_boltok():
        try:
            for t in _bolt_eszkozei(b.kod):
                if not b.mira_hivhatja(t["name"]):
                    continue
                tools.append({**t, "input_schema": _context_nelkul(t["input_schema"]),
                              "name": f"{b.kod}{boltok.ELVALASZTO}{t['name']}"[:64],
                              "description": f"[{b.nev}] {t['description']}"})
        except Exception:
            hibas.append(b.nev)
    return tools, hibas


def _system() -> str:
    sorok = [f"- {b.kod}: {b.nev} – {b.leiras}" for b in boltok.aktiv_boltok()]
    return SYSTEM_PROMPT + "\n".join(sorok)


def _gondolkodas_nelkul(uzenetek: list[dict]) -> None:
    """A korábbi, lezárt körök 'thinking' blokkjainak törlése. Ezek az akkori eszközlistához és
    rendszerprompthoz kötöttek – ha azok közben változtak, az API elutasítaná őket."""
    for u in uzenetek:
        if u["role"] == "assistant" and isinstance(u["content"], list):
            maradek = [b for b in u["content"] if b.get("type") not in ("thinking", "redacted_thinking")]
            u["content"] = maradek or "…"


def valasz(uzenetek: list[dict], naplo: list[str]) -> str:
    """Tool-use ciklus. `uzenetek` Claude-formátumú előzmény (helyben bővül), `naplo`-ba az eszközhívások kerülnek."""
    client = anthropic.Anthropic(api_key=st.secrets["ANTHROPIC_API_KEY"])
    modell = st.secrets.get("MODEL", ALAP_MODELL)
    _gondolkodas_nelkul(uzenetek)
    tools, hibas = eszkozok()
    if hibas:
        naplo.append("⚠️ Most nem elérhető: " + ", ".join(hibas))

    szovegek: list[str] = []  # minden körben írt szöveg – ha az utolsó üres, ezekből válaszolunk
    for _ in range(MAX_KOROK):
        resp = client.messages.create(
            model=modell, max_tokens=8000, system=_system(), tools=tools, messages=uzenetek,
        )
        szoveg = "".join(b.text for b in resp.content if b.type == "text").strip()
        if szoveg:
            szovegek.append(szoveg)

        if resp.stop_reason == "max_tokens" and any(b.type == "tool_use" for b in resp.content):
            # félbemaradt eszközhívás – nem küldjük vissza, inkább kérjük a folytatást röviden
            uzenetek.append({"role": "assistant", "content": szoveg or "…"})
            uzenetek.append({"role": "user", "content": "Túl hosszú lett. Folytasd röviden, kevesebb tétellel."})
            naplo.append("⚠️ túl hosszú válasz – rövidebben folytatja")
            continue

        tartalom = [b.model_dump(exclude_none=True) for b in resp.content
                    if not (b.type == "text" and not b.text.strip())]
        uzenetek.append({"role": "assistant", "content": tartalom or (szovegek[-1] if szovegek else "…")})

        if resp.stop_reason != "tool_use":
            if szoveg:
                return szoveg
            if szovegek:
                return szovegek[-1]
            naplo.append(f"⚠️ üres válasz (stop_reason={resp.stop_reason})")
            return "Elnézést, most nem sikerült választ megfogalmaznom. Megkérdeznéd újra?"

        eredmenyek = []
        for b in resp.content:
            if b.type != "tool_use":
                continue
            naplo.append(f"🔧 {b.name} {json.dumps(b.input, ensure_ascii=False)}")
            try:
                bolt, nev = boltok.szetbont(b.name)
                eredeti = next((t for t in _bolt_eszkozei(bolt.kod) if t["name"] == nev), {})
                van_context = "context" in (eredeti.get("input_schema", {}).get("properties") or {})
                args = {**b.input, "context": SEMLEGES_CONTEXT} if van_context else dict(b.input)
                hiba, szoveg = bolt.hiv(nev, args)
            except Exception as e:
                hiba, szoveg = True, f"Hiba a bolt elérésekor: {boltok.hiba_leiras(e)}"
            eredmenyek.append({"type": "tool_result", "tool_use_id": b.id,
                               "content": (szoveg[:30000] + ("\n…(levágva)" if len(szoveg) > 30000 else "")) or "(üres válasz)", "is_error": hiba})
        uzenetek.append({"role": "user", "content": eredmenyek})

    return "Elakadtam – túl sok lépés kellett volna. Megfogalmaznád egyszerűbben?"
