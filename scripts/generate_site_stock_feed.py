from home_food_treats import PAUSED_TREAT_BUNDLE_SKUS, restore_confirmed_treats
import json
import os
from collections import Counter
from datetime import datetime
from zoneinfo import ZoneInfo

from lxml import etree

from generate_home_food_stock import download
from generate_feed import FORCE_ZERO_SKUS, is_modes_bowl
from normalize_feed_prices import normalize_price
from petimpex_retail_units import add_retail_packs
from generate_petimpex_catalog import OUTPUT_FILE as CLEAN_PETIMPEX_FILE
from discontinued_products import is_discontinued_offer
from manual_availability import MANUAL_AVAILABLE_SKUS


# Актуальний фід каталогу сайту. На відміну від Mono-фідів, тут не
# застосовуються обмеження за ціною, брендом або категорією.
CATALOG_XML_URL = os.environ.get(
    "SITE_CATALOG_XML_URL",
    "https://catpaws.com.ua/content/export/662cd88f90355628d5b10786f126be34.xml",
)
OUTPUT_FILE = "public/site-stock-feed.xml"

OWN_STOCK_STATE_FILE = "public/own-stock-state.json"
SUPPLIER_STATE_FILES = (
    "public/home-food-stock-state.json",
    "public/kormax-stock-state.json",
    "public/doms-stock-state.json",
    "public/petimpex-stock-state.json",
    "public/terravet-stock-state.json",
    "public/darwin-stock-state.json",
)
FORCE_ZERO_BRANDS = {"rafi"}
# Site-only override requested by Natalia on 2026-10-28 for MODES Tofu litter.
SITE_FORCE_ZERO_SKUS = {
    "ЗС000355", "ЗС000356", "ЗС000357", "ЗС000358", "ЗС000359",
    # 2026-12-08: Natalia confirmed these NUEVO singles and six-packs unavailable.
    "95105", "95105-6", "95117", "95117-6",
}
# Keep the inquiry status selected manually in Horoshop, even if stock returns.
PRESERVE_INQUIRY_STATUS_SKUS = {
    "ЗС000375",  # Анавірин, eye/nasal drops 10 ml, MODES.
    "ЗС000338",  # Вівадерм, medicinal ointment 25 g, MODES.
}
PETIMPEX_XML_URL = "https://files.petimpex.com/shimanskay/Shimanskaya.xml.yml"
PETIMPEX_STATE_FILE = "public/petimpex-stock-state.json"
PETIMPEX_SITE_CATALOG_XML_URL = (
    "https://catpaws.com.ua/content/export/662cd88f90355628d5b10786f126be34.xml"
)
# Include new site brands in the same PetImpex availability pipeline.
# A fresh supplier feed replaces the site's status; old source snapshots retain
# the manually confirmed site status instead of restoring stale inventory.
PETIMPEX_SITE_VENDORS = {
    "camon", "dolina noteci", "hyponic", "iv san bernard", "mera",
    "maxi paws", "nuevo", "inaba", "mps",
}


def load_petimpex_prices(payload, tracked_skus):
    supplier_root = add_retail_packs(etree.fromstring(payload))
    offers = supplier_root.xpath(".//offer")
    if len(offers) < 1000:
        raise RuntimeError("PetImpex price source is empty or incomplete")
    prices = {}
    for offer in offers:
        sku = clean(offer.get("id"))
        if sku not in tracked_skus:
            continue
        value = offer.findtext("price")
        # Supplier bundles without retail prices must not overwrite site prices.
        if value is None:
            continue
        price = normalize_price(value)
        if float(price) <= 0:
            continue
        prices[sku] = price
    if len(prices) < 300:
        raise RuntimeError(f"PetImpex retail prices are incomplete: {len(prices)}")
    return prices


def clean(value):
    return " ".join(str(value or "").split())


def to_quantity(value):
    try:
        return max(0, int(float(str(value).replace(",", "."))))
    except (TypeError, ValueError):
        return 0


