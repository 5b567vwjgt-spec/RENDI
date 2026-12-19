"""RENDI – vásárlást segítő asszisztens (Streamlit)."""
import base64
import hashlib
import hmac
import io
import json
from pathlib import Path

import streamlit as st
import streamlit.components.v1 as components


def _modulok_frissitese():
    """Frissítés (git push) után a Streamlit a már betöltött saját modulokat (rendi.py, mira.py…) nem tölti
    újra, csak az app.py-t – ilyenkor a régi és az új kód keveredne (pl. AttributeError). Ha bármelyik saját
    .py fájl megváltozott, kidobjuk a régieket a memóriából, és az alábbi importok frissen töltik be őket."""
    import builtins
    import sys
    mappa = Path(__file__).resolve().parent
    try:
        verzio = max(f.stat().st_mtime for f in mappa.rglob("*.py"))
    except ValueError:
        return
    if getattr(builtins, "_rendi_kod_verzio", None) == verzio:
        return
    for nev, m in list(sys.modules.items()):
        fajl = getattr(m, "__file__", None)
        if nev != "__main__" and fajl and Path(fajl).resolve().is_relative_to(mappa):
            del sys.modules[nev]
    builtins._rendi_kod_verzio = verzio


_modulok_frissitese()

import boltok
import elozmeny
import kepek
import mira
import receptek_db
import rendi
import otletek
import tibor
import utananezek
import szakacskonyv_oldal
from szerep import admin
from boltok.oauth import beillesztett_cim, kezi_beillesztes, visszahivas_kezelese

IKON = Path(__file__).parent / "static" / "mira_ikon.png"
st.set_page_config(page_title="RENDI", page_icon=str(IKON) if IKON.exists() else "🛒", layout="centered")

# ---------- Bolt-bejelentkezés visszahívása (új lapon érkezik, jelszó nélkül is kezeljük) ----------
if (uzenet := visszahivas_kezelese()) is not None:
    st.title("Rendi")
    if uzenet.startswith("✅"):
        st.success(uzenet)
    else:
        st.error(uzenet)
    st.stop()


# ---------- Belépés ----------
# Dóri: személyes link (…/?k=<ZSUZSA_KULCS>) – jelszó nélkül, technikai részek nélkül.
# Marci: APP_PASSWORD – admin (Kapcsolat teszt, Megjelenés, Kifli-belépés, napló, tudástár szerkesztése).
def _jo_kulcs(k: str | None) -> bool:
    zk = st.secrets.get("ZSUZSA_KULCS", "")
    return bool(k and zk and len(zk) >= 16 and hmac.compare_digest(k.encode(), zk.encode()))


def _admin_token() -> str:
    """Az admin-süti értéke: a jelszóból és a titokból képzett lenyomat (maga a jelszó nem kerül a sütibe).
    Ha az APP_PASSWORD megváltozik, minden megjegyzett admin-belépés érvényét veszti."""
    alap = (st.secrets["APP_PASSWORD"] + "|" + st.secrets.get("MIRA_TITOK", "")).encode()
    return hmac.new(alap, b"rendi-admin-v1", hashlib.sha256).hexdigest()


def _admin_suti_jo() -> bool:
    try:
        t = st.context.cookies.get("rendi_admin")
    except Exception:
        return False
    return bool(t) and hmac.compare_digest(t.encode(), _admin_token().encode())


def _admin_suti(beallit: bool):
    """Admin-süti beállítása (1 évre) vagy törlése ezen az eszközön."""
    ertek = f"rendi_admin={_admin_token()}; max-age=31536000" if beallit else "rendi_admin=; max-age=0"
    tarolo_js = (f'w.localStorage.setItem("rendi_a", "{_admin_token()}");' if beallit
                 else 'w.localStorage.removeItem("rendi_a");')
    components.html(f"""<script>
    (function() {{
      const ablakok = [];
      try {{ ablakok.push(window.top); }} catch (e) {{}}
      try {{ ablakok.push(window.parent); }} catch (e) {{}}
      for (const w of ablakok) {{
        try {{ w.document.cookie = "{ertek}; path=/; SameSite=Lax; Secure"; }} catch (e) {{}}
        try {{ {tarolo_js} }} catch (e) {{}}
      }}
    }})();
    </script>""", height=0)


