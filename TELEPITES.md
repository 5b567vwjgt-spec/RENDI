# MIRA – telepítés és testreszabás saját családnak

Ez az útmutató annak szól, aki a MIRA-t a saját családjának szeretné beüzemelni, saját Claude-dal.
**Claude-nak:** olvasd végig ezt a fájlt és a `README.md`-t, majd lépésenként vezesd végig a gazdát a telepítésen.
Kulcsot, jelszót soha ne kérj a csevegésbe – azok csak a Streamlit Secretsbe kerülnek, a gazda írja be őket.

## Mi ez?
Egy tabletre (iPad) szánt asszisztens-app (Streamlit + Claude API). Oldalai:
- **Bevásárlás** – Kifli.hu-n keres, kosarat állít össze (rendelést SOHA nem ad le, azt a felhasználó véglegesíti)
- **Szakácskönyv** – saját receptek: fotóról, PDF-ből, weblinkről beolvasva, kategóriákkal
- **Ötletek** – hétköznapi problémákra 2-3 megoldás, ötletfüzettel
- **Nincs itthon Tibor** – otthoni elakadásokban lépésenkénti segítség + Házi tudástár (a ház eszközei, fotók, útmutatók)
- **Utánanézek** – kíváncsiság-társ forrásokkal, jegyzetfüzettel

A repóban **nincs személyes adat**: a receptek, a tudástár, a fotók, a jegyzetek mind a saját Supabase-adatbázisban
vannak. Új telepítés üresen indul.

## Amire szükség van (mind saját fiókkal)
1. **GitHub** – a repó saját másolata (Fork, vagy új repóba másolás)
2. **Streamlit Community Cloud** (share.streamlit.io) – ingyenes tárhely az apphoz
3. **Anthropic API-kulcs** (console.anthropic.com) – Mira „agya”; használat alapján fizetős, egy háztartásnak jellemzően néhány dollár havonta
4. **Supabase** (supabase.com) – ingyenes adatbázis + fájltárhely
5. **Kifli.hu fiók** – annak a nevén, aki vásárol

## 1. Supabase
1. Új projekt (régió: Frankfurt / EU).
2. SQL Editorban futtasd sorban: `sql/00_alap.sql`, `sql/szakacskonyv.sql`, `sql/otletek.sql`, `sql/tibor.sql`, `sql/utananezek.sql`.
   (Mind megismételhető. Fontos a fájlok végén lévő `grant … to service_role` – enélkül 403 hibát kapsz.)
3. Project Settings → API: jegyezd fel a **Project URL**-t és a **secret key**-t (`sb_secret_…`). Ezek a Secretsbe kellenek.

## 2. Streamlit
1. share.streamlit.io → New app → saját repó, `main` ág, `app.py`. Saját címet adhatsz (pl. `dorimira.streamlit.app`).
2. App → Settings → Secrets – a `secrets.toml.example` alapján, ezekkel:
   ```toml
   APP_PASSWORD   = "..."   # az admin (aki az appot gondozza) jelszava
   ZSUZSA_KULCS   = "..."   # a tablet személyes kulcsa: min. 16 karakter, csak betű és szám
   ANTHROPIC_API_KEY = "..."
   SUPABASE_URL   = "https://<projekt>.supabase.co"
   SUPABASE_KEY   = "sb_secret_..."
   MIRA_TITOK     = "..."   # hosszú, véletlen szöveg – ezzel titkosítja a Kifli-belépést
   ```
   Opcionális modell-felülírások: `MODEL`, `IMPORT_MODEL`, `OTLET_MODEL`, `OTLET_OKOS_MODEL`, `TIBOR_MODEL`,
   `TIBOR_OKOS_MODEL`, `UTANA_MODEL`, `UTANA_OKOS_MODEL`. Alap: Haiku, „Okosabb Mira” kapcsolóval Sonnet.
3. Megnyitás → belépés az `APP_PASSWORD`-dal.

## 3. Kifli-belépés (egyszer, az admin csinálja)
Oldalsáv → „🔑 Belépés: Kifli.hu” → új lapon belépés a Kifli-fiókkal → a végén egy „nem elérhető” (localhost) oldal
jön, ez így jó → a teljes címet a címsorból vissza kell másolni az appba → „Belépés befejezése”.
A belépés titkosítva a Supabase-be kerül, újraindítás után is megmarad.

