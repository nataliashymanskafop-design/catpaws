from home_food_treats import PAUSED_TREAT_BUNDLE_SKUS, UNAVAILABLE_TREAT_SKUS, restore_confirmed_treats
import json
import os
import re
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import requests
from lxml import etree
from discontinued_products import DISCONTINUED_SKUS, is_discontinued_offer
from manual_availability import MANUAL_UNAVAILABLE_SKUS, MANUAL_NO_PROMOTION_SKUS


XML_URL = "https://catpaws.com.ua/content/export/5d007701b07c6dab399214f2c0d6743c.xml"

# Попередній опублікований прайс Mono.
# Workflow завантажує його перед запуском цього скрипта.
PREVIOUS_FEED_FILE = "previous-offers-response.json"

DEFAULT_WAREHOUSE_ID = "SUPPLIER"
OWN_STOCK_STATE_FILE = "public/own-stock-state.json"
# Confirmed unavailable; only restore after the supplier confirms stock.
FORCE_ZERO_SKUS = {
    # Natalia confirmed no stock on 2026-11-25; include the 12-pouch bundle.
    "NPSC70465-K2",
    "NPSC70465-K2-12",
    # Confirmed unavailable by Natalia on 2026-11-24.
    "50014714р",  # JOSERA Mini Adult Chicken & Rice (Miniwell), 900 g x 5.
    "254181",  # Start & Go puppy/maternity 10 kg: confirmed unavailable 2026-10-14.
    "ЗС000410",  # MODES VetSmile anti-inflammatory gum gel 25 ml: unavailable 2026-11-10.
    # Exclusion cat food 300 g: confirmed unavailable on 2026-11-11.
    "5194",  # Exclusion Adult Beef, 300 g.
    "5545",  # Exclusion Adult Chicken, 300 g.
    "5198",  # Exclusion Sterilized Beef, 300 g.
    "5201",  # Exclusion Sterilized Tuna, 300 g.
    "6062",  # Exclusion Sterilized Chicken, 300 g.
    "6025",  # Exclusion Sterilized 7+ Chicken, 300 g.
} | UNAVAILABLE_TREAT_SKUS | MANUAL_UNAVAILABLE_SKUS


# Private customer product; exclude from both Mono feeds.
MONO_EXCLUDED_SKUS = {
    "3158100",
    # Natalia excluded hay from Mono on 2026-12-16.
    "ЗС000252",  # Planina Original Mix.
    "ЗС000253",  # Planina Herbal Mint.
    "ЗС000254",  # Planina Detox Hay.
    "ЗС000255",  # Planina Energy Hay.
    # Different packs currently share a vendorCode in the source catalog.
    # A shared Mono code/stock would let the wrong pack be sold at its price.
    "ЗС000378",  # MODES shampoo: 15 ml and 20 x 15 ml.
    "ЗС000379",  # MODES shampoo: 15 ml and 20 x 15 ml.
    "ЗС000441",  # MODES Unofen: 5 ml and 10 ml.
}

# No commercial minimum price; training pads remain allowed.
# Keep RAFI/toilet/bowl/toy exclusions and omit MODES/happyOne litter.
MONO_EXCLUDED_BRANDS = {"rafi", "gattino"}
MONO_EXCLUDED_CATEGORY_IDS = {"1112", "1113", "1119"}


def is_mono_excluded(offer):
    sku = (offer.findtext("vendorCode") or "").strip()
    if sku in MONO_EXCLUDED_SKUS:
        return True

    vendor = "".join((offer.findtext("vendor") or "").split()).casefold()
    name = " ".join((offer.findtext("name") or "").split()).casefold()

    if vendor in MONO_EXCLUDED_BRANDS:
        return True

    # Natalia requested these litters removed from Mono on 2026-12-15.
    # Match the product type so their food, pads and waste bags stay allowed.
    if vendor in {"modes", "модес", "happyone"} and any(
        keyword in name for keyword in ("наповню", "наполн", "litter")
    ):
        return True

    if (offer.findtext("categoryId") or "").strip() in MONO_EXCLUDED_CATEGORY_IDS:
        return True

    # Also protect against missing/changed category mappings. Word matching
    # avoids excluding pet food simply because its name contains "toy breed".
    return bool(re.search(r"\b(?:миска|миски|миску|мисок|bowl|bowls)\b", name)) or any(
        keyword in name for keyword in ("іграш", "игруш", "dog toy", "cat toy", "pet toy")
    ) or bool(re.match(r"toys?\b", name))