def belepes() -> bool:
    ss = st.session_state
    if ss.get("belepve"):
        return True
    k = st.query_params.get("k")
    a = st.query_params.get("a")
    if not ss.get("_kijelentkezett") and a and hmac.compare_digest(a.encode(), _admin_token().encode()):
        ss.belepve, ss.admin = True, True          # Marci eszköze: megjegyzett admin-belépés (localStorage → ?a=)
        ss._admin_suti = True                      # frissítjük a tárolást (újabb egy év)
        del st.query_params["a"]                   # a token ne maradjon a címsorban
        return True
    if not _jo_kulcs(k) and not ss.get("_kijelentkezett") and _admin_suti_jo():  # ugyanez sütiből
        ss.belepve, ss.admin = True, True
        return True
    if not _jo_kulcs(k):  # a főképernyő-ikon a kulcs nélküli címet nyitja: ilyenkor a sütiből jön
        try:
            k = st.context.cookies.get("mira_k")
        except Exception:
            k = None
    if _jo_kulcs(k):
        ss.belepve, ss.admin, ss.kulcs = True, False, k
        return True
    # Ha ez az eszköz már megjegyezte a kulcsot (localStorage / süti), töltsük újra a kulcsos címmel.
    if not k and not ss.get("_kijelentkezett"):  # kijelentkezés után ne töltsön vissza automatikusan
        components.html("""<script>
        (function() {
          const ablakok = [];
          try { ablakok.push(window.top); } catch (e) {}
          try { ablakok.push(window.parent); } catch (e) {}
          for (const w of ablakok) {
            try {
              let a = w.localStorage.getItem("rendi_a");
              if (!a) { const m = w.document.cookie.match(/(?:^|; )rendi_admin=([a-f0-9]+)/); if (m) a = m[1]; }
              if (a && /^[a-f0-9]{64}$/.test(a) && !/[?&]a=/.test(w.location.search)) {
                w.location.replace(w.location.origin + "/?a=" + a);
                return;
              }
              let k = w.localStorage.getItem("mira_k");
              if (!k) { const m = w.document.cookie.match(/(?:^|; )mira_k=([A-Za-z0-9]+)/); if (m) k = m[1]; }
              if (k && /^[A-Za-z0-9]{16,}$/.test(k) && !/[?&]k=/.test(w.location.search)) {
                w.location.replace(w.location.origin + "/?k=" + k);
                return;
              }
            } catch (e) {}
          }
        })();
        </script>""", height=0)
    st.title("RENDI")
    jelszo = st.text_input("Jelszó", type="password")
    marad = st.checkbox("Maradjak bejelentkezve ezen az eszközön", value=True)
    if jelszo:
        if hmac.compare_digest(jelszo.encode(), st.secrets["APP_PASSWORD"].encode()):
            ss.belepve, ss.admin = True, True
            ss._admin_suti = marad
            ss.pop("_kijelentkezett", None)
            if "a" in st.query_params:
                del st.query_params["a"]
            st.rerun()
        st.error("Hibás jelszó.")
    return False


# Admin-süti: belépéskor beállítjuk, Dóri nézetre váltáskor / kijelentkezéskor töröljük.
if (_suti := st.session_state.pop("_admin_suti", None)) is not None:
    _admin_suti(_suti)

if not belepes():
    st.stop()

# A kulcs maradjon a címsorban: ha az iPad később újratölti az oldalt, ne kérjen jelszót.
if st.session_state.get("kulcs") and st.query_params.get("k") != st.session_state.kulcs:
    st.query_params["k"] = st.session_state.kulcs


