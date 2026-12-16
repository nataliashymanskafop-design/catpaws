import unittest

from lxml import etree

from generate_petimpex_catalog import clean_catalog
from generate_site_stock_feed import load_petimpex_prices
from petimpex_retail_units import retail_pack_price


class PetimpexRetailPackTests(unittest.TestCase):
    def payload(self, unit_price="270.84"):
        root = etree.Element("yml_catalog")
        offers = etree.SubElement(root, "offers")
        for i in range(1001):
            sku = "720474 - 142" if i == 0 else f"single-{i}"
            offer = etree.SubElement(offers, "offer", id=sku, available="true")
            etree.SubElement(offer, "name").text = "Консерва 400 г (6 шт/уп)"
            etree.SubElement(offer, "name_ua").text = "Консерва 400 г (6 шт/уп)"
            etree.SubElement(offer, "price").text = unit_price
            etree.SubElement(offer, "purchaseprice").text = "125.76"
            etree.SubElement(offer, "vendorCode").text = f"ean-{i}"
            etree.SubElement(offer, "quantity_in_stock").text = "2"
        return etree.tostring(root)

    def test_site_and_clean_import_use_the_same_six_can_base_price(self):
        payload = self.payload()
        tracked = {"720474 - 142"} | {f"single-{i}" for i in range(1, 1001)}
        prices = load_petimpex_prices(payload, tracked)
        root, _, _, _ = clean_catalog(payload)
        rows = {o.findtext("vendorCode"): o for o in root.xpath(".//offer")}
        self.assertEqual(prices["720474 - 142"], "1625.04")
        self.assertEqual(rows["720474 - 142"].findtext("price"), "1625.04")
        self.assertIn("6 × 400 г", rows["720474 - 142"].findtext("name"))
        self.assertIsNone(rows["720474 - 142"].find("purchaseprice"))
        # Transport-carton text alone must not turn other singles into packs.
        self.assertEqual(prices["single-1"], "270.84")
        self.assertEqual(rows["single-1"].findtext("price"), "270.84")

    def test_future_supplier_price_changes_keep_the_pack_multiplier(self):
        self.assertEqual(retail_pack_price("720474 - 142", "300,50"), "1803.00")


if __name__ == "__main__":
    unittest.main()
