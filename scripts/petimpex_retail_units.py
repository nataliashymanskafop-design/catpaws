"""Confirmed CatPaws retail packs, independent of supplier transport cartons."""
from decimal import Decimal

from normalize_feed_prices import normalize_price


# Natalia confirmed this article is sold as six 400 g cans on 2026-12-16.
# Do not infer retail packs from supplier labels such as '(6 шт/уп)': most
# supplier articles with that label are still sold individually on CatPaws.
RETAIL_PACKS = {
    "720474 - 142": {
        "units": 6,
        "name": "Набір вологого корму MERA VITAL Skin Control для дорослих собак при дерматозах та надмірному випаданні шерсті, 6 × 400 г",
    },
}


def retail_pack_price(sku, supplier_unit_price):
    sku = " ".join(str(sku).split())
    units = RETAIL_PACKS.get(sku, {}).get("units", 1)
    return format(Decimal(normalize_price(supplier_unit_price)) * units, "f")


def apply_retail_pack(offer, sku):
    pack = RETAIL_PACKS.get(" ".join(str(sku).split()))
    if not pack:
        return
    for tag in ("name", "name_ua"):
        node = offer.find(tag)
        if node is not None:
            node.text = pack["name"]
    for tag in ("price", "oldprice"):
        node = offer.find(tag)
        if node is not None and node.text is not None:
            node.text = retail_pack_price(sku, node.text)