# ---------- Megjelenés: álló iPad (≈820 pt széles), nagyobb betű és érintési felületek ----------
_CSEVEGO_JS = r"""
(function () {
  if (window.__rendiChat3) return;
  window.__rendiChat3 = true;
  const d = document;
  // 1) Billentyűzet (iPhone/iPad): az alsó beviteli sáv a billentyűzet fölé kerül.
  //    Csak a billentyűzet nyitásakor/zárásakor igazítunk (méretváltozás), gépelés közben SOHA – így nem villódzik.
  const vv = window.visualViewport;
  let utolso = -1;
  function igazit() {
    const also = d.querySelector('[data-testid="stBottom"]');
    if (!also || !vv) return;
    let takar = Math.round(Math.max(0, window.innerHeight - vv.height - vv.offsetTop));
    if (takar < 80) takar = 0;
    if (Math.abs(takar - utolso) < 40) return;   // apró ingadozásra (pl. javaslatsáv) nem reagálunk
    utolso = takar;
    also.style.bottom = takar ? takar + "px" : "";
  }
  if (vv) vv.addEventListener("resize", function () { requestAnimationFrame(igazit); });
  // 2) Fókuszkor egyszer odagörgetünk a mezőhöz (gépelés közben nem).
  d.addEventListener("focusin", function (e) {
    const t = e.target;
    if (t && t.tagName === "TEXTAREA" && t.closest('[data-testid="stChatInput"]')) {
      setTimeout(function () { igazit(); t.scrollIntoView({ block: "nearest" }); }, 400);
    }
  });
  // 3) „Törlés” gomb: csak akkor nyúlunk hozzá, ha tényleg változnia kell.
  function torol(t) {
    const setter = Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, "value").set;
    setter.call(t, "");
    t.dispatchEvent(new Event("input", { bubbles: true }));
    t.focus();
  }
  // 4) Piszkozat: a megkezdett, el nem küldött üzenet megmarad, ha kilépsz vagy átlépsz egy másik oldalra.
  function pkulcs(t) {
    return "rendi_piszkozat:" + location.pathname + ":" + (t.getAttribute("placeholder") || "");
  }
  function pment(t) {
    try {
      if (t.value) localStorage.setItem(pkulcs(t), t.value);
      else localStorage.removeItem(pkulcs(t));
    } catch (e) {}
  }
  function ptorol(t) { try { localStorage.removeItem(pkulcs(t)); } catch (e) {} }
  function pvissza(t) {
    if (t.dataset.rendiPiszkozat) return;
    t.dataset.rendiPiszkozat = "1";
    let v = null;
    try { v = localStorage.getItem(pkulcs(t)); } catch (e) {}
    if (v && !t.value) {
      const setter = Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, "value").set;
      setter.call(t, v);
      t.dispatchEvent(new Event("input", { bubbles: true }));
    }
  }
  const pido = new WeakMap();
  d.addEventListener("input", function (e) {
    const t = e.target;
    if (!(t && t.tagName === "TEXTAREA" && t.closest('[data-testid="stChatInput"]'))) return;
    clearTimeout(pido.get(t));
    pido.set(t, setTimeout(function () { pment(t); }, 300));
  }, true);
  // elküldéskor (Enter vagy a nyíl gomb) a piszkozat törlődik
  d.addEventListener("keydown", function (e) {
    const t = e.target;
    if (e.key === "Enter" && !e.shiftKey && t && t.tagName === "TEXTAREA" && t.closest('[data-testid="stChatInput"]')) {
      clearTimeout(pido.get(t)); ptorol(t);
    }
  }, true);
  d.addEventListener("click", function (e) {
    const gomb = e.target && e.target.closest && e.target.closest('[data-testid="stChatInputSubmitButton"]');
    if (!gomb) return;
    const t = gomb.closest('[data-testid="stChatInput"]').querySelector("textarea");
    if (t && t.value) { clearTimeout(pido.get(t)); ptorol(t); }
  }, true);

  function gombok() {
    d.querySelectorAll('[data-testid="stChatInput"]').forEach(function (doboz) {
      const t = doboz.querySelector("textarea");
      if (!t) return;
      pvissza(t);
      let g = doboz.querySelector(".rendi-torol");
      if (!g) {
        g = d.createElement("button");
        g.type = "button"; g.className = "rendi-torol"; g.textContent = "✕ Törlés";
        g.style.visibility = "hidden";
        g.addEventListener("mousedown", function (e) { e.preventDefault(); });
        g.addEventListener("touchstart", function (e) { e.preventDefault(); torol(t); }, { passive: false });
        g.addEventListener("click", function () { torol(t); });
        doboz.appendChild(g);
      }
      const kell = t.value ? "visible" : "hidden";
      if (g.style.visibility !== kell) g.style.visibility = kell;   // láthatóság, nem display: nem tolja el a lapot
    });
  }
  let varakozik = false;
  function utemez() {
    if (varakozik) return;
    varakozik = true;
    requestAnimationFrame(function () { varakozik = false; gombok(); });
  }
  d.addEventListener("input", utemez, true);
  new MutationObserver(function (lista) {
    // csak akkor nézzük újra, ha új elem került be (pl. újrarajzolt beviteli mező)
    for (const m of lista) { if (m.addedNodes.length) { utemez(); return; } }
  }).observe(d.body, { childList: true, subtree: true });
  gombok();
})();
"""


