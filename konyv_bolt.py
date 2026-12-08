"""A saját szakácskönyv Mira felé „boltként”: keresés, összetevőkből ajánlás, megnyitás, mentés."""
import json

import receptek_db
import receptolvaso

from .alap import Bolt


def _rovid(r: dict) -> dict:
    out = {"id": r["id"], "cim": r["cim"], "kategoria": r.get("kategoria"), "ido_perc": r.get("ido_perc"), "adag": r.get("adag"),
           "cimkek": r.get("cimkek") or [], "kedvenc": r.get("kedvenc", False)}
    if "_talalat" in r:
        out["egyezo_hozzavalok"] = r["_talalat"]
        out["tovabbi_hozzavalok"] = r["_hianyzik"]
    return out


_RECEPT_PROPS = {
    "cim": {"type": "string"},
    "kategoria": {"type": "string", "enum": receptek_db.KATEGORIAK},
    "leiras": {"type": "string"},
    "adag": {"type": "integer"},
    "ido_perc": {"type": "integer", "description": "teljes elkészítési idő percben"},
    "hozzavalok": {"type": "array", "items": {"type": "object", "properties": {
        "nev": {"type": "string"}, "mennyiseg": {"type": "string"}}, "required": ["nev"]}},
    "lepesek": {"type": "array", "items": {"type": "string"}},
    "cimkek": {"type": "array", "items": {"type": "string"}},
    "jegyzet": {"type": "string"},
    "forras": {"type": "string", "description": "honnan származik (pl. 'Kifli recept', 'saját', 'nagymama', link)"},
    "kep_utvonal": {"type": "string", "description": "csak a link_beolvas által adott értéket add meg"},
}


class KonyvBolt(Bolt):
    kod = "konyv"
    valodi_bolt = False
    nev = "Saját szakácskönyv"
    leiras = ("Zsuzsa saját, elmentett receptjei (beolvasott, beírt, Kifliről elmentett). "
              "Recept-kérdésnél ITT keress először, utána a Kifli receptjei között.")

    @property
    def aktiv(self) -> bool:
        return receptek_db.aktiv() and not self.beallitas.get("kikapcsolva", False)

    def eszkozok(self) -> list[dict]:
        return [
            {"name": "keres", "description": "Keresés a saját receptek között szóra (cím, hozzávaló, címke), "
                                             "maximális elkészítési időre, címkére vagy kedvencekre.",
             "input_schema": {"type": "object", "properties": {
                 "szoveg": {"type": "string", "description": "pl. 'csirke', 'túrós süti' – üres: mind"},
                 "max_ido_perc": {"type": "integer"},
                 "kategoria": {"type": "string", "enum": receptek_db.KATEGORIAK},
                 "cimke": {"type": "string", "description": "pl. gyors, vegetáriánus, ünnepi"},
                 "csak_kedvenc": {"type": "boolean"}}}},
            {"name": "osszetevokbol", "description": "Mit lehet főzni abból, ami itthon van: a saját receptek "
                                                     "rangsorolva aszerint, hány megadott összetevő szerepel bennük.",
             "input_schema": {"type": "object", "properties": {
                 "osszetevok": {"type": "array", "items": {"type": "string"},
                                "description": "pl. ['csirke', 'krumpli', 'tejföl'] – adj meg szinonimát is (krumpli, burgonya)"},
                 "max_ido_perc": {"type": "integer"}}, "required": ["osszetevok"]}},
            {"name": "link_beolvas", "description": "Recept kiolvasása egy weboldal-linkről (NEM ment). "
                                                    "Utána mutasd meg Zsuzsának, és jóváhagyás után mentsd a 'ment' eszközzel.",
             "input_schema": {"type": "object", "properties": {"url": {"type": "string"}}, "required": ["url"]}},
            {"name": "mutat", "description": "Egy saját recept teljes tartalma (hozzávalók, lépések, jegyzet).",
             "input_schema": {"type": "object", "properties": {"id": {"type": "string"}}, "required": ["id"]}},
            {"name": "ment", "description": "Recept mentése a saját szakácskönyvbe (új, vagy 'id'-vel meglévő módosítása – "
                                            "módosításnál a TELJES receptet add meg). Csak Zsuzsa kérésére/jóváhagyásával!",
             "input_schema": {"type": "object", "properties": {
                 "id": {"type": "string", "description": "meglévő recept módosításához"},
                 "recept": {"type": "object", "properties": _RECEPT_PROPS,
                            "required": ["cim", "kategoria", "hozzavalok", "lepesek"]}},
                 "required": ["recept"]}},
        ]

    def hiv(self, nev: str, args: dict) -> tuple[bool, str]:
        args = dict(args or {})
        args.pop("context", None)
        try:
            if nev == "keres":
                rec = receptek_db.lista(args.get("szoveg", ""), args.get("max_ido_perc"),
                                        args.get("cimke"), bool(args.get("csak_kedvenc")), limit=25,
                                        kategoria=args.get("kategoria"))
                return False, json.dumps({"talalatok": [_rovid(r) for r in rec], "db": len(rec)}, ensure_ascii=False)
            if nev == "osszetevokbol":
                rec = receptek_db.osszetevokbol(args.get("osszetevok") or [], args.get("max_ido_perc"))
                return False, json.dumps({"talalatok": [_rovid(r) for r in rec]}, ensure_ascii=False)
            if nev == "link_beolvas":
                receptek, kep = receptolvaso.linkbol(args["url"])
                if not receptek:
                    return True, "Ezen az oldalon nem találtam receptet."
                if kep:
                    try:
                        receptek[0]["kep_utvonal"] = receptek_db.fajl_feltolt(kep, "etel.jpg", "kepek")
                    except Exception:
                        pass
                return False, json.dumps({"receptek": receptek}, ensure_ascii=False)
            if nev == "mutat":
                r = receptek_db.egy(args["id"])
                if not r:
                    return True, "Nincs ilyen recept."
                r = {k: v for k, v in r.items() if k not in ("kereso", "eredeti_utvonal")}
                r["van_kep"] = bool(r.pop("kep_utvonal", None))
                return False, json.dumps(r, ensure_ascii=False, default=str)
            if nev == "ment":
                recept = dict(args.get("recept") or {})
                regi = receptek_db.egy(args["id"]) if args.get("id") else None
                if args.get("id") and not regi:
                    return True, "Nincs ilyen recept, nem módosítható."
                if regi:  # a fájlhivatkozásokat és a kedvenc jelölést megtartjuk
                    for k in ("kep_utvonal", "eredeti_utvonal", "kedvenc"):
                        recept.setdefault(k, regi.get(k))
                r = receptek_db.ment(recept, args.get("id"))
                return False, json.dumps({"mentve": True, "id": r["id"], "cim": r["cim"]}, ensure_ascii=False)
            return True, f"Ismeretlen eszköz: {nev}"
        except Exception as e:
            return True, f"Szakácskönyv-hiba: {e}"