def is_modes_bowl(offer):
    vendor = " ".join((offer.findtext("vendor") or "").split()).casefold()
    name = " ".join((offer.findtext("name") or "").split()).casefold()

    return vendor == "modes" and any(
        keyword in name
        for keyword in ("миска", "миски", "bowl")
    )


def apply_confirmed_catalog_prices(root):
    """Apply confirmed promotion removals and correct known stale snapshots."""
    for offer in root.findall(".//offer"):
        if (offer.findtext("vendorCode") or "").strip() not in MANUAL_NO_PROMOTION_SKUS:
            continue
        price = to_int(offer.findtext("price"))
        regular = to_int(offer.findtext("oldprice"))
        if regular > price > 0:
            offer.find("price").text = str(regular)
        for tag in ("oldprice", "old_price"):
            for node in offer.findall(tag):
                offer.remove(node)
    catalog_date = root.get("date", "")
    # The 09:51 export still reflects the temporary kit-on-single edit. The
    # site single was restored and separate kit variants saved afterwards.
    # Correct this exact stale snapshot only; regenerated catalogs own prices.
    if catalog_date and catalog_date <= "2026-12-16 09:51":
        for offer in root.findall(".//offer"):
            if ((offer.findtext("vendorCode") or "").strip() == "720474 - 142"
                    and to_int(offer.findtext("price")) == 1056
                    and "6 × 400 г" in (offer.findtext("name") or "")):
                offer.find("price").text = "176"
                if offer.find("oldprice") is not None:
                    offer.find("oldprice").text = "270"
                offer.find("name").text = (
                    "Вологий корм MERA VITAL Skin Control для дорослих собак "
                    "при дерматозах та надмірному випаданні шерсті, 400 г"
                )
                print("Corrected stale MERA single SKU mistakenly exported as a kit")
    if not catalog_date or catalog_date > "2026-12-15 13:58":
        return
    for offer in root.findall(".//offer"):
        if ((offer.findtext("vendorCode") or "").strip() == "5159"
                and to_int(offer.findtext("price")) == 664):
            # Exclusion Chicken Small Breed 7 kg: confirmed site price 2549.
            # Do not freeze prices in regenerated catalogs or override another price.
            offer.find("price").text = "2549"
            print("Corrected stale Exclusion 5159 price: 664 -> 2549")


STOCK_SOURCES = (
    {
        "name": "HOME FOOD",
        "warehouse_id": "HOME_FOOD",
        "state_file": "public/home-food-stock-state.json",
        "dispatch_days": {0, 1, 2, 3, 4},
        "cutoff_hour": 12,
        "cutoff_minute": 0,
    },
    {
        "name": "Kormax",
        "warehouse_id": "KORMAX",
        "state_file": "public/kormax-stock-state.json",
        "dispatch_days": {0, 1, 2, 3, 4},
        "cutoff_hour": 12,
        "cutoff_minute": 0,
    },
    {
        "name": "DOMS",
        "warehouse_id": "DOMS",
        "state_file": "public/doms-stock-state.json",
        "dispatch_days": {0, 2, 4},
        "cutoff_hour": 15,
        "cutoff_minute": 30,
    },
    {
        "name": "PETIMPEX",
        "warehouse_id": "PETIMPEX",
        "state_file": "public/petimpex-stock-state.json",
        "dispatch_days": {0, 1, 2, 3, 4},
        "cutoff_hour": 12,
        "cutoff_minute": 0,
    },
    {
        "name": "TERRAVET",
        "warehouse_id": "TERRAVET",
        "state_file": "public/terravet-stock-state.json",
        "dispatch_days": {0, 1, 2, 3, 4},
        "cutoff_hour": 12,
        "cutoff_minute": 0,
        "allow_same_day": True,
    },
    {
        "name": "Darwin — Харків",
        "warehouse_id": "DARWIN",
        "state_file": "public/darwin-stock-state.json",
        "dispatch_days": {0, 1, 2, 3, 4},
        "cutoff_hour": 15,
        "cutoff_minute": 30,
        "allow_same_day": True,
        # Darwin є основним джерелом для цих кормів замість PETIMPEX.
        "overrides_warehouses": {"PETIMPEX"},
    },
)


def to_int(value, default=0):
    if value is None:
        return default

    value = "".join(str(value).split()).replace(",", ".")

    if value == "":
        return default

    try:
        return int(float(value))
    except ValueError:
        return default