def _csevego_segito():
    """Telefonos csevegés-segéd (egyszer munkamenetenként): a fő oldalba injektált szkript."""
    if st.session_state.get("_csevego_segito"):
        return
    st.session_state._csevego_segito = True
    kod = json.dumps(_CSEVEGO_JS)
    components.html(f"""<script>
    (function() {{
      const ablakok = [];
      try {{ ablakok.push(window.parent); }} catch (e) {{}}
      for (const w of ablakok) {{
        try {{
          if (w.__rendiChat3) continue;
          const s = w.document.createElement("script");
          s.textContent = {kod};
          w.document.head.appendChild(s);
        }} catch (e) {{}}
      }}
    }})();
    </script>""", height=0)


def ipad_megjelenes():
    css = """
    html { font-size: 17px; }
    section[data-testid="stSidebar"] { width: 260px !important; min-width: 260px !important; }
    .block-container { padding: 2.6rem 1.1rem 4rem 1.1rem !important; }
    .stButton button, .stDownloadButton button, .stLinkButton a, .stFormSubmitButton button { min-height: 46px; }
    [data-testid="stPageLink"] a { min-height: 46px; display: flex; align-items: center; }
    [data-testid="stPageLink"] a p, [data-testid="stPageLink"] a span { font-size: 1.08rem; }
    [data-testid="stChatInput"] textarea { font-size: 17px !important; }
    [data-testid="stChatInput"] { position: relative; }
    .rendi-torol { position: absolute; top: -40px; right: 6px; z-index: 5; height: 34px; padding: 0 14px;
        border-radius: 17px; border: 1px solid rgba(128,128,128,.45); background: var(--background-color, #222);
        color: inherit; font-size: 15px; opacity: .9; }
    [data-testid="stExpander"] summary { min-height: 46px; }
    """
    if not admin():  # Dórinál ne legyenek fejlesztői menük
        css += """
        [data-testid="stToolbarActions"], [data-testid="stMainMenu"], [data-testid="stAppDeployButton"],
        [data-testid="stDecoration"], #MainMenu, footer, .stDeployButton, .stAppDeployButton,
        [data-testid="stStatusWidget"] { display: none !important; }
        """
    # A menü (oldalsáv) gombja mindig látszódjon és könnyen megnyomható legyen – telefonon is.
    css += """
    [data-testid="stExpandSidebarButton"], [data-testid="stSidebarCollapsedControl"] {
        display: flex !important; visibility: visible !important; opacity: 1 !important; }
    [data-testid="stExpandSidebarButton"] button, [data-testid="stSidebarCollapsedControl"] button,
    [data-testid="stExpandSidebarButton"] { min-width: 44px; min-height: 44px; }
    """
    st.markdown(f"<style>{css}</style>", unsafe_allow_html=True)
    _csevego_segito()

    # Kezdőképernyő-ikon és webapp-beállítások a fő dokumentumba (Safari „Főképernyőhöz adás”)
    ikon = Path(__file__).parent / "static" / "apple-touch-icon.png"
    if not ikon.exists() or st.session_state.get("_ikon_kesz"):
        return
    st.session_state._ikon_kesz = True
    b64 = base64.b64encode(ikon.read_bytes()).decode()
    rejt = "1" if not admin() else "0"
    kulcs = st.session_state.get("kulcs", "") if not admin() else ""
    components.html(f"""<script>
    (function() {{
      const ikon = "data:image/png;base64,{b64}";
      const kulcs = "{kulcs}";
      const ablakok = [];
      try {{ ablakok.push(window.parent); }} catch (e) {{}}
      try {{ if (window.top !== window.parent) ablakok.push(window.top); }} catch (e) {{}}
      for (const w of ablakok) {{
        try {{
          const d = w.document;
          d.querySelectorAll('link[rel="apple-touch-icon"]').forEach(e => e.remove());
          const l = d.createElement("link"); l.rel = "apple-touch-icon"; l.href = ikon; d.head.appendChild(l);
          const meta = (n, c) => {{ let m = d.querySelector('meta[name="' + n + '"]');
            if (!m) {{ m = d.createElement("meta"); m.name = n; d.head.appendChild(m); }} m.content = c; }};
          meta("apple-mobile-web-app-capable", "yes");
          meta("mobile-web-app-capable", "yes");
          meta("apple-mobile-web-app-title", "RENDI");
          meta("apple-mobile-web-app-status-bar-style", "black");
          d.title = "RENDI";
          if (kulcs) {{
            // 1) az iPad jegyezze meg a kulcsot (egy évig), 2) a „telepítési cím” a kulcsos link legyen
            d.cookie = "mira_k=" + kulcs + "; max-age=31536000; path=/; SameSite=Lax; Secure";
            try {{ w.localStorage.setItem("mira_k", kulcs); }} catch (e) {{}}
            const cim = w.location.origin + "/?k=" + kulcs;
            const manifest = {{ name: "RENDI", short_name: "RENDI", start_url: cim, scope: w.location.origin + "/",
              display: "standalone", background_color: "#ffffff", theme_color: "#e2735a",
              icons: [{{ src: ikon, sizes: "180x180", type: "image/png" }}] }};
            d.querySelectorAll('link[rel="manifest"]').forEach(e => e.remove());
            const m = d.createElement("link"); m.rel = "manifest";
            m.href = "data:application/manifest+json," + encodeURIComponent(JSON.stringify(manifest));
            d.head.appendChild(m);
          }}
          if (!d.getElementById("mira-rejt")) {{
            const s = d.createElement("style"); s.id = "mira-rejt";
            s.textContent = '[class*="viewerBadge"],[class*="ViewerBadge"],[class*="profileContainer"],[class*="profilePreview"],'
              + '[data-testid="appCreatorAvatar"],[data-testid="stAppViewerBadge"],a[href*="streamlit.io/cloud"],'
              + 'a[href*="share.streamlit.io"],[class*="_link_"][href*="streamlit"]{{display:none!important}}';
            d.head.appendChild(s);
          }}
        }} catch (e) {{}}
      }}
    }})();
    </script>""", height=0)


