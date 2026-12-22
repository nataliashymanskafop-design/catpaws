from home_food_treats import PAUSED_TREAT_BUNDLE_SKUS, restore_confirmed_treats
import os
import json
import math
import re
from copy import deepcopy
from datetime import datetime
from zoneinfo import ZoneInfo
import time
import requests
from lxml import etree
from generate_feed import DISCONTINUED_SKUS, FORCE_ZERO_SKUS, is_modes_bowl
from josera_stock import JOSERA_URL, read_supplier, map_catalog
from discontinued_products import is_discontinued
from manual_availability import MANUAL_AVAILABLE_SKUS, MANUAL_NO_PROMOTION_SKUS
from doms_availability import DOMS_AVAILABLE_SKUS, DOMS_BRANDS
from mono_black_friday import (
    HOME_FOOD_BLACK_FRIDAY_DISCOUNTS,
    JOSERA_BLACK_FRIDAY_SKUS,
)

# Also disable existing Prom cards after the site stops exporting them.
SITE_ONLY_MODES_SKUS = {"ACRC(W)-1 bronze","ACRC(W)-4 bronze","ACRC(W)-4 golden","ACRC(W)-8 bronze","ACRC(W)-8 golden","ASB(MBF)--24 Oz","ASB(MBF)--32 Oz","ASB(MBF)--64 Oz","ASB(MBF)--96 Oz","ASB(W)-08 Oz","ASB(W)-16 Oz","ASB(W)-24 Oz","ASBH(S)-24 Oz","ASBPP-24 oz violet","ASR(CB)-16 Oz","ASR(CB)-24 Oz","ASR(CB)-32 Oz","ASR(CB)-64 Oz","ASR(CB)-96 Oz","ASR(DST)-16 Oz black","ASR(DST)-24 Oz black","ASR(DST)-32 Oz green","ASR(DST)-64 Oz green","ASR(DST)-96 Oz green","ASR(ETD)-16 oz","ASR(ETD)-24 oz","ASR(ETD)-32 oz","ASR(GMS1)-16 Oz","ASR(SP)-16 Oz","ASR(TRST)-24 Oz","ASR(TRST)-32 Oz","ASR(TRST)-64 Oz","ASR(TRST)-96 Oz","ASR-64 oz","ASR-96 oz","ASR2P(SLE)-24 Oz dual blue","ASR2P(SLE)-32 Oz dual blue","ASR2P(SLE)-64 Oz dual blue","ASR2P(SLE)-96 Oz dual blue","ASRP(FP)-24 Oz black/white","ASRP(FP)-32 Oz black/white","ASRP(M)-24 oz (Bone) black","ASRP(M)-64 oz (Bone) red","ASRP(SLE)- 64 oz violet","ASRP(SLE)- 96 oz violet","ASRP(SLE-C)- 16 oz","ASRP(SLE-C)- 24 oz","ASRP(SLE-C)- 32 oz","ASRP(SLE-C)- 64 oz","ASRP(SLE-C)- 96 oz","ASRP(SLT)- 16 oz blue","ASRP(SLT)- 24 oz blue","ASRP(SLT)- 32 oz blue","ASRP(SLT)- 64 oz blue","ASRP(SLT)- 96 oz blue","ASWT(ETD)-16","ASWT(ETD)-32","ASWTP2P(ST)-32 Oz black","ASWTP2P(ST)-64 Oz black","CCC-CP- 64 oz","CCH-CP- 48 oz","CCH-CP- 96 oz","CDBX(W)","DDBXT(TFM)-1/2 Pt","DDWF-PC-SL-2Qt","DDWF-PC-SL-3Qt","DDWF2B-CP-3 Qt","DDWF2B-RS-3 Qt","FBHD(NS)- 1 Qt","FBR(CB)- 2Qt","FBR(CB)- 3Qt","FBR(CB)- 5Qt","FBR(CNS)-1 Qt","HDE(C)-17","HDE(C)-21","HDN(LP)- 14 golden","HDN(LP)- 17 golden","HDN(LP)- 21 blue","HDN(LP)- 24 red","HDN(MB)- 17","HDN(MB)- 21","HDN(MB)- 24","PF-29"}



# ============================================================
# SETTINGS
# ============================================================

# Unfiltered Prom export created on 2026-10-14, with daily autogeneration.
# All currently exported brands use one authoritative source.
HOROSHOP_URL = "https://catpaws.com.ua/content/export/9ba864d51aeb3249ffc3b374be058b88.xml"

PROM_API_LIST_URL = "https://my.prom.ua/api/v1/products/list"
PROM_API_EDIT_URL = "https://my.prom.ua/api/v1/products/edit"