def get_days_to_dispatch(
    dispatch_days=None,
    cutoff_hour=12,
    cutoff_minute=0,
    allow_same_day=False,
    warehouse_id=None,
):
    now = datetime.now(ZoneInfo("Europe/Kyiv"))
    # Confirmed 30 December: all CatPaws locations resume on 4 January.
    # Calendar-day lead time decreases daily and expires on reopening.
    holiday_start = datetime(2026, 12, 30, tzinfo=now.tzinfo)
    holiday_end = datetime(2027, 1, 4, tzinfo=now.tzinfo)
    if holiday_start <= now < holiday_end:
        return (holiday_end.date() - now.date()).days
    # Confirmed 23 December: DOMS orders after 15:00 ship on 28 December.
    # This dated exception supersedes the earlier Christmas 24 December plan.
    # Count calendar days so the lead time decreases and expires automatically.
    if warehouse_id == "DOMS":
        pause_start = datetime(2026, 12, 23, 15, tzinfo=now.tzinfo)
        next_dispatch = datetime(2026, 12, 28, tzinfo=now.tzinfo)
        if pause_start <= now < next_dispatch:
            return (next_dispatch.date() - now.date()).days
    # Confirmed 24 December: all remaining warehouses accept orders until
    # 12:00, then resume dispatch on 28 December. Includes own SUPPLIER stock.
    # DOMS keeps its earlier pause above. This exception expires automatically.
    pause_start = datetime(2026, 12, 24, 12, tzinfo=now.tzinfo)
    next_dispatch = datetime(2026, 12, 28, tzinfo=now.tzinfo)
    if pause_start <= now < next_dispatch:
        return (next_dispatch.date() - now.date()).days

    # TERRAVET holiday closure: 31 Dec 2026 through 3 Jan 2027 inclusive.
    # After the normal 30 Dec cutoff, the next dispatch is 4 Jan.
    # Keep this exception dated and isolated from other warehouse schedules.
    if warehouse_id == "TERRAVET":
        pause_start = datetime(
            2026, 12, 30, cutoff_hour, cutoff_minute, tzinfo=now.tzinfo
        )
        next_dispatch = datetime(2027, 1, 4, tzinfo=now.tzinfo)
        if pause_start <= now < next_dispatch:
            return (next_dispatch.date() - now.date()).days

    allowed_days = dispatch_days or {0, 1, 2, 3, 4}
    before_cutoff = (now.hour, now.minute) < (
        cutoff_hour,
        cutoff_minute,
    )

    first_day = 0 if allow_same_day else 1

    for days_ahead in range(first_day, 8):
        candidate_weekday = (now.weekday() + days_ahead) % 7

        if candidate_weekday not in allowed_days:
            continue

        if days_ahead == 0 and not before_cutoff:
            continue

        return days_ahead

    return 7


def previous_source_stock(previous_feed, warehouse_id):
    result = {}

    if not previous_feed:
        return result

    for item in previous_feed.get("data") or []:
        code = str(item.get("code") or "").strip()

        if not code:
            continue

        for warehouse in item.get("warehouses") or []:
            if str(warehouse.get("id") or "") != warehouse_id:
                continue

            result[code] = max(0, to_int(warehouse.get("stock")))
            break

    return result


def load_stock_sources(previous_feed):
    stock_by_sku = {}

    for source in STOCK_SOURCES:
        state_file = source["state_file"]

        published_stock = None
        try:
            with open(state_file, "r", encoding="utf-8") as file:
                state = json.load(file)
            published_stock = state.get("published_stock")
        except (OSError, json.JSONDecodeError):
            pass

        if not isinstance(published_stock, dict) or not published_stock:
            published_stock = previous_source_stock(
                previous_feed,
                source["warehouse_id"],
            )

            if not published_stock:
                raise RuntimeError(
                    f'{source["name"]} stock is unavailable in both '
                    f'{state_file} and the previous Mono feed'
                )

            print(
                f'{source["name"]} state is unavailable. '
                'Keeping stock from the previous Mono feed.'
            )

        loaded = 0
        overridden = 0

        for sku, quantity in published_stock.items():
            normalized_sku = " ".join(str(sku).split())

            if not normalized_sku:
                continue

            if normalized_sku in stock_by_sku:
                # Blocked products stay unavailable even in stale duplicate states.
                if normalized_sku in FORCE_ZERO_SKUS:
                    continue
                previous = stock_by_sku[normalized_sku]
                if previous["warehouse_id"] == source["warehouse_id"]:
                    # Legacy tracked aliases differed only by whitespace.
                    # They are one allowance, never two independent stocks.
                    previous["stock"] = max(previous["stock"], max(0, to_int(quantity)))
                    continue
                allowed_overrides = source.get(
                    "overrides_warehouses",
                    set(),
                )

                if previous["warehouse_id"] not in allowed_overrides:
                    raise RuntimeError(
                        f'Duplicate warehouse mapping for SKU '
                        f'{normalized_sku}: {previous["name"]} and '
                        f'{source["name"]}'
                    )

                overridden += 1

            stock_by_sku[normalized_sku] = {
                **source,
                "stock": max(0, to_int(quantity)),
            }
            loaded += 1

        print(
            f'{source["name"]} stock loaded: '
            f'{loaded} products -> {source["warehouse_id"]}; '
            f'overridden: {overridden}'
        )

    return stock_by_sku


