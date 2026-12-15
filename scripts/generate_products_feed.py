from home_food_treats import restore_confirmed_treats
import os
import requests
from lxml import etree
from generate_feed import DISCONTINUED_SKUS, FORCE_ZERO_SKUS, is_mono_excluded, apply_confirmed_catalog_prices
from normalize_feed_prices import normalize_feed_prices
from discontinued_products import is_discontinued_offer
from manual_availability import MANUAL_AVAILABLE_SKUS


XML_URL = "https://catpaws.com.ua/content/export/5d007701b07c6dab399214f2c0d6743c.xml"


def main():
    print("Downloading product XML...")

    response = requests.get(XML_URL, timeout=120)
    response.raise_for_status()

    root = etree.fromstring(response.content)
    restore_confirmed_treats(root)
    apply_confirmed_catalog_prices(root)
    normalize_feed_prices(root)

    updated = 0

    for offer in root.xpath(".//offer"):
        if is_mono_excluded(offer):
            offer.getparent().remove(offer)
            continue

        price_text = offer.findtext("price")

        try:
            price = float("".join(str(price_text).split()).replace(",", "."))
        except (TypeError, ValueError):
            price = 0

        # Prices and campaign text must match the site without marketplace overrides.
        # No commercial minimum price; invalid/non-positive prices stay out.
        if price <= 0:
            offer.getparent().remove(offer)
            continue    
        offer.find("price").text = format(price, ".2f")
        vendor_code = offer.findtext("vendorCode")

        if not vendor_code or not vendor_code.strip():
            offer.getparent().remove(offer)
            continue
        if vendor_code.strip() == "NPS24432" or is_discontinued_offer(offer):
            offer.getparent().remove(offer)
            continue

        if vendor_code.strip() in FORCE_ZERO_SKUS:
            offer.set("available", "false")
        elif vendor_code.strip() in MANUAL_AVAILABLE_SKUS:
            offer.set("available", "true")

        old_code = offer.find("code")

        if old_code is not None:
            offer.remove(old_code)

        code = etree.Element("code")
        code.text = vendor_code.strip()

        offer.insert(0, code)

        updated += 1

    os.makedirs("public", exist_ok=True)

    tree = etree.ElementTree(root)

    tree.write(
        "public/products-feed.xml",
        encoding="UTF-8",
        xml_declaration=True,
        pretty_print=True
    )

    print(f"Done: added code to {updated} products")


if __name__ == "__main__":
    main()