def load_state(path):
    try:
        with open(path, "r", encoding="utf-8") as file:
            state = json.load(file)
    except (OSError, json.JSONDecodeError) as error:
        raise RuntimeError(
            f"Stock state is unavailable or invalid: {path}"
        ) from error

    published_stock = state.get("published_stock")

    if not isinstance(published_stock, dict) or not published_stock:
        raise RuntimeError(f"Stock state is empty or invalid: {path}")

    return {
        clean(sku): to_quantity(quantity)
        for sku, quantity in published_stock.items()
        if clean(sku)
    }


def load_supplier_stock():
    combined = {}

    for path in SUPPLIER_STATE_FILES:
        source_stock = load_state(path)

        for sku, quantity in source_stock.items():
            if sku in combined:
                # Blocked products are forced to zero when building the feed.
                if sku in FORCE_ZERO_SKUS:
                    continue
                raise RuntimeError(
                    f"SKU {sku} occurs in more than one supplier state"
                )

            combined[sku] = quantity

        print(f"Loaded {len(source_stock)} products from {path}")

    return combined


def resolve_quantity(sku, own_stock, supplier_stock):
    own_quantity = own_stock.get(sku, 0)

    # Викуплений товар і повернення фізично лежать у Наталії, тому
    # позитивний залишок власного складу має найвищий пріоритет.
    if own_quantity > 0:
        return own_quantity, "SUPPLIER"

    if sku in supplier_stock:
        return supplier_stock[sku], "supplier"

    # Відсутність джерела залишків не означає відсутність товару.
    # Не змінюємо ручну наявність на сайті; Mono має окремі правила.
    return None, "none"


