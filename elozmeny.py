"""Legutóbbi beszélgetés megőrzése oldalanként (titkosítva a Supabase `mira_tokenek` táblájában).

- Minden válasz után elmentjük a beszélgetés SZÖVEGÉT (képek, eszközhívások nélkül – kicsi marad).
- Visszatéréskor felajánljuk: „Folytatom” vagy „Új beszélgetés”. Ha valaki egyszerűen elkezd írni,
  új beszélgetés indul (a memóriában nem cipeljük a régit).
- Dóri és Marci (admin) külön előzményt kap.
"""
from datetime import datetime

import streamlit as st

import tarolo
from szerep import admin

MAX_BEJEGYZES = 40  # ennyi üzenetet őrzünk meg (kb. 20 kérdés-válasz)


def _kulcs(oldal: str) -> str:
    return f"beszelgetes:{'admin' if admin() else 'dori'}:{oldal}"


def ment(oldal: str, kijelzo: list) -> None:
    """kijelzo elemei: (szerep, szöveg, ...) – csak az első kettőt mentjük."""
    try:
        sorok = [{"r": k[0], "t": str(k[1])} for k in kijelzo if k and k[0] in ("user", "assistant")]
        if not sorok:
            return
        tarolo.ir(_kulcs(oldal), {"ido": datetime.now().strftime("%Y.%m.%d. %H:%M"),
                                  "sorok": sorok[-MAX_BEJEGYZES:]})
    except Exception:
        pass  # a mentés hibája ne zavarja a beszélgetést


def torol(oldal: str) -> None:
    try:
        tarolo.torol(_kulcs(oldal))
    except Exception:
        pass


def _betolt(oldal: str) -> dict | None:
    try:
        adat = tarolo.olvas(_kulcs(oldal))
    except Exception:
        return None
    if not adat or not adat.get("sorok"):
        return None
    # az első üzenet a felhasználóé legyen, és váltakozzanak a szerepek (a Claude API ezt kéri)
    sorok, elozo = [], None
    for s in adat["sorok"]:
        if s["r"] == elozo:
            sorok[-1]["t"] += "\n\n" + s["t"]
        else:
            sorok.append(dict(s))
            elozo = s["r"]
    while sorok and sorok[0]["r"] != "user":
        sorok.pop(0)
    if sorok and sorok[-1]["r"] == "user":
        sorok.pop()
    return {"ido": adat.get("ido", ""), "sorok": sorok} if sorok else None


def fuggo(oldal: str) -> bool:
    """Van-e még el nem döntött „Legutóbbi beszélgetés” ajánlat ezen az oldalon."""
    ss = st.session_state
    if ss.get(f"_elozmeny_kesz_{oldal}"):
        return False
    if f"_elozmeny_{oldal}" not in ss:
        ss[f"_elozmeny_{oldal}"] = _betolt(oldal)
    return bool(ss[f"_elozmeny_{oldal}"])


def ajanlat(oldal: str, ures: bool) -> list | None:
    """Az oldal tetején, ha még üres a beszélgetés: felajánlja a legutóbbit.
    Vissza: a visszaállítandó sorok listája [{"r","t"}], ha a „Folytatom”-ot választották, különben None."""
    ss = st.session_state
    jelzo = f"_elozmeny_kesz_{oldal}"
    if not ures or ss.get(jelzo):
        return None
    if f"_elozmeny_{oldal}" not in ss:
        ss[f"_elozmeny_{oldal}"] = _betolt(oldal)
    adat = ss[f"_elozmeny_{oldal}"]
    if not adat:
        ss[jelzo] = True
        return None
    elso = adat["sorok"][0]["t"].strip().replace("\n", " ")
    elso = elso[:90] + ("…" if len(elso) > 90 else "")
    with st.container(border=True):
        st.markdown(f"**Legutóbbi beszélgetés** ({adat['ido']})  \n_„{elso}”_")
        b1, b2 = st.columns(2)
        folytat = b1.button("↩️ Folytatom", key=f"elozmeny_folyt_{oldal}", type="primary",
                            use_container_width=True)
        uj = b2.button("✨ Új beszélgetés", key=f"elozmeny_uj_{oldal}", use_container_width=True)
    if folytat:
        ss[jelzo] = True
        return adat["sorok"]
    if uj:
        ss[jelzo] = True
        torol(oldal)
        st.rerun()
    return None


def lezar(oldal: str) -> None:
    """Ha új üzenetet írnak az ajánlat helyett: az ajánlat eltűnik, új beszélgetés indul."""
    st.session_state[f"_elozmeny_kesz_{oldal}"] = True
