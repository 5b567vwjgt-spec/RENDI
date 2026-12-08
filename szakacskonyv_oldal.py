"""Szakácskönyv oldal: lista + keresés, receptnézet, szerkesztő, beolvasás (PDF / fotó)."""
import hashlib
import io
import re

import pandas as pd
import streamlit as st

import receptek_db as db
import receptolvaso

try:  # vágólapról beillesztés (külső komponens) – ha nincs, a gomb egyszerűen nem jelenik meg
    from streamlit_paste_button import paste_image_button
except Exception:
    paste_image_button = None

BESOROLATLAN = "Besorolatlan"

IDOK = {"Bármennyi": None, "15 perc": 15, "30 perc": 30, "45 perc": 45, "1 óra": 60, "1,5 óra": 90, "2 óra": 120}


# ---------- navigáció ----------
def _nezet(*args):
    st.session_state.konyv_nezet = args


def _nezz(*args):
    """Gombokhoz: on_click=_nezz, args=(...)"""
    if args and args[0] == "szerkeszt":
        st.session_state.pop("hv_szerk", None)  # a táblázat-szerkesztő ne hozza magával az előző receptet
        if args[2] is None:  # kézi új recept / szerkesztés: nincs beolvasási sor
            st.session_state.pop("beolvasas_sor", None)
    _nezet(*args)


def _mirahoz(kerdes: str):
    """Átvált a Rendi csevegésre egy előre megírt kérdéssel (gomb-callbackből hívandó)."""
    st.session_state.elokeszitett_kerdes = kerdes
    st.session_state.ugras = "mira"


def _meta(r: dict) -> str:
    reszek = []
    if r.get("ido_perc"):
        p = r["ido_perc"]
        reszek.append(f"⏱ {p // 60} ó {p % 60} p" if p >= 60 and p % 60 else (f"⏱ {p // 60} óra" if p >= 60 else f"⏱ {p} perc"))
    if r.get("adag"):
        reszek.append(f"🍽 {r['adag']} adag")
    if r.get("cimkek"):
        reszek.append(" · ".join(r["cimkek"]))
    return "  ·  ".join(reszek)


def _kep(utvonal: str | None, **kw):
    if not utvonal:
        return
    try:
        st.image(db.fajl_letolt(utvonal), **kw)
    except Exception:
        st.caption("(a kép most nem tölthető be)")


# ---------- lista ----------
def _lista():
    c1, c2 = st.columns(2)
    c1.button("➕ Új recept", use_container_width=True, on_click=_nezz, args=("szerkeszt", None, None))
    c2.button("📷 Beolvasás fotóról / PDF-ből", use_container_width=True, on_click=_nezz, args=("beolvas",))

    szoveg = st.text_input("Keresés", placeholder="pl. csirke, túrós, leves…", key="konyv_kereses")
    f1, f2 = st.columns(2)  # álló iPaden 2×2 a szűrő, hogy ne legyen túl szűk
    f3, f4 = st.columns(2, vertical_alignment="bottom")
    kat = f1.selectbox("Kategória", ["Mind"] + db.KATEGORIAK, key="konyv_kat")
    ido = IDOK[f2.selectbox("Idő legfeljebb", list(IDOK), key="konyv_ido")]
    try:
        cimkek = db.osszes_cimke()
    except Exception as e:
        st.error(f"A szakácskönyv nem érhető el: {e}")
        return
    cimke = f3.selectbox("Címke", ["Mind"] + cimkek, key="konyv_cimke")
    kedv = f4.toggle("★ Kedvenc", key="konyv_kedv")

    receptek = db.lista(szoveg, ido, None if cimke == "Mind" else cimke, kedv,
                        kategoria=None if kat == "Mind" else kat)
    szurt = bool(szoveg or ido or kedv or cimke != "Mind" or kat != "Mind")
    if not receptek:
        st.info("Nincs találat." if szurt
                else "Még üres a szakácskönyv. Írj be egy receptet, olvass be egyet fotóról, vagy kérd Mirát: „mentsd el ezt a receptet”.")
        return
    st.caption(f"{len(receptek)} recept")
    if kat != "Mind" or szoveg:  # szűrt nézet: egyszerű lista
        for r in receptek:
            _kartya(r)
        return
    csoportok: dict[str, list] = {}
    for r in receptek:
        csoportok.setdefault(r.get("kategoria") or BESOROLATLAN, []).append(r)
    if BESOROLATLAN in csoportok:
        if st.button(f"🏷 Besorolatlanok besorolása ({len(csoportok[BESOROLATLAN])}) – Rendi", use_container_width=True):
            with st.spinner("Rendi besorolja a recepteket…"):
                try:
                    besorolas = receptolvaso.besorol(db.besorolatlanok())
                    for rid, k in besorolas.items():
                        db.kategoriat_allit(rid, k)
                    st.toast(f"{len(besorolas)} recept besorolva")
                except Exception as e:
                    st.error(f"A besorolás nem sikerült: {e}")
                    return
            st.rerun()
    for k in db.KATEGORIAK + [BESOROLATLAN]:
        if k in csoportok:
            st.markdown(f"#### {k} <span style='color:gray;font-size:0.8em'>({len(csoportok[k])})</span>",
                        unsafe_allow_html=True)
            for r in csoportok[k]:
                _kartya(r)


