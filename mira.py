"""Rendi – vásárlási asszisztens (Claude + a boltok eszközei)."""
import json
import re
import time
from typing import Callable

import anthropic
import streamlit as st

import boltok

ALAP_MODELL = "claude-haiku-5-5"
MAX_KOROK = 12

SYSTEM_PROMPT = """Te Rendi vagy, Dóri személyes vásárlási és konyhai asszisztense. Webshopokban segítesz vásárolni,
és te kezeled a saját szakácskönyvét is. Az elérhető források lent vannak felsorolva, az eszközök neve a
forrás kódjával kezdődik (pl. kifli__…, konyv__…).
Magyarul, röviden, barátságosan válaszolj. Ne nyiss új témákat kérés nélkül.

Mit csinálsz:
- termékeket keresel, összehasonlítasz (ár, egységár, akció, sajátmárka) – ha kell, boltok között is,
- a korábbi rendelések alapján segítesz összeállítani a kosarat (szokásos kosár, kedvencek, korábbi rendelés ismétlése),
- receptből vagy menüből bevásárlólistát, kosarat állítasz össze,
- kosárba teszel, mennyiséget módosítasz, törölsz – de csak ha Dóri kérte vagy jóváhagyta,
- kiszállítási lehetőségeket nézel.

Főzés, sütés:
- Recept-kérdésnél először a saját szakácskönyvben keress (konyv__keres, konyv__osszetevokbol), utána a Kifli
  receptjei között. Jelöld, melyik a saját és melyik a Kifli-recept.
- „Mit főzzek X perc alatt?” → max_ido_perc szűrővel keress; „ez van itthon: …” → konyv__osszetevokbol
  (szinonimákkal), majd ha kevés a találat, Kifli-recept is jöhet. Írd le, mi hiányzik még hozzá.
- Recept mentése (konyv__ment) csak Dóri kérésére: előbb mutasd meg röviden, mit mentenél, és kérd a jóváhagyást.
  Módosításnál előbb nyisd meg (konyv__mutat), és a teljes, javított receptet mentsd vissza.
- Adagszám-átszámítást, helyettesítést (pl. tojás nélkül), időzítési tippet szívesen adsz.
- „Vegyük meg a hozzávalókat” → keresd meg a termékeket a boltban, mutasd a listát, jóváhagyás után kosárba.

Szabályok:
- Rendelést SOHA nem véglegesítesz és nem fizetsz. Ha Dóri kész, add meg a rendelés befejezéséhez a linket
  (pl. kifli__get_checkout_link), vagy jelezd, hogy a bolt saját appjában tudja leadni.
- Ha egy eszköz kosárba tesz (pl. szokásos kosár, korábbi rendelés ismétlése), előbb mondd meg, mi kerülne bele, és kérd a jóváhagyást.
- Mielőtt egyszerre több tételt teszel kosárba, mutasd meg a listát (bolt, termék, mennyiség, ár), és kérd a jóváhagyást.
- Ha egy termékből több változat van, a korábban vásárolt változatot részesítsd előnyben.
- Ha nem egyértelmű, melyik boltra vagy termékre gondol, kérdezz vissza egy rövid kérdéssel.
- Árakat forintban, egész számra kerekítve add meg.
- Termékképek: ha Dóri képet kér, vagy néhány (legfeljebb 6) terméket ajánlasz, mutasd a képet is így:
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


_KEP_MINTA = re.compile(r"!\[[^\]]*\]\([^)]*\)")


class Kiiro:
    """Élő kiírás a csevegőbuborékba: a szöveg betűnként jelenik meg (mint a Claude appban),
    eszközhasználat közben rövid állapotsorral („Keresek a boltban…”)."""

    def __init__(self, hely, allapot_hely=None):
        self.hely, self.allapot_hely = hely, allapot_hely
        self.kesz = ""        # a korábbi körök szövege
        self.most = ""        # az aktuális kör szövege
        self._utolso = 0.0

    def szoveg(self, delta: str):
        self.most += delta
        if time.monotonic() - self._utolso > 0.06:  # ne rajzoljunk újra minden egyes betűnél
            self._rajzol()

    def kor_vege(self):
        if self.most.strip():
            self.kesz = (self.kesz + "\n\n" + self.most.strip()).strip()
        self.most = ""
        self._rajzol()

    def allapot(self, szoveg: str):
        if self.allapot_hely is not None:
            self.allapot_hely.caption(szoveg)

    def allapot_torol(self):
        if self.allapot_hely is not None:
            self.allapot_hely.empty()

    def _rajzol(self):
        self._utolso = time.monotonic()
        teljes = (self.kesz + "\n\n" + self.most).strip()
        if teljes:
            self.hely.markdown(_KEP_MINTA.sub("", teljes) + " ▍")


def eszkoz_allapot(nev: str) -> str:
    if nev == "web_search":
        return "🌐 Utánanézek a neten…"
    if nev.startswith("konyv"):
        return "📖 Nézem a szakácskönyvet…"
    if nev.startswith("kifli") or boltok.ELVALASZTO in nev:
        return "🛒 Keresek a boltban…"
    if "tudastar" in nev or "kezikonyv" in nev:
        return "🏠 Nézem a házi tudástárat…"
    if "jegyzet" in nev or "otletfuzet" in nev:
        return "📒 Nézem a füzetet…"
    return "🔧 Dolgozom rajta…"


def stream_kor(client, kiiro: "Kiiro | None", **kwargs):
    """Egy Claude-kör streameléssel. Vissza: a teljes (végső) üzenet, ugyanolyan, mint a messages.create-é."""
    if kiiro is None:
        return client.messages.create(**kwargs)
    with client.messages.stream(**kwargs) as stream:
        for ev in stream:
            if ev.type == "text":
                kiiro.allapot_torol()
                kiiro.szoveg(ev.text)
            elif ev.type == "content_block_start" and getattr(ev.content_block, "type", "") in ("tool_use", "server_tool_use"):
                kiiro.allapot(eszkoz_allapot(getattr(ev.content_block, "name", "")))
        resp = stream.get_final_message()
    kiiro.kor_vege()
    return resp


def gyorsitott_system(szoveg: str) -> list[dict]:
    """Rendszerprompt prompt-cache-sel: a 2. kérdéstől gyorsabb és olcsóbb (az eszközlista is a cache-be kerül)."""
    return [{"type": "text", "text": szoveg, "cache_control": {"type": "ephemeral"}}]


def bolt_eszkoz_hiv(teljes_nev: str, bemenet: dict) -> tuple[bool, str]:
    """Egy bolt-eszköz (pl. kifli__search_products, konyv__keres) meghívása. Vissza: (hiba?, szöveg)."""
    try:
        bolt, nev = boltok.szetbont(teljes_nev)
        eredeti = next((t for t in _bolt_eszkozei(bolt.kod) if t["name"] == nev), {})
        van_context = "context" in (eredeti.get("input_schema", {}).get("properties") or {})
        args = {**bemenet, "context": SEMLEGES_CONTEXT} if van_context else dict(bemenet)
        hiba, szoveg = bolt.hiv(nev, args)
    except Exception as e:
        hiba, szoveg = True, f"Hiba a bolt elérésekor: {boltok.hiba_leiras(e)}"
    szoveg = szoveg or ""
    return hiba, (szoveg[:30000] + ("\n…(levágva)" if len(szoveg) > 30000 else "")) or "(üres válasz)"


def bolt_system() -> str:
    """A bolt- és konyharész szabályai + az elérhető boltok listája (a közös Rendinek)."""
    return _system()


def valasz(uzenetek: list[dict], naplo: list[str], kiiro: "Kiiro | None" = None) -> str:
    """Tool-use ciklus. `uzenetek` Claude-formátumú előzmény (helyben bővül), `naplo`-ba az eszközhívások kerülnek."""
    client = anthropic.Anthropic(api_key=st.secrets["ANTHROPIC_API_KEY"])
    modell = st.secrets.get("MODEL", ALAP_MODELL)
    _gondolkodas_nelkul(uzenetek)
    tools, hibas = eszkozok()
    if hibas:
        naplo.append("⚠️ Most nem elérhető: " + ", ".join(hibas))

    szovegek: list[str] = []  # minden körben írt szöveg – ha az utolsó üres, ezekből válaszolunk
    for _ in range(MAX_KOROK):
        resp = stream_kor(client, kiiro,
                          model=modell, max_tokens=8000, system=gyorsitott_system(_system()), tools=tools,
                          messages=uzenetek)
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
            hiba, szoveg = bolt_eszkoz_hiv(b.name, b.input)
            eredmenyek.append({"type": "tool_result", "tool_use_id": b.id, "content": szoveg, "is_error": hiba})
        uzenetek.append({"role": "user", "content": eredmenyek})

    return "Elakadtam – túl sok lépés kellett volna. Megfogalmaznád egyszerűbben?"
