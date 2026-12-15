import contextlib
import io
import unittest

from lxml import etree
import generate_site_stock_feed as site


class PetimpexSiteAvailabilityTests(unittest.TestCase):
    def setUp(self):
        self.catalog = etree.Element("yml_catalog")
        self.offers = etree.SubElement(self.catalog, "offers")
        for i in range(2000):
            self.add_offer(f"untracked-{i}", vendor="Unknown vendor")

    def add_offer(self, sku, vendor="MERA", available="false"):
        offer = etree.SubElement(self.offers, "offer", id=sku, available=available)
        etree.SubElement(offer, "vendorCode").text = sku
        etree.SubElement(offer, "vendor").text = vendor
        return offer

    def build(self, own=None, supplier=None, prices=None, public_catalog=None):
        with contextlib.redirect_stdout(io.StringIO()):
            root, _ = site.build_feed(self.catalog, own or {}, supplier or {},
                                      prices or {}, public_catalog)
        return {o.get("id"): o for o in root.findall(".//offer")}

    def test_confirmed_intestinal_absence_overrides_stale_site_own_and_supplier_stock(self):
        from manual_availability import MANUAL_UNAVAILABLE_SKUS
        from generate_petimpex_catalog import clean_catalog
        from generate_petimpex_stock import select_products
        for sku in MANUAL_UNAVAILABLE_SKUS:
            self.add_offer(sku, "Dolina Noteci", available="true")
        rows = self.build(own={sku: 8 for sku in MANUAL_UNAVAILABLE_SKUS},
                          supplier={sku: 25 for sku in MANUAL_UNAVAILABLE_SKUS})
        for sku in MANUAL_UNAVAILABLE_SKUS:
            self.assertEqual(rows[sku].get("available"), "false")
            self.assertEqual(rows[sku].findtext("quantity_in_stock"), "0")
        supplier = {sku: {"stock": 25, "name": sku} for sku in MANUAL_UNAVAILABLE_SKUS}
        supplier["unrelated"] = {"stock": 7, "name": "Other product"}
        selected = select_products(supplier, set(supplier), {})
        self.assertTrue(all(selected[sku]["stock"] == 0 for sku in MANUAL_UNAVAILABLE_SKUS))
        self.assertEqual(selected["unrelated"]["stock"], 7)
        raw = etree.Element("yml_catalog"); offers = etree.SubElement(raw, "offers")
        for sku in list(MANUAL_UNAVAILABLE_SKUS) + [f"unrelated-{i}" for i in range(1000)]:
            o = etree.SubElement(offers, "offer", id=sku, available="true")
            etree.SubElement(o, "price").text = "100"
            etree.SubElement(o, "quantity_in_stock").text = "25"
        clean, *_ = clean_catalog(etree.tostring(raw))
        for o in clean.findall(".//offer"):
            blocked = o.get("id") in MANUAL_UNAVAILABLE_SKUS
            self.assertEqual(o.get("available"), "false" if blocked else "true")
            self.assertEqual(o.findtext("quantity_in_stock"), "0" if blocked else "25")

    def test_fresh_supplier_availability_replaces_stale_site_without_exact_counts(self):
        self.add_offer("fresh-in", available="false")
        self.add_offer("fresh-out", available="true")
        self.add_offer("own", available="false")
        root, _ = site.build_feed(self.catalog, {"own": 3}, {},
            petimpex_availability={"fresh-in": True, "fresh-out": False, "own": False})
        rows = {o.get("id"): o for o in root.findall(".//offer")}
        self.assertEqual(rows["fresh-in"].get("available"), "true")
        self.assertEqual(rows["fresh-out"].get("available"), "false")
        self.assertIsNone(rows["fresh-in"].find("quantity_in_stock"))
        self.assertEqual(rows["own"].findtext("quantity_in_stock"), "3")

    def test_only_recent_complete_supplier_feed_can_replace_manual_site_snapshot(self):
        from datetime import datetime
        from zoneinfo import ZoneInfo
        root = etree.Element("yml_catalog", date="07.12.2026 7:40:34")
        offers = etree.SubElement(root, "offers")
        for i in range(1000):
            o = etree.SubElement(offers, "offer", id=str(i), available="true")
            etree.SubElement(o, "quantity_in_stock").text = "2"
        now = datetime(2026,12,7,14,0,tzinfo=ZoneInfo("Europe/Kyiv"))
        result = site.fresh_petimpex_availability(etree.tostring(root), {"1", "absent"}, now)
        self.assertEqual(result, {"1": True, "absent": False})
        root.set("date", "19.11.2026 7:40:34")
        self.assertIsNone(site.fresh_petimpex_availability(etree.tostring(root), {"1"}, now))
        with self.assertRaises(RuntimeError):
            site.fresh_petimpex_availability(b"<yml_catalog/>", {"1"}, now)

    def test_public_site_status_overrides_both_stale_xml_directions(self):
        self.add_offer("absent", available="false"); self.add_offer("present", available="true")
        rows = self.build(supplier={"absent": 25, "present": 0})
        self.assertEqual(rows["absent"].get("available"), "false")
        self.assertEqual(rows["present"].get("available"), "true")
        self.assertTrue(all(o.find("quantity_in_stock") is None for o in rows.values()))

    def test_positive_own_stock_has_priority_and_keeps_exact_quantity(self):
        self.add_offer("owned")
        row = self.build(own={"owned": 3})["owned"]
        self.assertEqual(row.get("available"), "true")
        self.assertEqual(row.findtext("quantity_in_stock"), "3")

    def test_zero_own_stock_does_not_hide_confirmed_site_availability(self):
        self.add_offer("present", available="true")
        row = self.build(own={"present": 0})["present"]
        self.assertEqual(row.get("available"), "true")

    def test_literal_articles_and_prices_are_preserved_without_promo_fields(self):
        self.add_offer("PUBLIC / SKU", available="true")
        row = self.build(prices={"PUBLIC / SKU": "1 203.72"})["PUBLIC / SKU"]
        self.assertEqual(row.findtext("vendorCode"), "PUBLIC / SKU")
        self.assertEqual(row.findtext("price"), "1203.72")
        self.assertEqual({x.tag for x in row}, {"vendorCode", "price", "currencyId"})

    def test_other_supplier_and_untracked_manual_status_are_unchanged(self):
        self.add_offer("homefood", "HOME FOOD"); self.add_offer("manual", "Unknown vendor")
        rows = self.build(supplier={"homefood": 8})
        self.assertEqual(rows["homefood"].findtext("quantity_in_stock"), "8")
        self.assertNotIn("manual", rows)

    def test_duplicate_articles_are_omitted(self):
        self.add_offer("duplicate"); self.add_offer("duplicate")
        self.assertNotIn("duplicate", self.build())

    def test_blocked_brand_and_inquiry_exceptions_are_preserved(self):
        self.add_offer("rafi", "RAFI"); self.add_offer("ЗС000375", "MODES")
        rows = self.build(own={"rafi": 4})
        self.assertEqual(rows["rafi"].get("available"), "false")
        self.assertNotIn("ЗС000375", rows)

    def test_unknown_public_status_is_omitted(self):
        self.add_offer("unknown", available="inquiry")
        self.assertNotIn("unknown", self.build(supplier={"unknown": 9}))

    def test_empty_horoshop_flag_is_explicitly_out_of_stock_but_missing_is_omitted(self):
        self.add_offer("empty", available="")
        missing = self.add_offer("missing")
        del missing.attrib["available"]
        rows = self.build(supplier={"empty": 20, "missing": 20})
        self.assertEqual(rows["empty"].get("available"), "false")
        self.assertIsNone(rows["empty"].find("quantity_in_stock"))
        self.assertNotIn("missing", rows)

    def test_every_petimpex_public_brand_keeps_its_status(self):
        for brand in site.PETIMPEX_SITE_VENDORS:
            self.add_offer(brand, brand.upper(), available="true")
        rows = self.build(supplier={brand: 0 for brand in site.PETIMPEX_SITE_VENDORS})
        self.assertTrue(all(rows[brand].get("available") == "true"
                            for brand in site.PETIMPEX_SITE_VENDORS))

    def public_petimpex_catalog(self):
        root = etree.Element("offers")
        for i in range(500):
            offer = etree.SubElement(root, "offer", id=f"new-pet-{i}", available="true")
            etree.SubElement(offer, "vendorCode").text = f"new-pet-{i}"
            etree.SubElement(offer, "vendor").text = "MERA"
        return root

    def test_fresh_catalog_adds_petimpex_cards_and_preserves_other_suppliers(self):
        self.add_offer("homefood", "HOME FOOD", available="false")
        self.add_offer("old-pet", available="true")
        public = self.public_petimpex_catalog()
        other = etree.SubElement(public, "offer", id="other", available="true")
        etree.SubElement(other, "vendorCode").text = "homefood"
        etree.SubElement(other, "vendor").text = "HOME FOOD"
        rows = self.build(supplier={"homefood": 8}, public_catalog=public)
        self.assertEqual(rows["homefood"].findtext("quantity_in_stock"), "8")
        self.assertEqual(rows["new-pet-0"].get("available"), "true")
        self.assertEqual(len(rows), 501)
        self.assertNotIn("old-pet", rows)

    def test_new_inaba_and_mps_cards_receive_fresh_supplier_status(self):
        public = self.public_petimpex_catalog()
        for sku, vendor in (("EUD723-1", "INABA"), ("MPS-new", "MPS")):
            offer = etree.SubElement(public, "offer", id=sku, available="true")
            etree.SubElement(offer, "vendorCode").text = sku
            etree.SubElement(offer, "vendor").text = vendor
        root, _ = site.build_feed(
            self.catalog, {}, {}, {}, public,
            petimpex_availability={"EUD723-1": False, "MPS-new": True},
        )
        rows = {o.get("id"): o for o in root.findall(".//offer")}
        self.assertEqual(rows["EUD723-1"].get("available"), "false")
        self.assertEqual(rows["MPS-new"].get("available"), "true")
        self.assertIsNone(rows["MPS-new"].find("quantity_in_stock"))

    def test_stock_generators_read_unfiltered_catalog_for_new_brands(self):
        import generate_home_food_stock as home
        import generate_petimpex_stock as pet
        import generate_kormax_stock as kormax
        expected = site.PETIMPEX_SITE_CATALOG_XML_URL
        for actual in (site.CATALOG_XML_URL, home.CATALOG_XML_URL,
                       pet.CATALOG_XML_URL, kormax.CATALOG_XML_URL):
            self.assertEqual(actual, expected)

    def test_incomplete_current_catalog_cannot_erase_previous_petimpex_cards(self):
        with self.assertRaises(RuntimeError):
            self.build(public_catalog=etree.Element("offers"))

    def test_confirmed_barpi_availability_does_not_invent_stock_or_prices(self):
        self.add_offer("A-00003", "Barpi", available="false")
        self.add_offer("A-00004", "Barpi", available="false")
        rows = self.build(supplier={"A-00003": 0, "A-00004": 0})
        self.assertEqual(rows["A-00003"].get("available"), "true")
        self.assertEqual({node.tag for node in rows["A-00003"]}, {"vendorCode"})
        self.assertEqual(rows["A-00004"].get("available"), "false")

    def test_confirmed_barpi_is_read_from_general_catalog_when_absent_from_mono(self):
        public = self.public_petimpex_catalog()
        for sku in ("A-00003", "A-00004"):
            offer = etree.SubElement(public, "offer", id=sku, available="")
            etree.SubElement(offer, "vendorCode").text = sku
            etree.SubElement(offer, "vendor").text = "Barpi"
        rows = self.build(public_catalog=public)
        self.assertEqual(rows["A-00003"].get("available"), "true")
        self.assertNotIn("A-00004", rows)
        self.assertEqual(len(rows), 501)

    def test_confirmed_available_product_is_not_created_without_a_site_card(self):
        self.assertNotIn("A-00003", self.build(public_catalog=self.public_petimpex_catalog()))


if __name__ == "__main__":
    unittest.main()