ipad_megjelenes()


# ---------- Csevegés ----------
def csevegés_oldal():
    ss = st.session_state
    ss.setdefault("uzenetek", [])  # Claude-formátum (eszközhívásokkal együtt)
    ss.setdefault("kijelzo", [])  # amit a képernyőn mutatunk: (szerep, szöveg, napló)

    fej1, fej2 = st.columns([3, 2], vertical_alignment="center")
    fej1.markdown("### 🛒 Bevásárlás")
    if fej2.button("Új beszélgetés", use_container_width=True):
        ss.uzenetek, ss.kijelzo = [], []
        elozmeny.torol("bevasarlas")
        elozmeny.lezar("bevasarlas")
        st.rerun()

    vissza = elozmeny.ajanlat("bevasarlas", ures=not ss.kijelzo)
    if vissza:
        ss.kijelzo = [(x["r"], x["t"], []) for x in vissza]
        ss.uzenetek = [{"role": x["r"], "content": x["t"]} for x in vissza]
        st.rerun()

    for szerep, szoveg, naplo in ss.kijelzo:
        with st.chat_message(szerep):
            if szerep == "assistant":
                kepek.megjelenit(szoveg)
            else:
                st.markdown(szoveg)
            if naplo and ss.get("reszletek"):
                with st.expander("Mit csinált Rendi", expanded=False):
                    st.text("\n".join(naplo))

    kerdes = st.chat_input("Mit vegyünk, mit főzzünk?")
    if not kerdes and ss.get("elokeszitett_kerdes"):  # pl. a Szakácskönyv „Kérdezek róla” gombjából
        kerdes = ss.pop("elokeszitett_kerdes")
    if kerdes:
        elozmeny.lezar("bevasarlas")
        ss.kijelzo.append(("user", kerdes, []))
        with st.chat_message("user"):
            st.markdown(kerdes)
        elotte = len(ss.uzenetek)
        ss.uzenetek.append({"role": "user", "content": kerdes})
        naplo: list[str] = []
        with st.chat_message("assistant"):
            allapot_hely = st.empty()
            szoveg_hely = st.empty()
            allapot_hely.caption("Rendi gondolkodik…")
            try:
                v = mira.valasz(ss.uzenetek, naplo, mira.Kiiro(szoveg_hely, allapot_hely))
            except Exception as e:
                del ss.uzenetek[elotte:]  # a sikertelen kör ne maradjon félkész előzményként
                v = f"Hiba történt: {boltok.hiba_leiras(e)}"
            allapot_hely.empty()
            with szoveg_hely.container():
                kepek.megjelenit(v)
            if naplo and ss.get("reszletek"):
                with st.expander("Mit csinált Rendi", expanded=False):
                    st.text("\n".join(naplo))
        ss.kijelzo.append(("assistant", v, naplo))
        elozmeny.ment("bevasarlas", ss.kijelzo)