def build_feed(catalog_root, own_stock, supplier_stock, retail_prices=None,
               petimpex_catalog_root=None, petimpex_availability=None):
    retail_prices = retail_prices or {}
    root = etree.Element(
        "yml_catalog",
        date=datetime.now(ZoneInfo("Europe/Kyiv")).strftime(
            "%Y-%m-%d %H:%M"
        ),
    )
    shop = etree.SubElement(root, "shop")
    offers = etree.SubElement(shop, "offers")

    seen_skus = set()
    source_counts = {"SUPPLIER": 0, "supplier": 0, "none": 0, "petimpex_site": 0, "manual": 0}

    catalog_offers = catalog_root.xpath(".//offer")
    if petimpex_catalog_root is not None:
        # The current general YML includes PETIMPEX cards missing from the older
        # export. Refresh only those public brands; retain every other supplier's
        # original catalog rows and stock rules unchanged.
        current_petimpex = [
            offer for offer in petimpex_catalog_root.xpath(".//offer")
            if clean(offer.findtext("vendor")).casefold() in PETIMPEX_SITE_VENDORS
        ]
        if len(current_petimpex) < 500:
            raise RuntimeError("Current public PETIMPEX site catalog is incomplete")
        catalog_offers = [
            offer for offer in catalog_offers
            if clean(offer.findtext("vendor")).casefold() not in PETIMPEX_SITE_VENDORS
        ] + current_petimpex
        # The Mono-oriented catalog omits Barpi. Include only confirmed manual
        # articles that already exist in the general site catalog; never invent
        # a missing product or broaden the export to other untracked articles.
        present_skus = {clean(offer.findtext("vendorCode")) for offer in catalog_offers}
        catalog_offers += [
            offer for offer in petimpex_catalog_root.xpath(".//offer")
            if clean(offer.findtext("vendorCode")) in MANUAL_AVAILABLE_SKUS
            and clean(offer.findtext("vendorCode")) not in present_skus
        ]
    sku_counts = Counter(clean(item.findtext("vendorCode")) for item in catalog_offers)
    duplicate_skus = {sku for sku, count in sku_counts.items() if sku and count > 1}
    if duplicate_skus:
        print(f"Ambiguous duplicate SKUs omitted from site update: {sorted(duplicate_skus)}")

    for source_offer in catalog_offers:
        sku = clean(source_offer.findtext("vendorCode"))
        vendor = clean(source_offer.findtext("vendor")).casefold()

        if not sku:
            continue

        seen_skus.add(sku)
        # Manual removal in Horoshop must not be undone by a later import.
        if is_discontinued_offer(source_offer):
            continue
        # Never select an arbitrary card when several IDs share the same SKU.
        if sku in duplicate_skus:
            continue
        # MODES bowls and inquiry-only medicines keep the manually selected status.
        # No stock/availability row may overwrite it during a site import.
        if is_modes_bowl(source_offer) or sku in PRESERVE_INQUIRY_STATUS_SKUS:
            continue

        availability = None
        if sku in FORCE_ZERO_SKUS or sku in SITE_FORCE_ZERO_SKUS:
            # A stale catalog or stock state must not restore this product.
            quantity, source = 0, "none"
        elif vendor in FORCE_ZERO_BRANDS:
            # З RAFI більше не працюємо. Товар залишається прихованим у
            # Horoshop, а фід додатково не дозволить повернути наявність.
            quantity, source = 0, "none"
        elif sku in MANUAL_AVAILABLE_SKUS:
            # A confirmed available status is not an exact warehouse count.
            quantity = own_stock.get(sku) or None
            availability, source = True, "manual"
        elif (vendor in PETIMPEX_SITE_VENDORS and own_stock.get(sku, 0) <= 0
              and petimpex_availability is not None and sku in petimpex_availability):
            # A fresh supplier feed supersedes the old manually imported snapshot.
            # Its conditional 2-unit allowance is binary availability, not exact stock.
            availability = petimpex_availability[sku]
            quantity, source = None, "petimpex_site"
        elif vendor in PETIMPEX_SITE_VENDORS and own_stock.get(sku, 0) <= 0:
            # Read only availability already published in the public site catalog.
            # Do not upload a private warehouse snapshot or invent exact stock
            # from the workbook's <10/>10 buckets. This Horoshop export writes
            # available="" for out-of-stock cards. A missing attribute or an
            # unknown status still preserves the manual site status.
            published_available = source_offer.get("available")
            if published_available in {"true", "false", ""}:
                availability = published_available == "true"
            quantity, source = None, "petimpex_site"
        else:
            quantity, source = resolve_quantity(
                sku,
                own_stock,
                supplier_stock,
            )
        source_counts[source] += 1
        if quantity is None and availability is None:
            # Omit the entire row so Horoshop preserves its existing status.
            continue

        offer = etree.SubElement(
            offers,
            "offer",
            id=str(source_offer.findtext("vendorCode") or ""),
            available="true" if (availability if availability is not None else quantity > 0) else "false",
        )
        # Horoshop matches the literal article: keep internal spaces from its catalog.
        etree.SubElement(offer, "vendorCode").text = str(source_offer.findtext("vendorCode") or "")
        if quantity is not None:
            etree.SubElement(offer, "quantity_in_stock").text = str(quantity)
        if sku in retail_prices:
            etree.SubElement(offer, "price").text = normalize_price(retail_prices[sku])
            etree.SubElement(offer, "currencyId").text = "UAH"

    if len(seen_skus) < 2000:
        raise RuntimeError(
            "Site catalog is empty or incomplete: "
            f"only {len(seen_skus)} products"
        )

    # Retail prices are explicitly authorized; discounts, old prices and gifts
    # remain managed on the site and must never be reset by this feed.
    if root.xpath(".//oldprice | .//purchaseprice | .//discount | .//gift"):
        raise RuntimeError("Promotional or purchase price fields are forbidden")

    return root, source_counts


