"""Közös beszélgetés-motor az önálló Rendi-oldalakhoz (Ötletek, Nincs itthon Marci, …).

- futtat(): Claude tool-use ciklus helyi eszközökkel + opcionális webes kereséssel
- csevego(): Streamlit csevegőfelület fotócsatolással, „Okosabb Rendi” és webes kereső kapcsolóval
"""
import base64
import json
from dataclasses import dataclass, field
from typing import Callable

import anthropic
import streamlit as st

import elozmeny
import kepek

import receptek_db as db
from mira import Kiiro, _gondolkodas_nelkul, gyorsitott_system, stream_kor

ALAP_MODELL = "claude-haiku-5-5"
OKOS_MODELL = "claude-sonnet-5-5"
MAX_KOROK = 12


@dataclass
class Beallitas:
    kulcs: str                                   # session-előtag, pl. "otlet", "tibor"
    system: str
    eszkozok: list[dict] = field(default_factory=list)
    eszkoz_hiv: Callable[[str, dict], tuple[bool, str]] | None = None
    alap_modell_secret: str = "OTLET_MODEL"      # Secrets-kulcs a modell felülírásához
    okos_modell_secret: str = "OTLET_OKOS_MODEL"
    web_alap: bool = True
    placeholder: str = "Miben segítsek?"
    ures_szoveg: str = ""
    gombok: Callable[[str], None] | None = None  # gombok az utolsó válasz alatt (a válasz szövegét kapja)
    dinamikus: Callable[[], str] | None = None   # minden körben frissen: dátum, emlékek, teendők (nem cache-elt)
    bolt_kepek: bool = False                     # a válaszban lévő termékképeket is kirajzoljuk


def futtat(b: Beallitas, uzenetek: list[dict], okos: bool, web: bool, naplo: list[str],
           kiiro: Kiiro | None = None) -> str:
    client = anthropic.Anthropic(api_key=st.secrets["ANTHROPIC_API_KEY"])
    modell = (st.secrets.get(b.okos_modell_secret, OKOS_MODELL) if okos
              else st.secrets.get(b.alap_modell_secret, ALAP_MODELL))
    _gondolkodas_nelkul(uzenetek)
    tools = list(b.eszkozok)
    if web:
        tools.append({"type": st.secrets.get("WEB_SEARCH_TOOL", "web_search_20250305"), "name": "web_search", "max_uses": 5})
    szovegek: list[str] = []
    atvitt = ""  # 'pause_turn' esetén a válasz eleje – a folytatással együtt adjuk vissza
    forrasok: dict[str, str] = {}  # url -> cím (a webes keresés hivatkozásaiból)

    def _kesz(szoveg: str) -> str:
        if not forrasok:
            return szoveg
        sorok = "\n".join(f"- [{(cim or url)[:90]}]({url})" for url, cim in list(forrasok.items())[:8])
        return f"{szoveg}\n\n**Források:**\n{sorok}"

    for _ in range(MAX_KOROK):
        try:
            system = gyorsitott_system(b.system)
            if b.dinamikus:
                system.append({"type": "text", "text": b.dinamikus()})
            resp = stream_kor(client, kiiro, model=modell, max_tokens=8000, system=system,
                              tools=tools, messages=uzenetek)
        except anthropic.BadRequestError as e:
            if web and "web_search" in str(e):  # pl. nincs engedélyezve a szervezetnél → keresés nélkül újra
                naplo.append("⚠️ A webes keresés nem érhető el – nélküle válaszolok.")
                tools = [t for t in tools if t.get("name") != "web_search"]
                web = False
                continue
            raise
        for blk in resp.content:
            if blk.type == "server_tool_use":
                naplo.append(f"🌐 keresés: {json.dumps(blk.input, ensure_ascii=False)}")
            for c in (getattr(blk, "citations", None) or []) if blk.type == "text" else []:
                url = getattr(c, "url", None)
                if url and url not in forrasok:
                    forrasok[url] = getattr(c, "title", "") or ""
        szoveg = "".join(blk.text for blk in resp.content if blk.type == "text").strip()
        if szoveg:
            szovegek.append(szoveg)
        tartalom = [blk.model_dump(exclude_none=True) for blk in resp.content
                    if not (blk.type == "text" and not blk.text.strip())]
        uzenetek.append({"role": "assistant", "content": tartalom or "…"})
        if resp.stop_reason == "pause_turn":  # hosszú webes keresés: folytatás
            atvitt = (atvitt + " " + szoveg).strip()
            continue
        if resp.stop_reason != "tool_use":
            vegso = (atvitt + " " + szoveg).strip() or (szovegek[-1] if szovegek else "")
            return _kesz(vegso) if vegso else "Elnézést, most nem sikerült választ adnom. Megkérdeznéd újra?"
        atvitt = ""
        eredmenyek = []
        for blk in resp.content:
            if blk.type != "tool_use":
                continue
            naplo.append(f"🔧 {blk.name} {json.dumps(blk.input, ensure_ascii=False)[:200]}")
            try:
                hiba, ki = b.eszkoz_hiv(blk.name, blk.input) if b.eszkoz_hiv else (True, "Nincs eszköz.")
            except Exception as e:
                hiba, ki = True, f"Hiba: {e}"
            tartalom_ki = ki if isinstance(ki, list) else ki[:30000]  # lista: képes eszközválasz (pl. fotók)
            eredmenyek.append({"type": "tool_result", "tool_use_id": blk.id, "content": tartalom_ki, "is_error": hiba})
        uzenetek.append({"role": "user", "content": eredmenyek})
    return _kesz(szovegek[-1]) if szovegek else "Elakadtam – megfogalmaznád egyszerűbben?"