def _kartya(r: dict):
    with st.container(border=True):
        k1, k2, k3 = st.columns([1.1, 3.4, 1.5], vertical_alignment="center")
        with k1:
            if r.get("kep_utvonal"):
                _kep(r["kep_utvonal"], use_container_width=True)
            else:
                st.markdown("<div style='font-size:2.2rem;text-align:center'>🍲</div>", unsafe_allow_html=True)
        k2.markdown(f"**{'★ ' if r.get('kedvenc') else ''}{r['cim']}**  \n{_meta(r)}")
        k3.button("Megnyit", key=f"ny_{r['id']}", use_container_width=True, on_click=_nezz, args=("recept", r["id"]))


# ---------- receptnézet ----------
def _recept(recept_id: str):
    r = db.egy(recept_id)
    if not r:
        st.warning("Ez a recept már nincs meg.")
        st.button("← Vissza", on_click=_nezz, args=("lista",))
        return
    st.button("← Vissza a listához", on_click=_nezz, args=("lista",))
    f1, f2 = st.columns([5, 1], vertical_alignment="center")
    f1.markdown(f"## {r['cim']}")
    if f2.button("★" if r.get("kedvenc") else "☆", help="Kedvenc", use_container_width=True):
        db.kedvenc(r["id"], not r.get("kedvenc"))
        st.rerun()
    if r.get("kep_utvonal"):
        _kep(r["kep_utvonal"], use_container_width=True)
    if m := " · ".join(x for x in (r.get("kategoria") or "", _meta(r)) if x):
        st.caption(m)
    if r.get("leiras"):
        st.write(r["leiras"])

    st.markdown("#### Hozzávalók")
    st.markdown("\n".join(f"- {h.get('mennyiseg', '')} {h['nev']}".replace("-  ", "- ") for h in r.get("hozzavalok") or []) or "–")
    st.markdown("#### Elkészítés")
    st.markdown("\n".join(f"{i}. {l}" for i, l in enumerate(r.get("lepesek") or [], 1)) or "–")
    if r.get("jegyzet"):
        st.markdown("#### Jegyzet")
        st.write(r["jegyzet"])
    if r.get("forras"):
        st.caption(f"Forrás: {r['forras']}")

    eredetik = [u for u in (r.get("eredeti_utvonal") or "").split("\n") if u]
    if eredetik:
        with st.expander(f"Eredeti beolvasott anyag ({len(eredetik)})"):
            for u in eredetik:
                if u.lower().endswith(".pdf"):
                    try:
                        st.download_button(f"PDF letöltése", db.fajl_letolt(u), file_name=f"{r['cim']}.pdf", key=f"dl_{u}")
                    except Exception:
                        st.caption("(a PDF most nem tölthető le)")
                else:
                    _kep(u, use_container_width=True)

    st.divider()
    g2, g3 = st.columns(2)
    g2.button("🛒 Hozzávalók a kosárba", use_container_width=True, on_click=_mirahoz,
              args=(f"Szeretném megvenni a(z) „{r['cim']}” recept hozzávalóit (saját recept, id: {r['id']}). "
                    f"Nézd meg a receptet, kérdezd meg, mi van már itthon, és hány adagra kell.",))
    g3.button("💬 Kérdezek róla", use_container_width=True, on_click=_mirahoz,
              args=(f"A(z) „{r['cim']}” receptről szeretnék kérdezni (saját recept, id: {r['id']}).",))
    st.button("✏️ Szerkesztés", use_container_width=True, on_click=_nezz, args=("szerkeszt", r["id"], None))

    with st.expander("🗑 Recept törlése"):
        if st.checkbox("Igen, véglegesen törlöm (a képekkel együtt)", key=f"tor_{r['id']}"):
            if st.button("Törlés", type="primary"):
                db.torol(r["id"])
                _nezet("lista")
                st.toast(f"Törölve: {r['cim']}")
                st.rerun()


