"""Explicit CatPaws retail kits; supplier carton labels remain single units."""
from copy import deepcopy
from decimal import Decimal
from normalize_feed_prices import normalize_price

RETAIL_PACKS = {
    "EU842-4": {"component":"EU842","units":4,"name":"Ласощі для котів INABA \"CIAO Stew\" шматочки в пюре тушкована курка, 40 г × 4 шт"},
    "EU844-4": {"component":"EU844","units":4,"name":"Ласощі для котів INABA \"CIAO Stew\" шматочки в пюре тушкована курка з морським гребінцем, 40 г × 4 шт"},
    "EU843-4": {"component":"EU843","units":4,"name":"Ласощі для котів INABA \"CIAO Stew\" шматочки в пюре тушкована курка з лососем, 40 г × 4 шт"},
    "EU841-4": {"component":"EU841","units":4,"name":"Ласощі для котів INABA \"CIAO Stew\" шматочки в пюре тушкована курка з тунцем, 40 г × 4 шт"},
    "720474 - 142 - 6": {
        "component": "720474 - 142", "units": 6,
        "name": "Набір вологого корму MERA VITAL Skin Control для дорослих собак при дерматозах та надмірному випаданні шерсті, 6 × 400 г",
    },
    "720374 - 145 - 6": {
        "component": "720374 - 145", "units": 6,
        "name": "Набір вологого корму MERA VITAL Mobility для дорослих собак при захворюваннях опорно-рухової системи, 6 × 400 г",
    },
}


def retail_pack_price(sku, supplier_unit_price):
    units = RETAIL_PACKS.get(" ".join(str(sku).split()), {}).get("units", 1)
    return format(Decimal(normalize_price(supplier_unit_price)) * units, "f")


def add_retail_packs(root):
    """Derive only confirmed kit SKUs, without changing the original single.

    Supplier quantities are availability indicators (0/1/2), not a physical can
    count: preserve their availability for kits instead of dividing by six.
    Idempotent for already cleaned catalogs. A kit must not inherit a unit GTIN.
    """
    by_sku = {" ".join(str(o.get("id", "")).split()): o for o in root.findall(".//offer")}
    for sku, pack in RETAIL_PACKS.items():
        source = by_sku.get(pack["component"])
        if source is None or sku in by_sku:
            continue
        offer = deepcopy(source)
        offer.set("id", sku)
        for tag in ("vendorCode", "name", "name_ua"):
            node = offer.find(tag)
            if node is None:
                from lxml import etree
                node = etree.SubElement(offer, tag)
            node.text = sku if tag == "vendorCode" else pack["name"]
        for tag in ("barcode", "gtin", "ean"):
            for node in offer.findall(tag):
                offer.remove(node)
        for tag in ("price", "oldprice"):
            node = offer.find(tag)
            if node is not None and node.text is not None:
                node.text = retail_pack_price(sku, node.text)
        source.getparent().append(offer)
    return root
