"""Közös bolt-felület. Minden webshop (Kifli, dm, kutyatáp-bolt …) ezt valósítja meg.

Egy bolt eszközöket (tool) ad Mirának. Hogy a bolt hogyan éri el a webshopot
(MCP-szerver, hivatalos API, később böngésző), az a bolt saját dolga.
"""
from abc import ABC, abstractmethod

import streamlit as st

# Ezeket az eszközöket Rendi SOHA nem hívhatja (véglegesítés, fizetés) – minden boltra érvényes.
TILTOTT_KULCSSZAVAK = ("checkout", "submit", "pay", "place_order", "create_order", "confirm_order")


def hiba_leiras(e: BaseException) -> str:
    """Kibontja a csomagolt (ExceptionGroup) hibákat, és a valódi okot adja vissza – HTTP-válasszal együtt, ha van."""
    if isinstance(e, BaseExceptionGroup):
        return " | ".join(hiba_leiras(x) for x in e.exceptions)
    szoveg = f"{type(e).__name__}: {e}"
    resp = getattr(e, "response", None)
    if resp is not None:
        try:
            szoveg += f" [HTTP {resp.status_code}] {resp.text[:500]}"
        except Exception:
            pass
    if e.__cause__ is not None and e.__cause__ is not e:
        szoveg += " ← " + hiba_leiras(e.__cause__)
    return szoveg


def tiltott(eszkoz_nev: str) -> bool:
    n = eszkoz_nev.lower()
    return any(k in n for k in TILTOTT_KULCSSZAVAK)


class Bolt(ABC):
    kod: str  # rövid azonosító, pl. "kifli" – ez kerül az eszköznevek elé és a Secrets-szekció neve
    nev: str  # megjelenített név, pl. "Kifli.hu"
    leiras: str = ""  # Mirának szóló rövid tudnivaló a boltról
    valodi_bolt: bool = True  # False: nem webshop (pl. saját szakácskönyv) – nem jelenik meg a „Boltok” között

    @property
    def beallitas(self) -> dict:
        """A bolt Secrets-szekciója: [boltok.<kod>]"""
        return dict(st.secrets.get("boltok", {}).get(self.kod, {}))

    @property
    def aktiv(self) -> bool:
        return bool(self.beallitas)

    @abstractmethod
    def eszkozok(self) -> list[dict]:
        """Eszközök Claude-formátumban: {name, description, input_schema} – előtag nélkül."""

    def mira_hivhatja(self, nev: str) -> bool:
        """Megkaphatja-e Rendi ezt az eszközt. Alapból: ami nem tiltott."""
        return not tiltott(nev)

    @abstractmethod
    def hiv(self, nev: str, args: dict) -> tuple[bool, str]:
        """Eszköz hívása. Visszaad: (hiba-e, szöveges eredmény)."""