PROM_API_TOKEN = os.environ["PROM_API_TOKEN"]

BATCH_SIZE = 50
MIN_SOURCE_PRODUCTS = 2000
# Natalia removed this promotion on Prom twice. Keep the supplier's regular
# retail price, but never recreate its sale_price for this exact 18 kg SKU.
NO_PROMOTION_SKUS = {"50005182"} | MANUAL_NO_PROMOTION_SKUS  # BAVARO Task 23/9, 18 kg (2026-11-03).
# Supplier workbook Акція_ТТ_12.2026: exact dates, inclusive. Prom's
# oldprice shortcut chooses a 30-day window. Send the documented explicit
# discount so the campaign ends on the supplier's exact date.
DOMS_DECEMBER_PROMO_SKUS = {
    "023061", "023078", "024952", "015196", "015318", "024990",
    "015233", "015516", "015530", "015110", "022972", "378652",
    "378010", "378492", "018036", "017978", "026536", "017985",
    "018043", "020718", "018128", "76144100", "144117", "019149",
    "011112", "011111", "011115", "011110", "011116", "653606",
    "653644", "653637", "653620",
}
DOMS_DECEMBER_PROMO_START = "07.12.2026"
DOMS_DECEMBER_PROMO_END = "07.01.2027"
# These ten saved cards expose their correct discount in the cabinet and
# storefront, but return discount=null from both documented API read routes.
PROM_STOREFRONT_DISCOUNT_IDS = {
    2977675127, 2977675125, 2977675106, 2977675102, 2977675098,
    2977675092, 2977675084, 2977675069, 2977675061, 2977675055,
}


def doms_december_promotion_is_current(now=None):
    today = (now or datetime.now(ZoneInfo("Europe/Kyiv"))).date()
    return (datetime.strptime(DOMS_DECEMBER_PROMO_START, "%d.%m.%Y").date()
            <= today
            <= datetime.strptime(DOMS_DECEMBER_PROMO_END, "%d.%m.%Y").date())

# The Black Friday selection is managed on the site: Josera 25%,
# JosiDog/JosiCat 15%. Keep its active site price instead of replacing it
# with the supplier's unrelated promotion. A cleared site promotion falls
# back to the normal supplier source, and a changed regular price is checked.
SITE_PROMOTION_SKUS = {
    "50006774", "50012154", "50014376", "50012167", "50012166",
    "50012164", "50012163", "50011945", "50012160", "50012162",
    "50012165", "50009044",
    "50014781", "50014783", "50014801", "50014785", "50014820",
    "50014799", "50014717", "50014818", "50014778", "50014791",
    "50014712", "50014845", "50014718", "50014832", "50014789",
    "50014836", "50014842", "50014821", "50009986", "50005511",
    "50008779", "50005505", "50003279", "50007695", "50010350",
    "50003228", "50005508",
}
# Both cards were checked in the Prom cabinet on 2026-10-14: same feed SKU,
# same JosiDog recipe and 2.7 kg pack. Unknown duplicate groups still stop.
CONFIRMED_DUPLICATE_IDS = {
    "50013180": {3157113607, 2980324957},
    "50013181": {3157113608, 2985134061},
    "50013184": {3157113613, 2979412910},
}


# ============================================================
# HELPERS
# ============================================================

def clean(value):
    if value is None:
        return ""
    return str(value).strip()


def normalize_code(value):
    return re.sub(r"(?<=\d)\s*-\s*(?=\d)", "-", " ".join(clean(value).upper().split()))


def get_text(element, tag):
    node = element.find(tag)

    if node is None or node.text is None:
        return ""

    return node.text.strip()


def parse_price(value):
    value = clean(value)

    if not value:
        return None

    try:
        price = float("".join(value.split()).replace(",", "."))
        return price if math.isfinite(price) else None
    except (ValueError, TypeError):
        return None




OWN_STOCK_URL = "https://nataliashymanskafop-design.github.io/catpaws/own-stock-state.json"


def apply_doms_source(products, own_stock=None):
    """Use the confirmed supplier list while preserving real own stock."""
    if own_stock is None:
        response = requests.get(OWN_STOCK_URL, timeout=60)
        response.raise_for_status()
        own_stock = response.json().get("published_stock")
        if not isinstance(own_stock, dict) or not own_stock:
            raise RuntimeError("Own stock is unavailable; refusing DOMS availability update")
    result = dict(products)
    changed = []
    for sku, original in products.items():
        brand = "".join(ch for ch in get_text(original, "vendor").casefold() if ch.isalnum())
        if brand not in DOMS_BRANDS and sku not in DOMS_AVAILABLE_SKUS:
            continue
        if is_discontinued(sku, get_text(original, "name"), brand):
            continue
        offer = deepcopy(original)
        available = sku in DOMS_AVAILABLE_SKUS or float(own_stock.get(sku, 0) or 0) > 0
        value = "true" if available else "false"
        if offer.get("available") != value:
            changed.append(sku)
        offer.set("available", value)
        result[sku] = offer
    print("DOMS snapshot 2026-12-21 availability changes:", sorted(changed))
    return result