# ---------- Kapcsolat teszt (fejlesztéshez) ----------
def teszt_oldal():
    st.markdown("### 🔌 Kapcsolat teszt")
    aktiv = [x for x in boltok.aktiv_boltok() if x.valodi_bolt]
    if not aktiv:
        st.warning("Nincs beállított bolt a Secretsben ([boltok.<kód>] szekció).")
        return
    b = st.selectbox("Bolt", aktiv, format_func=lambda x: x.nev)

    if st.button("Eszközök listázása"):
        try:
            st.session_state.teszt_eszkozok = b.eszkozok()
        except Exception as e:
            st.error(f"Nem sikerült csatlakozni: {boltok.hiba_leiras(e)}")
    if hasattr(b, "nyers_teszt") and st.button("Nyers kapcsolatteszt"):
        with st.spinner("Kérdezem a szervert…"):
            st.code(b.nyers_teszt())

    tools = st.session_state.get("teszt_eszkozok", [])
    if not tools:
        return

    st.caption(f"{len(tools)} eszköz, ebből Rendi {sum(b.mira_hivhatja(t['name']) for t in tools)}-t használhat. "
               "A 🚫 jelűeket nem kapja meg.")
    st.download_button("Eszközlista letöltése (JSON)", json.dumps(tools, ensure_ascii=False, indent=2),
                       file_name=f"{b.kod}_eszkozok.json")
    for t in tools:
        jel = "" if b.mira_hivhatja(t["name"]) else "🚫 "
        with st.expander(f"{jel}{t['name']}"):
            st.write(t["description"])
            st.json(t["input_schema"], expanded=False)

    st.divider()
    nevek = [t["name"] for t in tools if b.mira_hivhatja(t["name"])]
    nev = st.selectbox("Eszköz kipróbálása", nevek)
    args_txt = st.text_area("Paraméterek (JSON)", "{}", height=100)
    if st.button("Futtatás"):
        try:
            args = json.loads(args_txt or "{}")
        except json.JSONDecodeError as e:
            st.error(f"Hibás JSON: {e}")
            return
        try:
            hiba, eredmeny = b.hiv(nev, args)
        except Exception as e:
            st.error(f"Hiba: {boltok.hiba_leiras(e)}")
            return
        if hiba:
            st.error("Hiba")
        else:
            st.success("Kész")
        st.download_button("Eredmény letöltése", eredmeny, file_name=f"{b.kod}_{nev}.txt")
        st.code(eredmeny[:20000])


# ---------- Oldalsáv: boltok állapota ----------
def boltok_oldalsav():
    st.sidebar.markdown("**Boltok**")
    for b in [x for x in boltok.aktiv_boltok() if x.valodi_bolt]:
        oa = getattr(b, "oauth", None)
        if oa is None:
            st.sidebar.write(f"✅ {b.nev}")
            continue
        if not admin():
            if oa.bejelentkezve():
                st.sidebar.write(f"✅ {b.nev}")
            else:
                st.sidebar.warning(f"⚠️ A {b.nev}-kapcsolat megszakadt – szólj Marcinak.")
            continue
        if oa.bejelentkezve():
            c1, c2 = st.sidebar.columns([3, 2])
            c1.write(f"✅ {b.nev}")
            if c2.button("Kilépés", key=f"ki_{b.kod}"):
                oa.kijelentkezes()
                st.rerun()
        else:
            try:
                st.sidebar.link_button(f"🔑 Belépés: {b.nev}", oa.bejelentkezesi_url(), use_container_width=True)
            except Exception as e:
                st.sidebar.error(f"{b.nev}: {boltok.hiba_leiras(e)}")
                continue
            if kezi_beillesztes():
                st.sidebar.caption("1. Új lapon belépsz a boltba. 2. A végén egy „nem elérhető” oldal jön – "
                                   "ez így jó. 3. Másold ki a teljes címet a címsorból, és illeszd be ide:")
                cim = st.sidebar.text_input("Cím a címsorból", key=f"cim_{b.kod}",
                                            placeholder="http://localhost:8765/callback?code=…")
                if st.sidebar.button("Belépés befejezése", key=f"kesz_{b.kod}", disabled=not cim):
                    st.session_state["oauth_uzenet"] = beillesztett_cim(cim)
                    st.rerun()
            else:
                st.sidebar.caption("Új lapon nyílik. Sikeres belépés után gyere vissza ide, és frissítsd az oldalt.")
    if uz := st.session_state.pop("oauth_uzenet", None):
        if uz.startswith("✅"):
            st.sidebar.success(uz)
        else:
            st.sidebar.error(uz)