# ---------- szerkesztő ----------
def _szerkeszt(recept_id: str | None, elotolt: dict | None):
    ss = st.session_state
    regi = db.egy(recept_id) if recept_id else None
    r = elotolt or regi or {}
    st.button("← Mégse", on_click=_nezz, args=(("recept", recept_id) if recept_id else ("lista",)))
    sor = ss.get("beolvasas_sor") or []
    if elotolt and sor:
        st.info(f"Beolvasott recept – ellenőrizd és javítsd, majd mentsd. (Még {len(sor)} vár utána.)")
    st.markdown(f"### {'Recept szerkesztése' if recept_id else 'Új recept'}")

    with st.form("recept_urlap"):
        cim = st.text_input("Cím *", r.get("cim", ""))
        kat_opciok = ["— válassz —"] + db.KATEGORIAK
        kat = st.selectbox("Kategória", kat_opciok,
                           index=kat_opciok.index(r["kategoria"]) if r.get("kategoria") in db.KATEGORIAK else 0)
        leiras = st.text_area("Rövid leírás", r.get("leiras", "") or "", height=70)
        c1, c2, c3 = st.columns(3)
        adag = c1.number_input("Adag", 0, 50, int(r.get("adag") or 0))
        ido = c2.number_input("Idő (perc)", 0, 2000, int(r.get("ido_perc") or 0), step=5)
        kedvenc = c3.checkbox("★ Kedvenc", bool(r.get("kedvenc")))
        cimkek = st.text_input("Címkék (vesszővel)", ", ".join(r.get("cimkek") or []),
                               placeholder="pl. főétel, gyors, vegetáriánus")
        st.markdown("**Hozzávalók**")
        hv = st.data_editor(
            pd.DataFrame([{"mennyiseg": h.get("mennyiseg", "") or "", "nev": h.get("nev", "")}
                          for h in r.get("hozzavalok") or []] or [{"mennyiseg": "", "nev": ""}]),
            num_rows="dynamic", use_container_width=True, key="hv_szerk",
            column_config={"mennyiseg": st.column_config.TextColumn("Mennyiség", width="small"),
                           "nev": st.column_config.TextColumn("Hozzávaló", width="large")})
        lepesek = st.text_area("Elkészítés – soronként egy lépés",
                               "\n".join(r.get("lepesek") or []), height=220)
        jegyzet = st.text_area("Jegyzet, tippek", r.get("jegyzet", "") or "", height=90)
        forras = st.text_input("Forrás", r.get("forras", "") or "", placeholder="pl. saját, nagymama, Kifli")
        uj_kep = st.file_uploader("Fotó az ételről", type=["jpg", "jpeg", "png", "webp"])
        kep_torles = bool(r.get("kep_utvonal")) and st.checkbox("Jelenlegi fotó törlése")
        mentes = st.form_submit_button("💾 Mentés", type="primary", use_container_width=True)

    if not mentes:
        return
    if not cim.strip():
        st.error("A cím kötelező.")
        return
    try:
        uj = {
            "cim": cim, "kategoria": kat if kat in db.KATEGORIAK else None, "leiras": leiras, "adag": adag or None, "ido_perc": ido or None, "kedvenc": kedvenc,
            "cimkek": [c for c in cimkek.split(",")],
            "hozzavalok": [x for x in hv.fillna("").astype(str).to_dict("records") if x["nev"].strip()],
            "lepesek": [re.sub(r"^\s*\d+[.)]\s*", "", l) for l in lepesek.splitlines()],
            "jegyzet": jegyzet, "forras": forras,
            "kep_utvonal": (regi or {}).get("kep_utvonal") or r.get("kep_utvonal"),
            "eredeti_utvonal": (regi or {}).get("eredeti_utvonal") or r.get("eredeti_utvonal"),
        }
        if kep_torles and uj["kep_utvonal"]:
            db.fajl_torol(uj["kep_utvonal"])
            uj["kep_utvonal"] = None
        if uj_kep is not None:
            if uj["kep_utvonal"]:
                db.fajl_torol(uj["kep_utvonal"])
            uj["kep_utvonal"] = db.fajl_feltolt(uj_kep.getvalue(), uj_kep.name, "kepek")
        mentett = db.ment(uj, recept_id)
    except Exception as e:
        st.error(f"Nem sikerült menteni: {e}")
        return
    st.toast(f"Elmentve: {mentett['cim']}")
    ss.pop("hv_szerk", None)
    if elotolt and sor:  # beolvasási sor: jöhet a következő
        kov = sor.pop(0)
        _nezet("szerkeszt", None, kov)
    else:
        _nezet("recept", mentett["id"])
    st.rerun()