TERRAVET_STATE_URL = "https://nataliashymanskafop-design.github.io/catpaws/terravet-stock-state.json"


def apply_josera_source(products):
    response = requests.get(JOSERA_URL, timeout=60)
    response.raise_for_status()
    supplier = read_supplier(response.content)
    catalog = etree.Element("yml_catalog")
    for offer in products.values():
        catalog.append(deepcopy(offer))
    rows, missing = map_catalog(etree.tostring(catalog), supplier)

    # Prom's workflow calculates a fresh reservation-aware snapshot itself.
    # Do not depend on the timing or Pages cache of the separate feed workflow.
    state_file = os.environ.get("PROM_TERRAVET_STATE_FILE")
    if state_file:
        with open(state_file, encoding="utf-8") as handle:
            state = json.load(handle)
    else:
        response = requests.get(TERRAVET_STATE_URL, timeout=60)
        response.raise_for_status()
        state = response.json()
    snapshot = state.get("josera") or {}
    try:
        generated = datetime.strptime(snapshot["last_sync"], "%Y-%m-%d %H:%M:%S").replace(
            tzinfo=ZoneInfo("Europe/Kyiv"))
    except (KeyError, TypeError, ValueError):
        raise RuntimeError("Josera stock has no valid synchronization timestamp")
    age = (datetime.now(ZoneInfo("Europe/Kyiv")) - generated).total_seconds() / 3600
    stock = state.get("published_stock")
    if not isinstance(stock, dict) or not rows.keys() <= stock.keys() or age > 2 or age < -1:
        raise RuntimeError("Josera TERRAVET stock is stale or incomplete; refusing synchronization")

    result = dict(products)
    for code, row in rows.items():
        key = normalize_code(code)
        offer = deepcopy(products[key])
        offer.set("available", "true" if row["available"] and int(stock[code]) > 0 else "false")
        # Horoshop is authoritative for prices and promotions; supplier stock only.
        result[key] = offer
    print("Josera direct Prom source:", len(rows), "site cards; missing:", missing)
    return result


# ============================================================
# PROM API
# ============================================================

def get_prom_page(headers, params):
    for attempt in range(4):
        try:
            response = requests.get(
                PROM_API_LIST_URL,
                headers=headers,
                params=params,
                timeout=30,
            )
            print("Prom API HTTP:", response.status_code)
            response.raise_for_status()
            return response.json()
        except requests.RequestException as error:
            status = getattr(error.response, "status_code", None)
            transient = isinstance(error, (
                requests.ConnectionError, requests.Timeout,
                requests.exceptions.ChunkedEncodingError,
                requests.exceptions.ContentDecodingError,
                requests.exceptions.JSONDecodeError,
            )) or status in {429, 500, 502, 503, 504}
            if not transient or attempt == 3:
                raise
            print("Retrying Prom API page:", {"last_id": params.get("last_id"),
                  "attempt": attempt + 2, "error": type(error).__name__, "status": status})
            time.sleep(2 ** attempt)


def get_prom_products():

    headers = {
        "Authorization": f"Bearer {PROM_API_TOKEN}",
        "Content-Type": "application/json",
    }

    products = []
    last_id = None
    seen_pages = set()

    print("Downloading products from Prom API...")

    while True:

        params = {
            "limit": 100
        }

        if last_id is not None:
            params["last_id"] = last_id

        data = get_prom_page(headers, params)

        if not isinstance(data, dict) or not isinstance(data.get("products"), list):
            raise RuntimeError("Invalid Prom product list response")
        batch = data["products"]

        if not batch:
            break

        page_ids = tuple(p.get("id") for p in batch)
        if page_ids in seen_pages:
            raise RuntimeError("Prom pagination repeated a page")
        seen_pages.add(page_ids)
        products.extend(batch)

        print(
            "Downloaded Prom products:",
            len(products)
        )

        if len(batch) < 100:
            break

        last_id = batch[-1].get("id")

        if not last_id:
            raise RuntimeError("Prom pagination cursor missing")

    return products


# ============================================================
# HOROSHOP
# ============================================================