# ---------- Fejléc: RENDI felirat + családi fotó (a fotó a privát Supabase-tárolóban, NEM a repóban) ----------
FEJLEC_BUCKET, FEJLEC_UT = "haztartas", "app/fejlec.jpg"


@st.cache_data(ttl=3600, show_spinner=False)
def _fejlec_kep() -> bytes | None:
    try:
        return receptek_db.fajl_letolt(FEJLEC_UT, FEJLEC_BUCKET)
    except Exception:
        return None


def fejlec_oldalsav():
    kep = _fejlec_kep() if receptek_db.aktiv() else None
    if kep:
        b64 = base64.b64encode(kep).decode()
        st.sidebar.markdown(
            f"<div style='text-align:center;margin:-2.2rem 0 0.4rem 0'>"
            f"<img src='data:image/jpeg;base64,{b64}' style='width:120px;height:120px;border-radius:50%;"
            f"object-fit:cover;box-shadow:0 2px 8px rgba(0,0,0,.18)'>"
            f"<div style='font-size:1.9rem;font-weight:700;letter-spacing:.35em;margin-top:.4rem;"
            f"padding-left:.35em'>RENDI</div></div>", unsafe_allow_html=True)
    else:
        st.sidebar.markdown("<div style='text-align:center;font-size:1.9rem;font-weight:700;letter-spacing:.35em;"
                            "margin:-2rem 0 .4rem 0;padding-left:.35em'>RENDI</div>", unsafe_allow_html=True)


def megjelenes_oldal():
    st.markdown("### 🎨 Megjelenés")
    if not receptek_db.aktiv():
        st.warning("Ehhez Supabase kell.")
        return
    st.caption("A menü tetején megjelenő fotó. A privát tárolóba kerül – a nyilvános kódban nincs benne.")
    if (kep := _fejlec_kep()):
        st.image(kep, width=160, caption="Jelenlegi fotó")
    f = st.file_uploader("Új fotó (négyzetes kivágás a legszebb)", type=["jpg", "jpeg", "png", "webp"])
    if f is not None and st.button("💾 Mentés", type="primary"):
        try:
            from PIL import Image, ImageOps
            im = ImageOps.exif_transpose(Image.open(io.BytesIO(f.getvalue()))).convert("RGB")
            oldal = min(im.size)  # középre igazított négyzet, kicsinyítve
            bal, fent = (im.width - oldal) // 2, (im.height - oldal) // 2
            im = im.crop((bal, fent, bal + oldal, fent + oldal)).resize((320, 320))
            buf = io.BytesIO()
            im.save(buf, format="JPEG", quality=88)
            r = receptek_db.httpx.post(
                receptek_db._url(f"/storage/v1/object/{FEJLEC_BUCKET}/{FEJLEC_UT}"), content=buf.getvalue(),
                headers=receptek_db._h({"Content-Type": "image/jpeg", "x-upsert": "true"}), timeout=60)
            r.raise_for_status()
            _fejlec_kep.clear()
            receptek_db.fajl_letolt.clear()
            st.toast("Fotó mentve")
            st.rerun()
        except Exception as e:
            st.error(f"Nem sikerült menteni: {e}")