def ensure_paused_bundle_zeros(root):
    """Keep hidden sets unavailable in production stock imports."""
    offers = root.find(".//offers")
    emitted_skus = {offer.findtext("vendorCode") for offer in offers}
    for sku in sorted(PAUSED_TREAT_BUNDLE_SKUS - emitted_skus):
        offer = etree.SubElement(offers, "offer", id=sku, available="false")
        etree.SubElement(offer, "vendorCode").text = sku
        etree.SubElement(offer, "quantity_in_stock").text = "0"


def petimpex_payload():
    if os.path.exists(CLEAN_PETIMPEX_FILE):
        with open(CLEAN_PETIMPEX_FILE, "rb") as handle:
            return handle.read()
    return download(PETIMPEX_XML_URL)


def fresh_petimpex_availability(payload, tracked_skus, now=None):
    source = add_retail_packs(etree.fromstring(payload))
    offers = source.findall(".//offer")
    if len(offers) < 1000:
        raise RuntimeError("Fresh PetImpex availability source is incomplete")
    try:
        updated = datetime.strptime(source.get("date", ""), "%d.%m.%Y %H:%M:%S").replace(tzinfo=ZoneInfo("Europe/Kyiv"))
    except ValueError:
        return None
    current = now or datetime.now(ZoneInfo("Europe/Kyiv"))
    age = (current - updated).total_seconds()
    if not 0 <= age <= 3 * 86400:
        return None
    by_sku = {clean(o.get("id")): o for o in offers}
    result = {}
    for sku in tracked_skus:
        offer = by_sku.get(sku)
        result[sku] = (offer is not None and offer.get("available") == "true"
                       and to_quantity(offer.findtext("quantity_in_stock")) > 0)
    print(f"Fresh PetImpex availability: {updated.isoformat()}, {len(result)} tracked articles")
    return result


def main():
    print("Downloading current CatPaws catalog...")
    catalog_root = etree.fromstring(download(CATALOG_XML_URL))
    restore_confirmed_treats(catalog_root)
    petimpex_catalog_root = etree.fromstring(download(PETIMPEX_SITE_CATALOG_XML_URL))

    own_stock = load_state(OWN_STOCK_STATE_FILE)
    supplier_stock = load_supplier_stock()
    supplier_payload = petimpex_payload()
    petimpex_tracked = load_state(PETIMPEX_STATE_FILE)
    retail_prices = load_petimpex_prices(supplier_payload, petimpex_tracked)
    petimpex_availability = fresh_petimpex_availability(supplier_payload, petimpex_tracked)
    with open("public/terravet-stock-state.json", encoding="utf-8") as handle:
        terravet_state = json.load(handle)
    josera_prices = terravet_state.get("retail_prices", {})
    if not isinstance(josera_prices, dict):
        raise RuntimeError("Invalid TERRAVET retail price state")
    conflicts = set(retail_prices) & set(josera_prices)
    if conflicts:
        raise RuntimeError(f"PetImpex/Josera retail price conflict: {sorted(conflicts)}")
    retail_prices.update(josera_prices)
    print(f"Josera correctly sized retail prices loaded: {len(josera_prices)}")
    root, source_counts = build_feed(
        catalog_root,
        own_stock,
        supplier_stock,
        retail_prices,
        petimpex_catalog_root,
        petimpex_availability,
    )

    ensure_paused_bundle_zeros(root)

    os.makedirs(os.path.dirname(OUTPUT_FILE), exist_ok=True)
    temporary = f"{OUTPUT_FILE}.tmp"
    etree.ElementTree(root).write(
        temporary,
        encoding="UTF-8",
        xml_declaration=True,
        pretty_print=True,
    )
    os.replace(temporary, OUTPUT_FILE)

    offers = root.xpath(".//offer")
    available = sum(
        offer.get("available") == "true"
        for offer in offers
    )
    print(
        "Site stock feed generated: "
        f"{len(offers)} products, {available} available, "
        f"sources: {source_counts}, "
        f"normalized retail prices: {len(root.xpath('.//offer/price'))}"
    )


if __name__ == "__main__":
    main()