def get_horoshop_products():

    print("Downloading Horoshop feed...")

    response = requests.get(
        HOROSHOP_URL,
        timeout=60,
    )

    response.raise_for_status()

    root = etree.fromstring(
        response.content
    )
    restore_confirmed_treats(root)
    validate_source_freshness(root)

    products = {}
    duplicate_skus = set()

    for offer in root.xpath(".//offer"):

        sku = normalize_code(
            get_text(
                offer,
                "vendorCode"
            )
        )

        if not sku:
            continue

        if sku in products:
            previous_code = clean(get_text(products[sku], "vendorCode")).upper()
            current_code = clean(get_text(offer, "vendorCode")).upper()
            if previous_code != current_code:
                raise RuntimeError(f"Different source SKUs normalize to {sku}; refusing ambiguous synchronization")
            duplicate_skus.add(sku)
        products[sku] = offer

    for sku in duplicate_skus:
        products.pop(sku, None)
    print("Ambiguous source SKUs skipped:", sorted(duplicate_skus))

    print(
        "Horoshop products:",
        len(products)
    )

    if len(products) < MIN_SOURCE_PRODUCTS:
        raise RuntimeError("Full Horoshop source is empty or incomplete; refusing synchronization")

    return products


def validate_source_freshness(root):
    value = root.get("date")
    try:
        generated = datetime.strptime(value, "%Y-%m-%d %H:%M").replace(
            tzinfo=ZoneInfo("Europe/Kyiv"))
    except (ValueError, TypeError):
        raise RuntimeError("Horoshop export has no valid generation timestamp")
    age_hours = (datetime.now(ZoneInfo("Europe/Kyiv")) - generated).total_seconds() / 3600
    print("Horoshop export generated:", value, "age hours:", round(age_hours, 2))
    if age_hours > 36 or age_hours < -1:
        raise RuntimeError("Horoshop export is stale or future-dated; refusing outdated prices/promotions")


def get_rafi_skus(horoshop_products):
    # Reuse the complete, freshness-validated catalog. The old standalone
    # RAFI export was removed; a 404 there must not block all Prom updates.
    # RAFI cards are omitted entirely; the owner removes them on Prom manually.
    print("Reading RAFI exclusions from the validated Horoshop catalog...")

    rafi_skus = set()

    for offer in horoshop_products.values():

        vendor = get_text(
            offer,
            "vendor"
        ).casefold()

        if vendor != "rafi":
            continue

        sku = normalize_code(
            get_text(
                offer,
                "vendorCode"
            )
        )

        if sku:
            rafi_skus.add(sku)

    print("RAFI products excluded from Prom updates:", len(rafi_skus))

    return rafi_skus


# ============================================================
# PREPARE PROM PRODUCTS
# ============================================================

def normalize_product_name(value):
    # Normalize punctuation and 2,7/2.7 notation only; do not fuzzy-match titles.
    return "".join(ch for ch in clean(value).casefold() if ch.isalnum())


def prepare_prom_products(prom_products):

    prom_by_sku = {}

    duplicate_skus = set()

    for product in prom_products:

        sku = normalize_code(
            product.get("sku")
        )

        if not sku:
            continue

        if sku in prom_by_sku:

            duplicate_skus.add(sku)
            prom_by_sku[sku].setdefault("_duplicate_cards", []).append(product)

            continue

        prom_by_sku[sku] = product

    print()
    print(
        "Prom products received:",
        len(prom_products)
    )

    print(
        "Prom products with SKU:",
        len(prom_by_sku)
    )

    if duplicate_skus:

        print(
            "Duplicate Prom SKU skipped:",
            sorted(duplicate_skus)
        )

    return prom_by_sku, duplicate_skus


# ============================================================
# BUILD API UPDATE LIST
# ============================================================

