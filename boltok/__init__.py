"""Bolt-nyilvántartás. Új bolt felvétele: egy sor a BOLTOK listába + egy [boltok.<kod>] szekció a Secretsben.

Az eszközök Mira felé "<boltkód>__<eszköznév>" néven mennek (pl. kifli__search_products),
így több bolt azonos nevű eszközei sem ütköznek.
"""
from .alap import Bolt, hiba_leiras, tiltott
from .konyv_bolt import KonyvBolt
from .mcp_bolt import McpBolt

ELVALASZTO = "__"

# Kifli: Mira csak ezeket kapja meg. Kimarad minden, ami leadott rendelést, fizetést, címet,
# reklamációt, visszaváltást módosít, vagy csak fölösleges tokent visz (pl. GYIK, URL-letöltés).
KIFLI_ENGEDELYEZETT = {
    # keresés, termékinfó, akciók, receptek
    "batch_search_products", "get_product_details", "get_products_composition_batch",
    "get_discounted_items", "search_recipes_by_vector_similarity", "get_recipe_detail",
    "get_announcements",
    # előzmények és szokások
    "fetch_orders", "get_typical_order", "analyze_spending", "get_all_user_favorites",
    # kosár (csak kosár – leadott rendelést nem módosít)
    "get_cart", "add_items_to_cart", "update_cart_item", "remove_cart_item", "repeat_order",
    # bevásárlólisták
    "get_user_shopping_lists_preview", "get_user_shopping_list_detail",
    "create_shopping_list", "add_products_to_shopping_list", "remove_products_from_shopping_list",
    # szállítás és befejezés: csak megnézi, a rendelést Zsuzsa adja le a linkkel
    "get_timeslots_checkout", "get_checkout", "get_checkout_link",
}

BOLTOK: list[Bolt] = [
    KonyvBolt(),  # saját szakácskönyv (Supabase) – nem bolt, de ugyanígy ad eszközöket Mirának
    McpBolt(
        kod="kifli",
        nev="Kifli.hu",
        url="https://mcp.kifli.hu/mcp",
        oauth=True,
        engedelyezett=KIFLI_ENGEDELYEZETT,
        leiras="Online szupermarket (élelmiszer, háztartás). Hivatalos MCP-szerver.",
    ),
    # Később pl.:
    # DmBolt(kod="dm", nev="dm.hu", ...),
    # McpBolt(kod="kutyatap", nev="…", url="…", fejlecek={…}),
]


def aktiv_boltok() -> list[Bolt]:
    return [b for b in BOLTOK if b.aktiv]


def bolt(kod: str) -> Bolt:
    return next(b for b in BOLTOK if b.kod == kod)


def szetbont(teljes_nev: str) -> tuple[Bolt, str]:
    kod, nev = teljes_nev.split(ELVALASZTO, 1)
    return bolt(kod), nev