def load_own_stock():
    try:
        with open(
            OWN_STOCK_STATE_FILE,
            "r",
            encoding="utf-8",
        ) as file:
            state = json.load(file)
    except (OSError, json.JSONDecodeError):
        print(
            "Exact own stock is unavailable. "
            "Unmapped SUPPLIER products will be published with stock 0."
        )
        return {}

    published_stock = state.get("published_stock")

    if not isinstance(published_stock, dict):
        raise RuntimeError(
            f"Invalid own stock state in {OWN_STOCK_STATE_FILE}"
        )

    own_stock = {
        str(sku).strip(): max(0, to_int(quantity))
        for sku, quantity in published_stock.items()
        if str(sku).strip()
    }

    print(f"Exact own stock loaded: {len(own_stock)} products")
    return own_stock


def build_offer(offer, stock_by_sku, own_stock):
    if is_discontinued_offer(offer) or is_mono_excluded(offer):
        return None

    code = offer.findtext("vendorCode")

    if not code:
        return None

    # Mono must publish the site's exact price, including HOME FOOD promotions.
    price = to_int(offer.findtext("price"))

    # No commercial minimum price. Reject only invalid/non-positive prices.
    if price <= 0:
        return None

    normalized_code = code.strip()
    if not normalized_code:
        return None
    if normalized_code == "NPS24432" or normalized_code in DISCONTINUED_SKUS:
        return None
    stock_source = stock_by_sku.get(" ".join(normalized_code.split()))
    own_quantity = own_stock.get(normalized_code, own_stock.get(" ".join(normalized_code.split()), 0))

    # Mono groups shipments by supplier location. Keep mapped products at
    # that location even when a few units also exist in our own warehouse.
    # Supplier stock and dispatch schedule remain authoritative.
    if stock_source:
        # Для підключених складів джерелом наявності є складський стан,
        # а не ознака available із сайту, яка може оновитися пізніше.
        stock = stock_source["stock"]
        warehouse_id = stock_source["warehouse_id"]
        days_to_dispatch = get_days_to_dispatch(
            stock_source["dispatch_days"],
            stock_source["cutoff_hour"],
            stock_source["cutoff_minute"],
            stock_source.get("allow_same_day", False),
            warehouse_id=warehouse_id,
        )
    elif own_quantity > 0:
        # Products without a supplier mapping can only use exact own stock.
        stock = own_quantity
        warehouse_id = DEFAULT_WAREHOUSE_ID
        days_to_dispatch = get_days_to_dispatch()
    else:
        # Ознака available на сайті не містить точну кількість і може
        # агрегувати кілька складів. Не підміняємо її умовними 999.
        stock = 0
        warehouse_id = DEFAULT_WAREHOUSE_ID
        days_to_dispatch = get_days_to_dispatch()

    if normalized_code in FORCE_ZERO_SKUS:
        stock = 0

    available = stock > 0

    old_price_text = offer.findtext("oldprice")

    old_price = (
        to_int(old_price_text, None)
        if old_price_text
        else None
    )
    return {
        "code": normalized_code,
        "price": price,
        "old_price": old_price,
        "availability": available,
        "stock": stock,
        "warehouses": [
            {
                "id": warehouse_id,
                "stock": stock
            }
        ],
        "warranty_type": "no",
        "warranty_period": 0,
        "max_pay_in_parts": 6,
        "days_to_dispatch": days_to_dispatch,
        "delivery_methods": [
            {
                "method": "nova-post:branch",
                "price": 0
            },
            {
                "method": "courier:nova-post",
                "price": 0
            }
        ],
        "manufacture": None
    }