## 4. Telepítés a tabletre
1. Safariban: `https://<app-cím>/?k=<ZSUZSA_KULCS>` → betölt jelszó nélkül.
2. Megosztás → **Főképernyőhöz adás** → „Megnyitás webappként” bekapcsolva → név: MIRA.
3. Ha az ikonról indítva mégis jelszót kér: ott lépj be az admin jelszóval, és az oldalsáv alján nyomd meg az
   „📱 Ez Zsuzsa iPadje – maradjon bejelentkezve” gombot. (Az iOS a főképernyős appnak külön tárhelyet ad.)
4. A tableten a felhasználó a technikai részeket nem látja. Az admin az oldalsáv alján, a „🔒 Tibor” résznél
   jelszóval lép admin módba (Kapcsolat teszt, Megjelenés, Kifli-belépés, napló, tudástár szerkesztése).
5. Beállítások → Megjelenés: családi fotó a menü tetejére (a privát Supabase-tárolóba kerül, nem a repóba).

## 5. Testreszabás (Claude-dal)
Az eredeti egy konkrét családra készült: a felhasználó **Zsuzsa**, a segítő **Tibor**. Ezeket át kell írni.
- Nevek: `grep -rn -i "zsuzs\|tibor" --include=*.py .` – rendszerpromptok (`mira.py`, `otletek.py`, `tibor.py`,
  `utananezek.py`, `boltok/konyv_bolt.py`), oldalcímek és gombfeliratok (`app.py`, `tibor.py`), pl.
  „Nincs itthon Tibor”, „Szólok Tibornak”, „🔒 Tibor”, „Ez Zsuzsa iPadje”.
  Javasolt: tedd a két nevet Secretsbe (pl. `FELHASZNALO`, `SEGITO`), és a promptok onnan vegyék – így a kód
  családfüggetlen marad. A `ZSUZSA_KULCS` neve maradhat, vagy nevezd át (az `app.py`-ban két helyen).
  Az oldal belső neve (`tibor.py`, `url_path="tibor"`, session-kulcsok) maradhat, csak a látható szöveg számít.
- Szokások: a promptok mondják meg, ki milyen eszközt használ (iPad), hogyan szeret kérdezni, mire figyeljen Mira.
  Érdemes a felhasználóval együtt átnézni, mit vár az egyes oldalaktól.
- **Házi tudástár:** üresen indul. Az admin tölti fel az otthoni eszközökkel (név, hely, saját jegyzet, szerelő,
  fotók, útmutató PDF). A „Nincs itthon Tibor” biztonsági szabályai (villany/gáz/víz → lekapcsolás + szakember,
  kártyaszám/jelszó soha a csevegésbe, átverés-ellenőrzés) maradjanak meg. Ha valamihez a felhasználó ne nyúljon
  (pl. kazán, kültéri egység), azt a tudástár jegyzetébe kell írni – Mira betartja.
- Boltok: új bolt a `boltok/__init__.py`-ban (lásd README „Új bolt felvétele”). Rendelés leadása, fizetés tiltott.
- Ikon: `static/` – semleges MIRA-ikon; lecserélhető, de családi fotó NE kerüljön a nyilvános repóba.

## Biztonság – ami ne változzon
- Kulcsok, jelszavak csak a Streamlit Secretsben; a repó nyilvános lehet, ezért személyes adat ne kerüljön bele.
- Mira rendelést nem ad le és nem fizet; a Kifli-eszközök engedélylistán vannak (`boltok/__init__.py`).
- A Supabase-táblák RLS-sel zártak, csak a szerveroldali secret key éri el őket – a `grant … to service_role` kell.

## Ismert csapdák
- Streamlit „magic”: önálló kifejezés-sor kiíródik a képernyőre – mindig `if` utasítást használj.
- `st.image(width=None)` hibát dob az új Streamlitben – `use_container_width=True`.
- Kifli MCP címe perjel nélkül: `https://mcp.kifli.hu/mcp`; csak localhost redirectet enged.
- A Streamlit ingyenes appja használat nélkül elalszik; az első megnyitás ilyenkor fél percig is tarthat.