def kep_blokk(adat: bytes) -> dict:
    kep, tipus = db.kep_kicsinyit(adat, max_px=1568, minoseg=85)
    return {"type": "image", "source": {"type": "base64", "media_type": tipus, "data": base64.b64encode(kep).decode()}}


def elokeszit(b: Beallitas, kerdes: str):
    """Gombból: a következő futáskor ez a kérdés megy el (mintha beírták volna)."""
    st.session_state[f"{b.kulcs}_elokeszitett"] = kerdes


def mutat(kep: bytes, felirat: str = "") -> None:
    """Eszközből hívva: ez a kép a mostani válasz alatt Dórinak is megjelenik."""
    st.session_state.setdefault("_mutatando", []).append((kep, felirat))


def _kep_ki(k, szerep: str) -> None:
    adat, felirat = k if isinstance(k, tuple) else (k, "")
    if szerep == "user":
        st.image(adat, width=220, caption=felirat or None)
    else:
        st.image(adat, use_container_width=True, caption=felirat or None)


def _uj_tema(kulcs: str):
    """Gomb-callback: a következő futás előtt üríti a beszélgetést (megbízhatóbb, mint a gomb utáni rerun)."""
    ss = st.session_state
    ss[f"{kulcs}_uzenetek"] = []
    ss[f"{kulcs}_kijelzo"] = []
    ss.pop(f"{kulcs}_elokeszitett", None)
    ss.pop(f"{kulcs}_csatolt", None)
    ss.pop("_mutatando", None)
    elozmeny.torol(kulcs)
    elozmeny.lezar(kulcs)
    st.toast("Új téma – tiszta lappal kezdünk.")