def build_updates(
    prom_by_sku,
    duplicate_skus,
    horoshop_products,
    rafi_skus,
):

    updates = []

    unavailable_count = 0
    available_count = 0
    missing_horoshop = 0
    skipped_duplicates = 0
    rafi_count = 0
    verified_duplicate_groups = {}
    missing_items = []

    for sku, prom_product in prom_by_sku.items():

        # Natalia removes these cards manually. Do not mutate or reactivate them.
        # Preserve the older 017954 automatic-unavailability rule unchanged.
        if sku != "017954" and is_discontinued(sku, prom_product.get("name")):
            continue

        # Never send RAFI in update payloads, including obsolete cards that
        # are already absent from the site. Do not delete Prom cards here.
        if sku in rafi_skus or re.search(r"\brafi\b", clean(prom_product.get("name")), re.IGNORECASE):
            rafi_count += 1
            continue

        # ----------------------------------------------------
        # DUPLICATE SKU
        #
        # Не чіпаємо взагалі.
        # ----------------------------------------------------

        if sku in duplicate_skus:
            cards = [prom_product] + prom_product.get("_duplicate_cards", [])
            source = horoshop_products.get(sku)
            source_names = set() if source is None else {
                normalize_product_name(get_text(source, field))
                for field in ("name", "name_ua")
                if get_text(source, field)
            }
            verified = (
                {p.get("id") for p in cards} == CONFIRMED_DUPLICATE_IDS.get(sku)
                and len(cards) == len(CONFIRMED_DUPLICATE_IDS[sku])
                and all(normalize_product_name(p.get("name")) in source_names for p in cards)
            )
            if not verified:
                skipped_duplicates += 1
                continue
            verified_duplicate_groups[sku] = cards

        # ----------------------------------------------------
        # REAL PROM PRODUCT ID
        # ----------------------------------------------------

        prom_id = prom_product.get("id")

        if not prom_id:
            continue

        if (
            sku in SITE_ONLY_MODES_SKUS
            or sku in DISCONTINUED_SKUS
            or sku in FORCE_ZERO_SKUS
            or sku in {code.upper() for code in PAUSED_TREAT_BUNDLE_SKUS}
        ):
            updates.append({"id": prom_id, "presence": "not_available"})
            unavailable_count += 1
            continue

        # ----------------------------------------------------
        # PRODUCT MUST EXIST IN HOROSHOP
        # ----------------------------------------------------

        horoshop_offer = horoshop_products.get(
            sku
        )

        if horoshop_offer is None:

            missing_horoshop += 1
            missing_items.append({"sku": sku, "id": prom_id,
                                  "external_id": prom_product.get("external_id")})
            # The source is now an unfiltered, size-validated full site export.
            # Missing cards are hidden/deleted on the site or use obsolete SKUs;
            # stop selling them on Prom, retaining their price/content.
            updates.append({"id": prom_id, "presence": "not_available"})
            unavailable_count += 1

            continue

        # ----------------------------------------------------
        # AVAILABILITY
        # ----------------------------------------------------

        available_raw = clean(
            horoshop_offer.get("available")
        ).lower()

        available = (
            not is_modes_bowl(horoshop_offer)
            and (sku in MANUAL_AVAILABLE_SKUS
                 or available_raw in ("true", "1", "yes"))
        )

        price = parse_price(get_text(horoshop_offer, "price"))
        oldprice_text = get_text(horoshop_offer, "oldprice")
        oldprice = parse_price(oldprice_text)
        valid_price = price is not None and price > 0
        if sku in NO_PROMOTION_SKUS and valid_price:
            # apply_josera_source puts sale_price in price and the regular
            # price in oldprice. Restore the regular price before clearing the
            # Prom discount, rather than retaining a silently reduced price.
            if oldprice is not None and oldprice > price:
                price = oldprice
            oldprice_text, oldprice = "", None
        has_discount = (
            valid_price and oldprice is not None and oldprice > price
        )
        # Omitted fields leave an existing Prom discount unchanged.
        # The documented API reset is discount=null, not oldprice=0.
        # A malformed source must not accidentally clear an active discount.
        clear_discount = (
            valid_price
            and (not oldprice_text or oldprice is not None)
            and not has_discount
        )

        # Unavailable products keep their base price. Expired discounts
        # still need clearing so they cannot reappear when stock returns.

        if not available:

            item = {
                "id": prom_id,
                "presence": "not_available",
            }
            if clear_discount:
                item["discount"] = None

            updates.append(item)

            unavailable_count += 1

            continue

        # ====================================================
        # PRODUCT IS AVAILABLE
        #
        # Тільки тут дозволено працювати з ціною.
        # ====================================================

        item = {
            "id": prom_id,
            "presence": "available",
        }

        # ----------------------------------------------------
        # CURRENT PRICE
        # ----------------------------------------------------

        if (
            price is not None
            and price > 0
        ):

            item["price"] = price

        # ----------------------------------------------------
        # OLD PRICE / DISCOUNT
        #
        # Передаємо oldprice ТІЛЬКИ коли:
        #
        # 1. товар є в наявності;
        # 2. oldprice існує;
        # 3. price існує;
        # 4. oldprice > price.
        #
        # Коли акції немає, явно видаляємо попередню знижку Prom.
        # discount та oldprice не можна передавати разом.
        # ----------------------------------------------------

        if has_discount:
            if sku in DOMS_DECEMBER_PROMO_SKUS and doms_december_promotion_is_current():
                item["price"] = oldprice
                item["discount"] = {
                    "type": "amount",
                    "value": round(oldprice - price, 2),
                    "date_start": DOMS_DECEMBER_PROMO_START,
                    "date_end": DOMS_DECEMBER_PROMO_END,
                }
            else:
                item["oldprice"] = oldprice
        elif clear_discount:
            # Explicitly clear expired promotions via the Prom API.
            item["discount"] = None

        updates.append(item)

        available_count += 1

    by_id = {item["id"]: item for item in updates}
    for sku, cards in verified_duplicate_groups.items():
        template = by_id.get(cards[0]["id"])
        if template is None:
            continue
        for card in cards[1:]:
            updates.append({**template, "id": card["id"]})
            if template["presence"] == "available":
                available_count += 1
            else:
                unavailable_count += 1
    print("Verified duplicate groups synchronized:", sorted(verified_duplicate_groups))

    print()
    print("=" * 60)
    print("PROM UPDATE PREPARED")
    print("=" * 60)

    print(
        "Available products:",
        available_count
    )

    print(
        "Unavailable products:",
        unavailable_count
    )

    print(
        "Prom SKU missing in Horoshop:",
        missing_horoshop
    )

    print(
        "Duplicate SKU skipped:",
        skipped_duplicates
    )

    print(
        "RAFI products omitted from synchronization:",
        rafi_count
    )

    print(
        "Total products prepared:",
        len(updates)
    )
    print("Products absent from full site export (disabled on Prom):", missing_items)
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary and (missing_items or duplicate_skus):
        with open(summary, "a", encoding="utf-8") as handle:
            handle.write(f"Source coverage: {missing_horoshop} unmatched SKUs; "
                         f"{skipped_duplicates} duplicate SKUs skipped.\n")
            handle.write(f"Unmatched SKU/IDs: {missing_items}\n")
            handle.write(f"Duplicate SKUs: {sorted(duplicate_skus)}\n")

    return updates


