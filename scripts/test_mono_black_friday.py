import contextlib
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from lxml import etree

import generate_feed as mono
import generate_products_feed as products
from mono_black_friday import mono_black_friday_prices, update_black_friday_description


def offer(sku, price, regular=None, vendor="JOSERA", description=None):
    result = etree.Element("offer", id=sku, available="true")
    fields = {"vendorCode": sku, "vendor": vendor, "name": sku, "price": str(price)}
    if regular is not None:
        fields["oldprice"] = str(regular)
    if description is not None:
        fields["description"] = description
    for key, value in fields.items():
        etree.SubElement(result, key).text = value
    return result


class MonoBlackFridayTests(unittest.TestCase):
    def test_confirmed_exclusion_price_only_corrects_the_stale_snapshot(self):
        for date, price, expected in [
            ("2026-12-15 03:37", 664, 2549),
            ("2026-12-15 03:37", 2549, 2549),
            ("2026-12-15 03:37", 2400, 2400),
            ("2026-12-15 14:01", 664, 664),
            ("2026-12-16 03:00", 2000, 2000),
        ]:
            with self.subTest(date=date, price=price):
                root = etree.Element("yml_catalog", date=date)
                root.append(offer("5159", price, vendor="Exclusion"))
                root.append(offer("5158", 664, vendor="Exclusion"))
                mono.apply_confirmed_catalog_prices(root)
                self.assertEqual(int(root[0].findtext("price")), expected)
                self.assertEqual(int(root[1].findtext("price")), 664)

    def test_stale_mera_kit_on_single_snapshot_is_corrected_only_until_refresh(self):
        for date, expected in [("2026-12-16 09:51", "176"), ("2026-12-16 10:20", "1056")]:
            root = etree.Element("yml_catalog", date=date)
            row = offer("720474 - 142", 1056, regular=1625, vendor="MERA")
            row.find("name").text = "Набір MERA Skin Control, 6 × 400 г"
            root.append(row)
            other = offer("720474 - 142 - 6", 1056, regular=1625, vendor="MERA")
            root.append(other)
            mono.apply_confirmed_catalog_prices(root)
            self.assertEqual(row.findtext("price"), expected)
            self.assertEqual(other.findtext("price"), "1056")

    def test_new_contract_assortment_is_identical_in_both_mono_formats(self):
        source = etree.Element("yml_catalog")
        offers = etree.SubElement(etree.SubElement(source, "shop"), "offers")
        cases = [
            ("cheap-food", 5, "HOME FOOD", "Корм для котів", "", True),
            ("former-boundary", 1000, "JOSERA", "Корм для собак", "", True),
            ("catroyal-litter", 297, "CATROYALE", "Наповнювач CAT ROYAL", "1118", True),
            ("clearcat-litter", 300, "CLEARCAT", "Наповнювач CLEARCAT", "1118", True),
            ("modes-litter", 299, "ModeS", "Наповнювач MODES", "1118", False),
            ("happyone-litter", 273, "happyOne", "Силікагелевий наповнювач happyOne", "1118", False),
            ("english-litter", 100, "MODES", "Cat litter", "", False),
            ("happyone-food", 100, "happyOne", "Корм happyOne", "", True),
            ("modes-waste-bags", 44, "MODES", "Біопакети для прибирання", "1118", True),
            ("modes-pads", 412, "ModeS", "Пелюшки PetSanit", "1094", True),
            ("english-pads", 50, "MODES", "Puppy training pads", "", True),
            ("toy-breed-food", 100, "OTHER", "Корм для собак toy breed", "", True),
            ("other-bowl", 1250, "OTHER", "Миска для кота", "", False),
            ("bowl-category", 1500, "OTHER", "Stainless steel 2 litres", "1112", False),
            ("other-toy", 1200, "OTHER", "Іграшка для собак", "", False),
            ("toy-category", 1200, "OTHER", "М'яч LED", "1113", False),
            ("english-toy", 99, "OTHER", "Dog toy ball", "", False),
            ("toilet", 1500, "CATROYALE", "Туалет для кота", "1119", False),
            ("rafi", 10, "RAFI", "Корм RAFI", "", False),
            ("3158100", 3500, "HOME FOOD", "Приватний товар", "", False),
            ("ЗС000378", 31, "MODES", "Шампунь 15 мл", "", False),
            ("ЗС000378", 670, "MODES", "Шампунь 20 x 15 мл", "", False),
            ("ЗС000379", 42, "MODES", "Шампунь 15 мл", "", False),
            ("ЗС000441", 113, "MODES", "Унофен 10 мл", "", False),
            ("zero-price", 0, "OTHER", "Корм", "", False),
            ("  ", 10, "OTHER", "Корм", "", False),
        ]
        for sku, price, vendor, name, category, allowed in cases:
            row = offer(sku, price, vendor=vendor)
            row.find("name").text = name
            if category:
                etree.SubElement(row, "categoryId").text = category
            offers.append(row)
        expected = {sku for sku, _, _, _, _, allowed in cases if allowed}
        response = Mock(content=etree.tostring(source))
        response.raise_for_status.return_value = None
        cwd = os.getcwd()
        try:
            with tempfile.TemporaryDirectory() as temp, patch.object(mono.requests, "get", return_value=response), \
                 patch.object(mono, "load_stock_sources", return_value={}), \
                 patch.object(mono, "load_own_stock", return_value={sku: 2 for sku in expected}), \
                 patch.object(mono, "restore_confirmed_treats", side_effect=lambda root: root), \
                 patch.object(products, "restore_confirmed_treats", side_effect=lambda root: root), \
                 contextlib.redirect_stdout(io.StringIO()):
                os.chdir(temp)
                mono.main()
                products.main()
                data = json.loads(Path("public/offers-response.json").read_text())["data"]
                catalog = etree.parse("public/products-feed.xml")
                self.assertEqual({item["code"] for item in data}, expected)
                self.assertEqual({row.findtext("code") for row in catalog.findall(".//offer")}, expected)
                self.assertTrue(all(item["stock"] == 2 for item in data))
        finally:
            os.chdir(cwd)

    def test_josera_uses_the_exact_site_price_for_both_discount_levels(self):
        for sku, price, regular in [
            ("50003279", 2888, 3610),
            ("50014801", 2610, 3263),
            ("50005511", 3293, 4390),
            ("50014789", 4519, 6025),
        ]:
            source = offer(sku, price, regular)
            self.assertIsNone(mono_black_friday_prices(source))
            result = mono.build_offer(source, {}, {sku: 2})
            self.assertEqual((result["price"], result["old_price"]), (price, regular))

    def test_prom_helper_still_uses_supplier_discount_and_preserves_the_regular_price(self):
        self.assertEqual(mono_black_friday_prices(offer("3199100", 3101, 4134, "HOME FOOD")), (3308, 4134, 20))
        self.assertEqual(mono_black_friday_prices(offer("3058004", 152, 217, "HOME FOOD")), (163, 217, 25))

    def test_ended_home_food_promotions_do_not_return(self):
        for sku, regular in [("1028100", 3091), ("3058110", 3940)]:
            with self.subTest(sku=sku):
                source = offer(sku, regular, vendor="HOME FOOD")
                self.assertIsNone(mono_black_friday_prices(source))
                result = mono.build_offer(source, {}, {sku: 2})
                self.assertEqual(result["price"], regular)
                self.assertIsNone(result["old_price"])
                # An old campaign snapshot must not activate the removed rule.
                self.assertIsNone(mono_black_friday_prices(
                    offer(sku, round(regular * 0.75), regular, "HOME FOOD")))

    def test_mono_home_food_matches_the_site_without_changing_prom_rules(self):
        for sku, price, regular in [
            ("1018100", 2171, 2894),
            ("1028100", 2318, 3091),
            ("3199100", 3101, 4134),
            ("3058110", 2955, 3940),
        ]:
            with self.subTest(sku=sku):
                source = offer(sku, price, regular, "HOME FOOD")
                result = mono.build_offer(source, {}, {sku: 2})
                self.assertEqual((result["price"], result["old_price"]), (price, regular))
                self.assertEqual(result["stock"], 2)

    def test_josicat_and_josidog_supplier_fifteen_percent_is_unchanged(self):
        for sku, price, regular, vendor in [
            ("50006774", 1415, 1665, "JOSIDOG"),
            ("50012154", 2168, 2550, "JOSIDOG"),
            ("50009044", 1938, 2280, "JOSICAT"),
        ]:
            with self.subTest(sku=sku):
                source = offer(sku, price, regular, vendor)
                self.assertIsNone(mono_black_friday_prices(source))
                result = mono.build_offer(source, {}, {sku: 2})
                self.assertEqual((result["price"], result["old_price"]), (price, regular))

    def test_other_promotions_including_the_same_brands_are_unchanged(self):
        rows = [
            offer("other-josera", 1500, 2000),
            offer("50003229", 3069, 3610),
            offer("1038100", 2746, 3231, "HOME FOOD"),
            offer("3028016", 542, 677, "HOME FOOD"),
            offer("other-brand", 1500, 2000, "Nature's Protection"),
        ]
        for source in rows:
            self.assertIsNone(mono_black_friday_prices(source))

    def test_a_cleared_or_changed_campaign_is_never_recreated(self):
        for price, regular in [(3610, None), (3610, 3610), (3069, 3610), (0, 3610), (2708, "invalid")]:
            with self.subTest(price=price, regular=regular):
                self.assertIsNone(mono_black_friday_prices(offer("50003279", price, regular)))

    def test_campaign_text_is_corrected_without_changing_nutritional_percentages(self):
        source = offer("3199100", 3101, 4134, "HOME FOOD", "ЧОРНА П’ЯТНИЦЯ HOME FOOD: знижка 25%. Протеїн 25%.")
        update_black_friday_description(source, 20)
        self.assertEqual(source.findtext("description"), "ЧОРНА П’ЯТНИЦЯ HOME FOOD: знижка 20%. Протеїн 25%.")

    def test_both_mono_formats_match_the_site_without_a_minimum_price(self):
        source = etree.Element("yml_catalog")
        offers = etree.SubElement(etree.SubElement(source, "shop"), "offers")
        rows = [
            offer("50003279", 2888, 3610),
            offer("50005511", 3293, 4390),
            offer("3199100", 3101, 4134, "HOME FOOD"),
            offer("3058110", 2955, 3940, "HOME FOOD", "ЧОРНА П’ЯТНИЦЯ HOME FOOD: знижка 25%."),
            offer("50006774", 1415, 1665, "JOSIDOG"),
            offer("50009044", 1938, 2280, "JOSICAT"),
            offer("1038100", 2746, 3231, "HOME FOOD"),
            offer("1018100", 975, 1300, "HOME FOOD"),
            offer("1028100", 938, 1250, "HOME FOOD"),
            offer("3058004", 152, 217, "HOME FOOD"),
        ]
        offers.extend(rows)
        payload = etree.tostring(source)
        response = Mock(content=payload)
        response.raise_for_status.return_value = None
        stock = {r.findtext("vendorCode"): 2 for r in rows}
        cwd = os.getcwd()
        try:
            with tempfile.TemporaryDirectory() as temp, patch.object(mono.requests, "get", return_value=response), \
                 patch.object(mono, "load_stock_sources", return_value={}), \
                 patch.object(mono, "load_own_stock", return_value=stock), \
                 patch.object(mono, "restore_confirmed_treats", side_effect=lambda root: root), \
                 patch.object(products, "restore_confirmed_treats", side_effect=lambda root: root), \
                 contextlib.redirect_stdout(io.StringIO()):
                os.chdir(temp)
                mono.main()
                products.main()
                price_feed = json.loads(Path("public/offers-response.json").read_text())
                catalog = etree.parse("public/products-feed.xml")
                actual = {x["code"]: (x["price"], x["old_price"]) for x in price_feed["data"]}
                xml_actual = {o.findtext("vendorCode"): (int(float(o.findtext("price"))), int(o.findtext("oldprice"))) for o in catalog.findall(".//offer")}
                self.assertEqual(actual, xml_actual)
                self.assertEqual(actual["50003279"], (2888, 3610))
                self.assertEqual(actual["50005511"], (3293, 4390))
                self.assertEqual(actual["50006774"], (1415, 1665))
                self.assertEqual(actual["50009044"], (1938, 2280))
                self.assertEqual(actual["1038100"], (2746, 3231))
                self.assertEqual(actual["3199100"], (3101, 4134))
                self.assertEqual(actual["3058110"], (2955, 3940))
                self.assertEqual(actual["1018100"], (975, 1300))
                self.assertEqual(actual["1028100"], (938, 1250))
                self.assertEqual(actual["3058004"], (152, 217))
                hairball = next(o for o in catalog.findall(".//offer") if o.findtext("vendorCode") == "3058110")
                self.assertIn("знижка 25%", hairball.findtext("description"))
                self.assertEqual({x["code"]: x["stock"] for x in price_feed["data"]},
                                 {sku: 2 for sku in actual})
        finally:
            os.chdir(cwd)