# ---------- Navigáció: bal oldali menü, minden funkció külön oldalon ----------
OLDALAK = {
    "rendi": st.Page(rendi.oldal, title="Rendi", icon=":material/cottage:", url_path="rendi", default=True),
    "naptar": st.Page(rendi.naptar_oldal, title="Naptár", icon=":material/calendar_month:", url_path="naptar"),
    "naplok": st.Page(rendi.naplok_oldal, title="Naplók", icon=":material/auto_stories:", url_path="naplok"),
    "mira": st.Page(csevegés_oldal, title="Bevásárlás", icon=":material/shopping_cart:", url_path="bevasarlas"),
    "szakacskonyv": st.Page(szakacskonyv_oldal.oldal, title="Szakácskönyv", icon=":material/menu_book:",
                            url_path="szakacskonyv"),
    "otletek": st.Page(otletek.oldal, title="Ötletek", icon=":material/lightbulb:", url_path="otletek"),
    "tibor": st.Page(tibor.oldal, title="Nincs itthon Marci", icon=":material/home_repair_service:", url_path="tibor"),
    "utana": st.Page(utananezek.oldal, title="Utánanézek", icon=":material/travel_explore:", url_path="utananezek"),
    "teszt": st.Page(teszt_oldal, title="Kapcsolat teszt", icon=":material/settings_ethernet:", url_path="teszt"),
    "megjelenes": st.Page(megjelenes_oldal, title="Megjelenés", icon=":material/palette:", url_path="megjelenes"),
}
FIOKOK = ("naptar", "naplok", "mira", "szakacskonyv", "otletek", "tibor", "utana")
FO_OLDALAK = ("rendi",) + FIOKOK
menu = {"": [OLDALAK[k] for k in FO_OLDALAK]}
if admin():
    menu["Beállítások"] = [OLDALAK["teszt"], OLDALAK["megjelenes"]]
nav = st.navigation(menu, position="hidden")  # a menüt mi rajzoljuk ki, hogy a fejléc fölé kerülhessen

# Más oldalról kért ugrás (pl. Szakácskönyv → „Kérdezek róla” → Rendi)
if (cel := st.session_state.pop("ugras", None)) in OLDALAK:
    st.switch_page(OLDALAK[cel])

fejlec_oldalsav()
st.sidebar.page_link(OLDALAK["rendi"])
st.sidebar.caption("Fiókok")
for kulcs in FIOKOK:
    st.sidebar.page_link(OLDALAK[kulcs])
if admin():
    st.sidebar.caption("Beállítások")
    st.sidebar.page_link(OLDALAK["teszt"])
    st.sidebar.page_link(OLDALAK["megjelenes"])
st.sidebar.divider()
boltok_oldalsav()
st.sidebar.divider()
if admin():
    st.sidebar.toggle("Részletek (fejlesztői napló)", key="reszletek", value=False)
    try:
        suti = "van" if st.context.cookies.get("mira_k") else "nincs"
    except Exception as e:
        suti = f"nem olvasható ({type(e).__name__})"
    st.sidebar.caption(f"Megjegyzett Dóri-belépés ezen az eszközön (süti): {suti}")
    if st.session_state.get("kulcs") and st.sidebar.button("Vissza Dóri nézetbe", use_container_width=True):
        st.session_state.admin = False
        st.session_state._admin_suti = False
        st.session_state.pop("_ikon_kesz", None)
        st.rerun()
    if (zk := st.secrets.get("ZSUZSA_KULCS", "")) and _jo_kulcs(zk) and st.sidebar.button(
            "📱 Ez Dóri telefonja/iPadje – maradjon bejelentkezve", use_container_width=True,
            help="Dóri nézetére vált, és ez az eszköz megjegyzi, hogy ne kérjen jelszót."):
        st.session_state.kulcs, st.session_state.admin = zk, False
        st.session_state._admin_suti = False  # Dóri eszközén ne maradjon admin-belépés
        st.session_state.pop("_ikon_kesz", None)
        st.rerun()
    if st.sidebar.button("🚪 Kijelentkezés", use_container_width=True,
                         help="Kilép, és ez az eszköz elfelejti a megjegyzett admin-belépést."):
        for k in ("belepve", "admin", "kulcs"):
            st.session_state.pop(k, None)
        st.session_state._admin_suti = False
        st.session_state._kijelentkezett = True
        st.rerun()
else:
    st.session_state.reszletek = False
    with st.sidebar.expander("🔒 Marci"):
        tj = st.text_input("Jelszó", type="password", key="admin_jelszo")
        if tj:
            if hmac.compare_digest(tj.encode(), st.secrets["APP_PASSWORD"].encode()):
                st.session_state.admin = True
                st.session_state.pop("admin_jelszo", None)
                st.rerun()
            st.error("Hibás jelszó.")

nav.run()