def keep_paused_bundle_offers(offers, previous_feed):
    """Send explicit zero stock for paused sets missing from the hidden site catalog."""
    present = {item.get("code") for item in offers}
    for previous in (previous_feed or {}).get("data", []):
        code = previous.get("code")
        if code not in PAUSED_TREAT_BUNDLE_SKUS or code in present:
            continue
        item = dict(previous)
        item["availability"] = False
        item["stock"] = 0
        item["warehouses"] = [
            {**warehouse, "stock": 0}
            for warehouse in previous.get("warehouses") or []
        ]
        # Paused bundles also need the current dispatch calendar so they
        # cannot retain an obsolete lead time across dated holiday rules.
        warehouse_id = next(
            (warehouse.get("id") for warehouse in item["warehouses"]),
            DEFAULT_WAREHOUSE_ID,
        )
        source = next(
            (source for source in STOCK_SOURCES
             if source["warehouse_id"] == warehouse_id),
            {},
        )
        item["days_to_dispatch"] = get_days_to_dispatch(
            source.get("dispatch_days"),
            source.get("cutoff_hour", 12),
            source.get("cutoff_minute", 0),
            source.get("allow_same_day", False),
            warehouse_id=warehouse_id,
        )
        offers.append(item)
        present.add(code)
    return offers


def stock_snapshot(offers):
    """
    Формуємо знімок даних, зміна яких повинна змусити
    Mono Market повторно прочитати офери.

    Разом із залишками враховуємо актуальну та стару ціну,
    щоб зміна цін оновлювала updatedAt.
    """

    snapshot = {}

    for item in offers:
        code = item.get("code")

        if not code:
            continue

        warehouses = item.get("warehouses") or []

        warehouse_stock = {}

        for warehouse in warehouses:
            warehouse_id = str(
                warehouse.get("id", "")
            )

            warehouse_stock[warehouse_id] = (
                warehouse.get("stock", 0)
            )

        snapshot[code] = {
            "price": item.get("price"),
            "old_price": item.get("old_price"),
            "availability": item.get(
                "availability",
                False
            ),
            "stock": item.get("stock", 0),
            "warehouses": warehouse_stock,
"days_to_dispatch": item.get(
    "days_to_dispatch",
    0
)
        }

    return snapshot


def load_previous_feed():
    if not os.path.exists(PREVIOUS_FEED_FILE):
        print(
            "Previous feed not found. "
            "updatedAt will be set to current time."
        )
        return None

    try:
        with open(
            PREVIOUS_FEED_FILE,
            "r",
            encoding="utf-8"
        ) as file:
            return json.load(file)

    except Exception as error:
        print(
            "Could not read previous feed:",
            error
        )
        return None


def get_updated_at(new_offers, previous_feed):
    now = (
        datetime.now(timezone.utc)
        .replace(microsecond=0)
        .isoformat()
        .replace("+00:00", "Z")
    )

    if not previous_feed:
        print(
            "No previous feed. "
            "Using new updatedAt:",
            now
        )
        return now

    previous_updated_at = previous_feed.get(
        "updatedAt"
    )

    previous_offers = previous_feed.get(
        "data",
        []
    )

    old_stock = stock_snapshot(
        previous_offers
    )

    new_stock = stock_snapshot(
        new_offers
    )

    if old_stock == new_stock:
        if previous_updated_at:
            print(
                "Stock unchanged. "
                "Keeping updatedAt:",
                previous_updated_at
            )

            return previous_updated_at

    print(
        "Stock changed. "
        "New updatedAt:",
        now
    )

    return now


def main():
    print("Downloading XML...")

    response = requests.get(
        XML_URL,
        timeout=120
    )

    response.raise_for_status()

    root = etree.fromstring(
        response.content
    )
    restore_confirmed_treats(root)
    apply_confirmed_catalog_prices(root)

    previous_feed = load_previous_feed()
    stock_by_sku = load_stock_sources(previous_feed)
    own_stock = load_own_stock()

    offers = []

    for offer in root.xpath(".//offer"):
        item = build_offer(
            offer,
            stock_by_sku,
            own_stock,
        )

        if item is not None:
            offers.append(item)

    offers = keep_paused_bundle_offers(offers, previous_feed)

    updated_at = get_updated_at(
        offers,
        previous_feed
    )

    result = {
        "updatedAt": updated_at,
        "total": len(offers),
        "data": offers
    }

    os.makedirs(
        "public",
        exist_ok=True
    )

    with open(
        "public/offers-response.json",
        "w",
        encoding="utf-8"
    ) as file:

        json.dump(
            result,
            file,
            ensure_ascii=False,
            indent=2
        )

    print(
        f"Done: {len(offers)} offers"
    )

    print(
        f"updatedAt: {updated_at}"
    )


if __name__ == "__main__":
    main()