class MonoDomsChristmasDispatchTests(unittest.TestCase):
    def test_doms_cutoff_countdown_and_automatic_expiry(self):
        from datetime import datetime
        from zoneinfo import ZoneInfo
        cases = [
            ("2026-12-23T14:59:59", 2),
            ("2026-12-23T15:00:00", 5),
            ("2026-12-24T08:00:00", 4),
            ("2026-12-24T12:01:00", 4),
            ("2026-12-25T10:00:00", 3),
            ("2026-12-26T10:00:00", 2),
            ("2026-12-27T23:59:59", 1),
            ("2026-12-28T00:00:00", 2),
        ]
        for timestamp, expected in cases:
            with self.subTest(timestamp=timestamp):
                now = datetime.fromisoformat(timestamp).replace(tzinfo=ZoneInfo("Europe/Kyiv"))
                with patch.object(mono, "datetime", wraps=datetime) as clock:
                    clock.now.return_value = now
                    self.assertEqual(mono.get_days_to_dispatch(
                        {0, 2, 4}, 15, 30, warehouse_id="DOMS"), expected)

    def test_other_warehouse_dispatch_is_unaffected(self):
        from datetime import datetime
        from zoneinfo import ZoneInfo
        for warehouse in ("HOME_FOOD", "KORMAX", "PETIMPEX", "TERRAVET", "DARWIN", "SUPPLIER"):
            for day in range(23, 29):
                with self.subTest(warehouse=warehouse, day=day):
                    now = datetime(2026, 12, day, 16, tzinfo=ZoneInfo("Europe/Kyiv"))
                    with patch.object(mono, "datetime", wraps=datetime) as clock:
                        clock.now.return_value = now
                        args = ({0, 1, 2, 3, 4}, 12, 0, warehouse in {"TERRAVET", "DARWIN"})
                        self.assertEqual(mono.get_days_to_dispatch(*args),
                                         mono.get_days_to_dispatch(*args, warehouse_id=warehouse))



