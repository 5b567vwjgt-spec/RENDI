# MIRA – vásárlást segítő asszisztens

Streamlit app, amelyben Mira (Claude Haiku) webshopokban segít vásárolni: keres, összehasonlít, kosarat állít össze.
**Rendelést soha nem véglegesít** – azt mindig a felhasználó adja le a bolt saját appjában.

## Felépítés
- `app.py` – felület: Mira csevegés + Kapcsolat teszt oldal (fejlesztéshez)
- `mira.py` – Claude tool-use ciklus, rendszerprompt
- `boltok/` – cserélhető bolt-modulok
  - `alap.py` – közös `Bolt` felület + tiltott műveletek (checkout, fizetés)
  - `mcp_bolt.py` – általános MCP-alapú bolt (OAuth vagy statikus fejléc)
  - `oauth.py` – OAuth 2.1 (PKCE, dinamikus kliensregisztráció, tokenfrissítés)
  - `__init__.py` – bolt-nyilvántartás (`BOLTOK`)

## Szakácskönyv
- `szakacskonyv_oldal.py` – lista/keresés/szűrők, receptnézet, szerkesztő, beolvasás (PDF, fotó)
- `receptek_db.py` – Supabase `receptek` tábla + `receptek` Storage bucket (SQL: `sql/szakacskonyv.sql`)
- `receptolvaso.py` – beolvasás Claude-dal (fájl, beillesztett kép, weboldal-link: JSON-LD vagy oldalszöveg) (kézíráshoz: `IMPORT_MODEL = "claude-sonnet-5-5"`)
- `boltok/konyv_bolt.py` – Mira eszközei: `konyv__keres`, `konyv__osszetevokbol`, `konyv__link_beolvas`, `konyv__mutat`, `konyv__ment`

## Ötletek
- `otletek.py` – problémamegoldó Mira (alap Haiku, „Okosabb Mira” = Sonnet), fotó csatolható, webes keresés kapcsolható;
  Ötletfüzet (`otletek` tábla, SQL: `sql/otletek.sql`) állapottal: ötlet / bevált / nem vált be

## Nincs itthon Tibor
- `tibor.py` – lépésenkénti segítő fotó/képernyőkép alapján (biztonsági szabályokkal: nincs kártyaszám/jelszó a csevegésben,
  átverés-ellenőrzés, villany/gáz/víz → szakember), „Szólok Tibornak” üzenet, „Megoldódott” → jegyzet
- 🏠 Házi tudástár: `eszkozok` tábla + `haztartas` bucket (SQL: `sql/tibor.sql`) – Tibor jegyzete, szerelő, útmutató (PDF/fotó),
  több fotó feliratokkal (`kepek` oszlop); 📸 tömeges fotófeltöltés – Mira (Sonnet) besorolja az eszközökhöz;
  Mira a `tudastar_fotok` eszközzel össze tudja vetni Zsuzsa fotóját a jó állapottal

## Utánanézek
- `utananezek.py` – kíváncsiság-társ (családfa, őstörténet, közélet, bármi) webes kereséssel és forráslistával;
  közéletben kiegyensúlyozott, őstörténetben tudományos vs. alternatív szétválasztva; régi iratok kiolvasása fotóról;
  📒 Jegyzetfüzet témák szerint (`jegyzetek` tábla, SQL: `sql/utananezek.sql`). Családfa-nyilvántartás: későbbi lépés.

## Közös beszélgetés-motor
- `ugynok.py` – `Beallitas` + `futtat()` + `csevego()`: fotó, webes keresés (források a válasz végén), „Okosabb Mira” (Haiku → Sonnet). Az Ötletek és a
  Nincs itthon Tibor oldal erre épül; új hasonló oldal = egy `Beallitas` (rendszerprompt + eszközök).

## Új bolt felvétele
1. Ha van MCP-szervere: egy új `McpBolt(...)` sor a `boltok/__init__.py`-ban.
   Ha nincs: új osztály a `Bolt` mintájára (API vagy később böngésző).
2. Új `[boltok.<kód>]` szekció a Secretsben.

Az eszközök Mira felé `<boltkód>__<eszköz>` néven mennek, így nem ütköznek.

## Telepítés
Lásd **[TELEPITES.md](TELEPITES.md)** – lépésenként, saját családra szabva is.