# ============================================================
# SEND UPDATES TO PROM
# ============================================================

def prices_equal(left, right):
    left, right = parse_price(left), parse_price(right)
    return (left is not None and right is not None
            and math.isfinite(left) and math.isfinite(right)
            and abs(left - right) <= 0.011)


def discount_amount(product):
    discount = product.get("discount")
    if not discount:
        return 0.0
    value = parse_price(discount.get("value"))
    if value is None:
        return None
    if discount.get("type") == "percent":
        base = parse_price(product.get("price"))
        return None if base is None else base * value / 100
    if discount.get("type") == "amount":
        return value
    return None


def discount_is_current(discount):
    if not discount:
        return False
    today = datetime.now(ZoneInfo("Europe/Kyiv")).date()
    for field, boundary in (("date_start", "start"), ("date_end", "end")):
        value = discount.get(field)
        if value:
            try:
                day = datetime.strptime(value, "%d.%m.%Y").date()
            except (ValueError, TypeError):
                return False
            if (boundary == "start" and day > today) or (boundary == "end" and day < today):
                return False
    return True


def state_mismatches(item, product):
    if product is None:
        return ["product missing from API readback"]
    failures = []
    if "presence" in item and product.get("presence") != item["presence"]:
        failures.append("presence")
    # Prom stores the regular price plus a discount, while oldprice requests
    # contain a discounted price and the regular price separately.
    expected_base = item.get("oldprice", item.get("price"))
    if expected_base is not None and not prices_equal(product.get("price"), expected_base):
        failures.append("price")
    if "oldprice" in item:
        expected_discount = item["oldprice"] - item["price"]
        if not prices_equal(discount_amount(product), expected_discount):
            failures.append("discount")
        elif expected_discount > 0 and not discount_is_current(product.get("discount")):
            failures.append("discount dates")
    elif "discount" in item and item["discount"] is None:
        if product.get("discount") is not None:
            failures.append("discount")
    elif item.get("discount") is not None:
        expected = item["discount"]
        actual = product.get("discount") or {}
        expected_amount = expected["value"]
        if expected["type"] == "percent":
            expected_amount = item["price"] * expected_amount / 100
        if not prices_equal(discount_amount(product), expected_amount):
            failures.append("discount")
        if any(actual.get(field) != expected.get(field)
               for field in ("date_start", "date_end")):
            failures.append("discount dates")
    return failures


def post_batch(batch):
    response = requests.post(
        PROM_API_EDIT_URL,
        headers={"Authorization": f"Bearer {PROM_API_TOKEN}",
                 "Content-Type": "application/json"},
        json=batch, timeout=60,
    )
    response.raise_for_status()
    result = response.json()
    if not isinstance(result, dict):
        raise RuntimeError("Prom returned a non-object update response")
    print("Prom acknowledgment:", len(result.get("processed_ids", [])),
          "errors:", result.get("errors", {}),
          "warnings:", result.get("warnings", {}))
    return result