class MonoAllWarehousesChristmasDispatchTests(unittest.TestCase):
    def test_all_warehouses_noon_cutoff_countdown_and_expiry(self):
        from datetime import datetime
        from zoneinfo import ZoneInfo
        for warehouse in ("HOME_FOOD", "KORMAX", "PETIMPEX", "TERRAVET",
                          "DARWIN", "SUPPLIER", None):
            for same_day in (False, True):
                cases = [
                    ("2026-12-24T11:59:59", 0 if same_day else 1),
                    ("2026-12-24T12:00:00", 4),
                    ("2026-12-24T23:59:59", 4),
                    ("2026-12-25T00:00:00", 3),
                    ("2026-12-26T12:00:00", 2),
                    ("2026-12-27T23:59:59", 1),
                    ("2026-12-28T00:00:00", 0 if same_day else 1),
                ]
                for timestamp, expected in cases:
                    with self.subTest(warehouse=warehouse, same_day=same_day,
                                      timestamp=timestamp):
                        now = datetime.fromisoformat(timestamp).replace(
                            tzinfo=ZoneInfo("Europe/Kyiv"))
                        with patch.object(mono, "datetime", wraps=datetime) as clock:
                            clock.now.return_value = now
                            self.assertEqual(mono.get_days_to_dispatch(
                                cutoff_hour=15, cutoff_minute=30,
                                allow_same_day=same_day,
                                warehouse_id=warehouse), expected)

if __name__ == "__main__":
    unittest.main()
