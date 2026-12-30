import unittest
from lxml import etree
from generate_josera_crm_stock import build_feed


class JoseraCrmBundleTests(unittest.TestCase):
    def build(self, weight, name):
        products = {str(50000000 + i): {"unit_cost": "56", "unit_grams": "70"}
                    for i in range(100)}
        stock = {sku + "_box": 2 for sku in products}
        state = {"josera": {"base_stock": dict.fromkeys(products, 32)},
                 "published_stock": stock, "retail_prices": dict.fromkeys(stock, "1168"),
                 "sale_prices": {}}
        catalog = etree.Element("offers")
        for sku in stock:
            offer = etree.SubElement(catalog, "offer")
            etree.SubElement(offer, "vendorCode").text = sku
            etree.SubElement(offer, "name_ua").text = name
            etree.SubElement(offer, "param", name="Вага").text = weight
        return build_feed(state, catalog, products)

    def test_total_weight_and_named_count(self):
        root = self.build("1,12 кг", "Josera Filet 70 г * 16 шт")
        self.assertEqual(len(root.findall(".//offer")), 100)
        for offer in root.findall(".//offer"):
            self.assertEqual(offer.findtext("vendorprice"), "896.00")
            self.assertEqual(offer.findtext("quantity_in_stock"), "2")
            self.assertEqual(offer.findtext("price"), "1168.00")

    def test_explicit_unit_and_count_still_work(self):
        root = self.build("70 г *16", "Josera Filet")
        self.assertEqual(root.findtext(".//vendorprice"), "896.00")

    def test_single_pack_stays_single(self):
        root = self.build("70 г", "Josera Filet 70 г")
        self.assertEqual(root.findtext(".//vendorprice"), "56.00")

    def test_conflicting_total_weight_is_rejected(self):
        with self.assertRaisesRegex(RuntimeError, "unit size"):
            self.build("1,36 кг", "Josera Filet 70 г *16 шт")

    def test_total_weight_without_count_is_rejected(self):
        with self.assertRaisesRegex(RuntimeError, "unit size"):
            self.build("1,12 кг", "Josera Filet")


if __name__ == "__main__":
    unittest.main()