def storefront_confirms_current_price(item, product):
    if (item['id'] not in PROM_STOREFRONT_DISCOUNT_IDS
            or normalize_code(product.get('sku')) not in DOMS_DECEMBER_PROMO_SKUS
            or product.get('discount') is not None
            or not doms_december_promotion_is_current()
            or not item.get('discount')
            or item['discount'].get('type') != 'amount'):
        return False
    # Use the actual marketplace product page (the buyer-facing price), not
    # the legacy shop subdomain, which can expose a different representation.
    url = f"https://prom.ua/ua/p{item['id']}-suhoj-korm-dlya.html"
    response = requests.get(url, timeout=30)
    response.raise_for_status()
    root = etree.HTML(response.content)
    expected_price = item['price'] - item['discount']['value']
    for raw in root.xpath('//script[@type="application/ld+json"]/text()'):
        data = json.loads(raw)
        if not isinstance(data, dict) or data.get('@type') != 'Product':
            continue
        offer = data.get('offers') or {}
        if (normalize_code(data.get('sku')) != normalize_code(product.get('sku'))
                or offer.get('priceCurrency') != 'UAH'
                or not prices_equal(offer.get('price'), expected_price)
                or offer.get('availability', '').rsplit('/', 1)[-1] != 'InStock'):
            return False
        # The marketplace page exposes its crossed-out regular price through
        # old_price/data-qaprice; the shop page used data-product-price.
        # Retain both layouts and still require the exact regular price.
        normal_prices = root.xpath(
            '//*[@data-qaid="old_price"]/@data-qaprice | '
            '//*[@data-product-price]/@data-product-price'
        )
        return any(prices_equal(re.sub(r'[^\d.,]', '', value), item['price'])
                   for value in normal_prices)
    return False


def readback(updates):
    products = {str(p["id"]): p for p in get_prom_products()}
    # Prom's paginated list can lag behind its saved product cards. Confirm
    # mismatches against the documented individual product endpoint before
    # retrying a write; never accept an acknowledgment in place of actual data.
    for item in updates:
        product_id = str(item["id"])
        if not state_mismatches(item, products.get(product_id)):
            continue
        response = requests.get(
            f"https://my.prom.ua/api/v1/products/{product_id}",
            headers={"Authorization": f"Bearer {PROM_API_TOKEN}"}, timeout=30,
        )
        response.raise_for_status()
        detail = response.json().get("product")
        if not isinstance(detail, dict) or str(detail.get("id")) != product_id:
            raise RuntimeError(f"Invalid Prom individual product readback: {product_id}")
        products[product_id] = detail
        print("Individual Prom readback:", {"id": product_id,
              "mismatches": state_mismatches(item, detail)})
    states = {str(item["id"]): state_mismatches(item, products.get(str(item["id"])))
              for item in updates}
    for item in updates:
        product_id = str(item['id'])
        failures = states[product_id]
        if (failures and set(failures) <= {'discount', 'discount dates'}
                and storefront_confirms_current_price(item, products[product_id])):
            # Verify today's customer price independently. Do not represent the
            # absent API dates as verified: exact dates were checked in the
            # cabinet; the API continues receiving the explicit supplier period.
            states[product_id] = []
            print('Prom storefront price verified; API discount/dates unavailable:',
                  {'id': product_id, 'sku': products[product_id].get('sku'),
                   'price': item['price'] - item['discount']['value'],
                   'requested_period': [DOMS_DECEMBER_PROMO_START, DOMS_DECEMBER_PROMO_END]})
    for item in updates:
        product = products.get(str(item["id"]), {})
        code = normalize_code(product.get("sku"))
        control = (code in {sku.upper() for sku in PAUSED_TREAT_BUNDLE_SKUS}
                   or code in {"653651", "5578", "018197", "7000008", "50014710", "50014710Р", "30001660_BOX", "50009044", "50005182", "7010029", "70100_BOX3", "70100_BOX4"}
                   or code in DOMS_DECEMBER_PROMO_SKUS
                   or code in JOSERA_BLACK_FRIDAY_SKUS
                   or code in HOME_FOOD_BLACK_FRIDAY_DISCOUNTS
                   or code in MANUAL_AVAILABLE_SKUS
                   or code.split("*", 1)[0] in {"50009045", "50009211", "50012991", "50009209", "50012493"}
                   or "homie" in clean(product.get("name")).casefold()
                   or bool(re.fullmatch(r"\d+-\d+(?:-\d+)*", code)))
        if control or states[str(item["id"])]:
            print("Readback detail:", {"sku": product.get("sku"), "expected": item,
                  "actual": {key: product.get(key) for key in ("id", "price", "presence", "discount", "quantity_in_stock", "in_stock", "status")}})
            if "homie" in clean(product.get("name")).casefold():
                gift_fields = [key for key, value in product.items()
                               if re.search(r"подар|gift", json.dumps(value, ensure_ascii=False), re.IGNORECASE)]
                print("Homie gift content audit:", {"sku": product.get("sku"),
                      "id": product.get("id"), "gift_mentions_in_fields": gift_fields})
    return states