# ---------- beolvasás ----------
def _beolvas():
    ss = st.session_state
    st.button("← Vissza", on_click=_nezz, args=("lista",))
    st.markdown("### 📷 Recept beolvasása")
    st.caption("Három út: weboldal-link, fotó/PDF feltöltése, vagy képernyőfotó beillesztése. "
               "Egy recept több oldala egyszerre is mehet. Telefonon és iPaden a „Fotó készítése” is választható.")
    link = st.text_input("🔗 Recept linkje", placeholder="https://www.nosalty.hu/recept/…", key="beolv_link")
    fajlok = st.file_uploader("Fájlok", type=["jpg", "jpeg", "png", "webp", "pdf"], accept_multiple_files=True)

    beill = ss.setdefault("beillesztett", [])  # [(bájtok, név, hash)]
    if paste_image_button is not None:
        st.caption("…vagy készíts képernyőfotót a receptről (pl. weboldalról), és illeszd be:")
        try:
            res = paste_image_button("📋 Beillesztés vágólapról", key="beill_gomb")
        except Exception as e:
            res = None
            st.caption(f"(A beillesztés most nem elérhető: {e})")
        if res is not None and getattr(res, "image_data", None) is not None:
            buf = io.BytesIO()
            res.image_data.convert("RGB").save(buf, format="PNG")
            adat = buf.getvalue()
            h = hashlib.sha1(adat).hexdigest()
            if all(x[2] != h for x in beill):  # ugyanaz a kép újrafuttatáskor ne kerüljön be kétszer
                beill.append((adat, f"beillesztett_{len(beill) + 1}.png", h))
        if beill:
            oszl = st.columns(min(len(beill), 3))
            for i, (adat, nev, h) in enumerate(list(beill)):
                with oszl[i % len(oszl)]:
                    st.image(adat, use_container_width=True)
                    if st.button("✕ Kivesz", key=f"ki_{h}", use_container_width=True):
                        ss.beillesztett = [x for x in beill if x[2] != h]
                        st.rerun()

    megj = st.text_input("Megjegyzés Mirának (nem kötelező)", placeholder="pl. csak a második receptet kérem; kézírás")
    van_anyag = bool(fajlok) or bool(beill) or bool(link.strip())
    if not st.button("Beolvasás", type="primary", disabled=not van_anyag):
        return
    if link.strip() and not (fajlok or beill):  # csak link
        with st.spinner("Rendi olvassa a weboldalt…"):
            try:
                receptek, kep = receptolvaso.linkbol(link, megj)
            except Exception as e:
                st.error(f"A link beolvasása nem sikerült: {e}")
                return
        if not receptek:
            st.warning("Nem találtam receptet ezen az oldalon. Próbáld képernyőfotóval.")
            return
        if kep:
            try:
                receptek[0]["kep_utvonal"] = db.fajl_feltolt(kep, "etel.jpg", "kepek")
            except Exception:
                pass
        ss.beolvasas_sor = receptek[1:]
        ss.pop("hv_szerk", None)
        ss.pop("beolv_link", None)
        _nezet("szerkeszt", None, receptek[0])
        st.rerun()
    adatok = [(f.getvalue(), f.name) for f in (fajlok or [])] + [(a, n) for a, n, _ in beill]
    with st.spinner("Rendi olvassa a receptet…"):
        try:
            receptek = receptolvaso.beolvas(adatok, megj)
        except Exception as e:
            st.error(f"A beolvasás nem sikerült: {e}")
            return
    if not receptek:
        st.warning("Nem találtam receptet a feltöltött anyagban. Próbáld élesebb fotóval, vagy írj megjegyzést.")
        return
    try:  # az eredeti fájlokat eltesszük (képek kicsinyítve)
        utak = "\n".join(db.fajl_feltolt(a, n, "eredeti") for a, n in adatok)
    except Exception as e:
        st.warning(f"Az eredeti fájlt nem sikerült eltenni ({e}) – a recept ettől még menthető.")
        utak = None
    for rec in receptek:
        rec["eredeti_utvonal"] = utak
        rec.setdefault("forras", "beolvasott")
    ss.beillesztett = []
    ss.beolvasas_sor = receptek[1:]
    ss.pop("hv_szerk", None)
    _nezet("szerkeszt", None, receptek[0])
    st.rerun()


# ---------- belépési pont ----------
def oldal():
    if not db.aktiv():
        st.warning("A szakácskönyvhöz Supabase kell (SUPABASE_URL, SUPABASE_KEY a Secretsben).")
        return
    nezet = st.session_state.get("konyv_nezet") or ("lista",)
    st.markdown("### 📖 Szakácskönyv")
    try:
        if nezet[0] == "recept":
            _recept(nezet[1])
        elif nezet[0] == "szerkeszt":
            _szerkeszt(nezet[1], nezet[2])
        elif nezet[0] == "beolvas":
            _beolvas()
        else:
            _lista()
    except Exception as e:
        st.error(f"Hiba a szakácskönyvben: {e}")
        st.button("← Vissza a listához", on_click=_nezz, args=("lista",))