def csevego(b: Beallitas):
    ss = st.session_state
    uz_k, kij_k = f"{b.kulcs}_uzenetek", f"{b.kulcs}_kijelzo"
    ss.setdefault(uz_k, [])
    ss.setdefault(kij_k, [])  # (szerep, szöveg, képek bájtjai, napló)

    k1, k2, k3 = st.columns([2, 2, 1.4], vertical_alignment="center")
    okos = k1.toggle("🧠 Okosabb Rendi", key=f"{b.kulcs}_okos",
                     help="Erősebb modell (Sonnet): nehezebb esetekhez. Alaposabb, de lassabb és drágább.")
    web = k2.toggle("🌐 Webes keresés", key=f"{b.kulcs}_web", value=b.web_alap,
                    help="Friss infó a netről (útmutatók, árak, szolgáltatók).")
    k3.button("Új téma", key=f"{b.kulcs}_uj", use_container_width=True,
              on_click=_uj_tema, args=(b.kulcs,))

    vissza = elozmeny.ajanlat(b.kulcs, ures=not ss[kij_k])
    if vissza:
        ss[kij_k] = [(x["r"], x["t"], [], []) for x in vissza]
        ss[uz_k] = [{"role": x["r"], "content": x["t"]} for x in vissza]
        st.rerun()

    if not ss[kij_k] and b.ures_szoveg:
        st.caption(b.ures_szoveg)
    for i, (szerep, szoveg, kepek_, naplo) in enumerate(ss[kij_k]):
        with st.chat_message(szerep):
            if szerep == "user":
                for k in kepek_:
                    _kep_ki(k, szerep)
            if szerep == "assistant" and b.bolt_kepek:
                kepek.megjelenit(szoveg)
            else:
                st.markdown(szoveg)
            if szerep == "assistant" and kepek_:
                oszl = st.columns(min(len(kepek_), 2))
                for j, k in enumerate(kepek_):
                    with oszl[j % len(oszl)]:
                        _kep_ki((k[0], f"{j + 1}. fotó" + (f" – {k[1]}" if k[1] else "")) if isinstance(k, tuple)
                                else k, szerep)
            if naplo and ss.get("reszletek"):
                with st.expander("Mit csinált Rendi"):
                    st.text("\n".join(naplo))
            if szerep == "assistant" and i == len(ss[kij_k]) - 1 and b.gombok:
                b.gombok(szoveg)

    uj_hely = st.container()  # az épp most zajló kérdés-válasz ide kerül (a beviteli mező fölé)
    bemenet = st.chat_input(b.placeholder, accept_file="multiple",
                            file_type=["jpg", "jpeg", "png", "webp", "heic"], key=f"{b.kulcs}_input")
    szoveg = getattr(bemenet, "text", None) if bemenet else None
    fajlok = list(getattr(bemenet, "files", []) or []) if bemenet else []
    if not (szoveg or fajlok) and ss.get(f"{b.kulcs}_elokeszitett"):
        szoveg = ss.pop(f"{b.kulcs}_elokeszitett")
    if not (szoveg or fajlok):
        return
    elozmeny.lezar(b.kulcs)

    kep_bajtok, blokkok = [], []
    csatolt = ss.setdefault(f"{b.kulcs}_csatolt", [])  # a beszélgetés összes fotója (eszközök elmenthetik)
    for f in fajlok:
        try:
            adat = f.getvalue()
            blokkok.append(kep_blokk(adat))
            csatolt.append(adat)
            blokkok.append({"type": "text", "text": f"(Ez a {len(csatolt)}. csatolt fotó.)"})
            kep_bajtok.append(adat)
        except Exception:
            st.warning(f"A(z) {f.name} képet nem tudtam megnyitni (iPhone-on és iPaden: Beállítások → Kamera → Formátumok → "
                       "„Legkompatibilisebb”).")
    szoveg = szoveg or "Ezt látom. Mit csináljak?"
    ss[kij_k].append(("user", szoveg, kep_bajtok, []))
    elotte = len(ss[uz_k])
    ss[uz_k].append({"role": "user", "content": blokkok + [{"type": "text", "text": szoveg}]})
    naplo: list[str] = []
    ss["_mutatando"] = []
    with uj_hely:
        with st.chat_message("user"):
            for k in kep_bajtok:
                _kep_ki(k, "user")
            st.markdown(szoveg)
        with st.chat_message("assistant"):
            allapot_hely = st.empty()
            szoveg_hely = st.empty()
            allapot_hely.caption("🧠 Rendi alaposan végiggondolja…" if okos else "Rendi gondolkodik…")
            try:
                v = futtat(b, ss[uz_k], okos, web, naplo, Kiiro(szoveg_hely, allapot_hely))
            except Exception as e:
                del ss[uz_k][elotte:]
                ss[kij_k].pop()
                allapot_hely.empty()
                st.error(f"Hiba történt: {e}")
                return
    ss[kij_k].append(("assistant", v, ss.pop("_mutatando", []), naplo))
    elozmeny.ment(b.kulcs, ss[kij_k])
    st.rerun()