def send_updates(updates, initial_products):
    initial = {str(p["id"]): p for p in initial_products}
    changed = [item for item in updates
               if state_mismatches(item, initial.get(str(item["id"])))]
    print("Already matching:", len(updates) - len(changed))
    print("Products needing changes:", len(changed))
    for start in range(0, len(changed), BATCH_SIZE):
        post_batch(changed[start:start + BATCH_SIZE])
        time.sleep(0.5)

    # A 200 response is not proof of a write. Read actual states even when
    # processed_ids is empty, and count already-matching goods separately.
    states = readback(updates)
    pending = [item for item in updates if states[str(item["id"])]]
    if pending:
        print("Readback mismatches, retrying:",
              {str(item["id"]): states[str(item["id"])] for item in pending})
        time.sleep(2)
        for start in range(0, len(pending), BATCH_SIZE):
            post_batch(pending[start:start + BATCH_SIZE])
            time.sleep(0.5)
        states = readback(updates)

    errors = {pid: fields for pid, fields in states.items() if fields}
    verified = [item["id"] for item in updates if not states[str(item["id"])]]
    print("Verified actual Prom states:", len(verified), "/", len(updates))
    for sku in ("653651", "5578", "018197", "7000008"):
        for product in initial_products:
            if normalize_code(product.get("sku")) == sku:
                print("Control SKU", sku, "ID", product["id"],
                      "readback:", states.get(str(product["id"]), "not in source"))
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as handle:
            handle.write("## Prom synchronization\n")
            handle.write(f"Verified: {len(verified)}/{len(updates)}. "
                         f"Changed requests: {len(changed)}. "
                         f"Mismatches: {len(errors)}.\n")
            if errors:
                handle.write(f"Unconfirmed product IDs/fields: {errors}\n")
    return verified, errors


# ============================================================
# MAIN
# ============================================================

def main():

    prom_products = get_prom_products()

    actual_skus = {normalize_code(product.get("sku")) for product in prom_products}
    print("Paused HOME FOOD sets absent from Prom:",
          sorted(sku for sku in PAUSED_TREAT_BUNDLE_SKUS if normalize_code(sku) not in actual_skus))

    horoshop_products = (
        get_horoshop_products()
    )

    horoshop_products = apply_josera_source(horoshop_products)
    horoshop_products = apply_doms_source(horoshop_products)

    rafi_skus = get_rafi_skus(horoshop_products)

    prom_by_sku, duplicate_skus = (
        prepare_prom_products(
            prom_products
        )
    )

    spacing_matches = [
        {"prom_sku": p.get("sku"), "site_sku": get_text(horoshop_products[sku], "vendorCode"),
         "id": p.get("id")}
        for sku, p in prom_by_sku.items()
        if sku in horoshop_products
        and clean(p.get("sku")).upper() != clean(get_text(horoshop_products[sku], "vendorCode")).upper()
    ]
    print("Matched SKU spacing differences:", len(spacing_matches), spacing_matches)

    updates = build_updates(
        prom_by_sku,
        duplicate_skus,
        horoshop_products,
        rafi_skus,
    )

    successful_ids, errors = (
        send_updates(updates, prom_products)
    )

    print()
    print("=" * 60)
    print("PROM UPDATE FINISHED")
    print("=" * 60)

    print(
        "Products checked:",
        len(updates)
    )

    print(
        "Verified matching products:",
        len(successful_ids)
    )

    print(
        "Products with errors:",
        len(errors)
    )

    if errors:

        print()
        print("ERRORS:")

        for product_id, error in errors.items():

            print(
                product_id,
                error
            )

    if errors:
        raise RuntimeError(f"Prom state verification failed for {len(errors)} products")

    print()
    print("=" * 60)

    print(
        "SAFETY RULE:"
    )

    print(
        "Unavailable products: "
        "base price is preserved; ended discounts are cleared."
    )

    print(
        "Their price and oldprice "
        "are NEVER sent to Prom."
    )

    print("=" * 60)


# ============================================================
# RUN
# ============================================================

if __name__ == "__main__":
    main()






