import contextlib
import io
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from lxml import etree

from discontinued_products import is_discontinued, is_discontinued_offer
from home_food_treats import PAUSED_TREAT_BUNDLE_SKUS, TREAT_CATALOG, UNAVAILABLE_TREAT_SKUS, restore_confirmed_treats
import generate_feed as mono
import generate_products_feed as products_feed
import generate_doms_stock as doms
import generate_home_food_stock as home_food
import generate_site_stock_feed as site


RETIRED = [
    ("011117", "Килимок двошаровий для котячого лотка 60х80 - синій", "CAT MAT"),
    ("020695", "Chicopee HNL Cat Kitten 1.5 кг", "CHICOPEE"),
    ("old-sterilized", "Chicopee HNL Cat Sterilized Adult 1,5 кг", "CHICOPEE"),
    ("015370", "Chicopee CNL Dog Maxi Adult Poultry & Millet 15 кг", "CHICOPEE"),
    ("015417", "Chicopee CNL Dog Adult Light Lamb & Rice 15 кг", "CHICOPEE"),
    ("old-junior", "Chicopee CNL Cat JUNIOR New Life 15 кг", "CHICOPEE"),
    ("old-castrate", "Chicopee CNL Cat Adult Castrate 15 кг", "CHICOPEE"),
    ("017954", "Chicopee CNL Cat Adult Beauty Salmon 15 кг", "CHICOPEE"),
    ("old-senior", "Chicopee CNL Dog Senior Soft Chicken & Rice 2 кг", "CHICOPEE"),
    ("old-ostrich", "Chicopee HNL Dog Soft Adult Ostrich & Potato 2 кг", "CHICOPEE"),
    ("1016008", "Ласощі для собак HOME FOOD Легені яловичі, 80 г", "HOME FOOD"),
    ("3016004_", "Ласощі для котів HOME FOOD Легені яловичі, 40 г", "HOME FOOD"),
]
ACTIVE = [
    ("011115", "Килимок двошаровий для котячого лотка 60х80 - сірий", "CAT MAT"),
    ("020718", "Chicopee HNL Cat Kitten 8 кг", "CHICOPEE"),
    ("018166", "Chicopee HNL Cat Sterilized Adult 8 кг", "CHICOPEE"),
    ("026536", "Chicopee HNL Cat Sterilized Adult 400 г", "CHICOPEE"),
    ("015172", "Chicopee CNL Dog Maxi Puppy Poultry & Millet 15 кг", "CHICOPEE"),
    ("015394", "Chicopee CNL Dog Adult Light Lamb & Rice 2 кг", "CHICOPEE"),
    ("017916", "Chicopee CNL Cat JUNIOR New Life 1,5 кг", "CHICOPEE"),
    ("020640", "Chicopee CNL Cat Adult Castrate 1,5 кг", "CHICOPEE"),
    ("017947", "Chicopee CNL Cat Adult Beauty Salmon 1,5 кг", "CHICOPEE"),
    ("015455", "Chicopee CNL Dog Senior Soft Chicken & Rice 15 кг", "CHICOPEE"),
    ("015653", "Chicopee HNL Dog Soft Adult Ostrich & Potato 12 кг", "CHICOPEE"),
    ("70100_box6", "Набір HOME FOOD Довгожуйка", "HOME FOOD"),
    ("other-brand", "Легені яловичі, 80 г", "Another brand"),
    ("different-maxi", "Chicopee CNL Dog Maxi Adult Salmon & Rice 15 кг", "CHICOPEE"),
    ("1016060", "Ласощі HOME FOOD Легені яловичі, 60 г", "HOME FOOD"),
    ("1090018", "Ласощі HOME FOOD Легені кролика, 80 г", "HOME FOOD"),
    ("70100_box7", "Набір HOME FOOD Яловичий мікс", "HOME FOOD"),
    ("70100_box9", "Набір HOME FOOD Преміальний мікс", "HOME FOOD"),
    ("1148016", "Сухий корм HOME FOOD Ягнятина з рисом, 1,6 кг", "HOME FOOD"),
]


def offer(row, price="2000"):
    sku, name, vendor = row
    result = etree.Element("offer", id=sku, available="true")
    for tag, value in [("vendorCode", sku), ("name", name), ("vendor", vendor), ("price", price)]:
        etree.SubElement(result, tag).text = value
    return result


class DiscontinuedProductsTests(unittest.TestCase):
    def test_confirmed_regular_price_removes_only_the_selected_promotion(self):
        root = etree.Element("yml_catalog", date="2026-12-22 12:00")
        offers = etree.SubElement(root, "offers")
        current = offer(("144117", "CAT ROYAL lavender", "CATROYALE"), price="527")
        etree.SubElement(current, "oldprice").text = "585"
        offers.append(current)
        other = offer(("OTHER", "Other", "Other"), price="100")
        etree.SubElement(other, "oldprice").text = "120"
        offers.append(other)
        mono.apply_confirmed_catalog_prices(root)
        self.assertEqual(current.findtext("price"), "585")
        self.assertIsNone(current.find("oldprice"))
        self.assertEqual(other.findtext("price"), "100")
        self.assertEqual(other.findtext("oldprice"), "120")
        current.find("price").text = "600"
        mono.apply_confirmed_catalog_prices(root)
        self.assertEqual(current.findtext("price"), "600")
        self.assertNotIn("144117", mono.FORCE_ZERO_SKUS)
        self.assertGreater(doms.stock_policy("144117", {"name": "Lavender", "brand": "catroyale"})[0], 0)


    def test_current_pack_recipes_respect_temporary_unavailability(self):
        for sku, item in TREAT_CATALOG.items():
            with self.subTest(sku=sku):
                self.assertFalse(is_discontinued(sku, item['name'], 'HOME FOOD'))
                self.assertIn(sku, home_food.CRM_HOME_FOOD_SKUS)
                self.assertEqual(sku in home_food.FORCE_ZERO_SKUS, sku in UNAVAILABLE_TREAT_SKUS)
                self.assertEqual(sku in mono.FORCE_ZERO_SKUS, sku in UNAVAILABLE_TREAT_SKUS)
        self.assertIn('1016060', home_food.BUNDLES['70100_box7'])
        self.assertNotIn('1016008', home_food.BUNDLES['70100_box7'])
        self.assertIn('1038018', home_food.BUNDLES['70100_box9'])
        self.assertEqual(home_food.calculate_stock('70100_box7', {s:21 for s in home_food.BUNDLES['70100_box7']}),0)
        self.assertEqual(home_food.calculate_stock('70100_box9', {s:21 for s in home_food.BUNDLES['70100_box9']}),0)

    def test_new_pack_is_exported_before_the_site_import_without_writing_unknown_crm_ids(self):
        root=etree.Element('yml_catalog')
        offers=etree.SubElement(root,'offers')
        offers.append(offer(('1017008','Ласощі HOME FOOD Жила, 80 г','HOME FOOD')))
        with patch.object(home_food,'download',return_value=etree.tostring(root)), patch.object(home_food,'SOURCE_CATALOG_SKUS',None):
            products=home_food.load_home_food_catalog()
            stock=home_food.materialize_stock(products,home_food.initial_base_stock(products))
            for sku in TREAT_CATALOG:
                if sku in UNAVAILABLE_TREAT_SKUS:
                    self.assertEqual(stock[sku],0)
                else:
                    self.assertGreater(stock[sku],0)
            yml=home_food.build_yml(products,stock)
            self.assertIn('1016060',yml.xpath('.//vendorCode/text()'))
            self.assertNotIn('1016008',yml.xpath('.//vendorCode/text()'))
            with patch.object(home_food,'api_json',return_value={'success':True}) as api:
                home_food.update_salesdrive_stock('test',1,{'1017008':21,'1016060':21})
                self.assertEqual([p['id'] for p in api.call_args.kwargs['payload']['product']],['1017008'])

    def test_restoration_preserves_other_products_and_existing_unit_promotions(self):
        root=etree.Element('yml_catalog')
        offers=etree.SubElement(root,'offers')
        current=offer(('7010043','Ласощі HOME FOOD Курка, 80 г','HOME FOOD'),price='128')
        etree.SubElement(current,'oldprice').text='151'
        offers.append(current)
        other=offer(('unrelated','Other product','Other brand'),price='77')
        other.set('available','false')
        offers.append(other)
        restore_confirmed_treats(root)
        self.assertEqual(current.findtext('price'),'128')
        self.assertEqual(current.findtext('oldprice'),'151')
        self.assertEqual(other.get('available'),'false')
        restored={o.findtext('vendorCode'):o for o in root.findall('.//offer')}
        self.assertEqual(len(set(restored)&set(TREAT_CATALOG)),34)
        self.assertEqual(restored['70100_box7'].findtext('weight'),'0.38')
        self.assertEqual(restored['70100_box7'].findtext('price'),'587.02')
        self.assertNotIn('Легені яловичі, 80 г',restored['70100_box7'].findtext('description'))
        self.assertNotIn('1016008',restored)

    def test_unavailable_treats_and_dependent_sets_cannot_be_restored_by_stale_stock(self):
        self.assertEqual(UNAVAILABLE_TREAT_SKUS,{
            '1090018','1038028','7010028','7010029',
        } | {f'70100_box{i}' for i in range(1,11)})
        self.assertNotIn('1016060', UNAVAILABLE_TREAT_SKUS)
        self.assertGreater(home_food.stock_policy('1016060', TREAT_CATALOG['1016060']['name'])[0], 0)
        catalog={s:d['name'] for s,d in TREAT_CATALOG.items()}
        for bundle in ('70100_box1','70100_box2','70100_box3','70100_box4'):
            catalog[bundle]=f'Набір ласощів для котів HOME FOOD {bundle}'
            for component in home_food.BUNDLES[bundle]:
                catalog[component]=f'Ласощі для котів HOME FOOD {component}, 40 г'
        catalog.update({
            '7010029':'Ласощі для котів HOME FOOD М’ясна соломка з лосося, 40 г',
            '70100_box1':'Набір HOME FOOD М’ясний бенкет, 6 × 40 г',
            '70100_box2':'Набір HOME FOOD Індичка MIX, 5 × 40 г',
            '70100_box3':'Набір HOME FOOD Котячий гурман, 6 × 40 г',
            '70100_box4':'Набір HOME FOOD Спробуй усі смаки, 12 × 40 г',
        })
        for sku in catalog:
            self.assertIn(sku,home_food.CRM_HOME_FOOD_SKUS)
        root=etree.Element('yml_catalog')
        offers=etree.SubElement(root,'offers')
        for i in range(2000):
            offers.append(offer((f'control-{i}',f'Control {i}','Untracked')))
        for sku,name in catalog.items():
            offers.append(offer((sku,name,'HOME FOOD')))
        restore_confirmed_treats(root)
        restored={o.findtext('vendorCode'):o for o in root.findall('.//offer')}
        for sku in catalog:
            self.assertEqual(restored[sku].get('available'),'false' if sku in UNAVAILABLE_TREAT_SKUS else 'true')
        base={sku:999 for sku in home_food.base_skus(catalog)}
        home_food.replenish_low_stock(catalog,base)
        for sku in UNAVAILABLE_TREAT_SKUS:
            self.assertEqual(home_food.calculate_stock(sku,base),0)
        # Availability checks use offers above Mono's price floor.
        for sku in catalog:
            restored[sku].find('price').text='2000'
        stale={sku:999 for sku in catalog}
        with contextlib.redirect_stdout(io.StringIO()):
            site_feed,_=site.build_feed(root,stale,stale)
        site_rows={o.findtext('vendorCode'):o for o in site_feed.findall('.//offer')}
        for sku in UNAVAILABLE_TREAT_SKUS:
            self.assertEqual(site_rows[sku].get('available'),'false')
            self.assertEqual(site_rows[sku].findtext('quantity_in_stock'),'0')
            mono_offer=mono.build_offer(restored[sku],{},stale)
            self.assertFalse(mono_offer['availability'])
            self.assertEqual(mono_offer['stock'],0)
        self.assertEqual(home_food.calculate_stock('70100_box6',base),0)
        for sku in ('70100_box1','70100_box2'):
            self.assertEqual(home_food.calculate_stock(sku,base),0)
            self.assertEqual(site_rows[sku].get('available'),'false')
            self.assertFalse(mono.build_offer(restored[sku],{},stale)['availability'])

    def test_hidden_paused_bundles_are_explicitly_zero_in_site_import(self):
        root=etree.fromstring(b'<yml_catalog><shop><offers/></shop></yml_catalog>')
        site.ensure_paused_bundle_zeros(root)
        site.ensure_paused_bundle_zeros(root)
        rows=root.findall('.//offer')
        self.assertEqual(len(rows),10)
        self.assertEqual({r.findtext('vendorCode') for r in rows},set(PAUSED_TREAT_BUNDLE_SKUS))
        for row in rows:
            self.assertEqual(row.get('available'),'false')
            self.assertEqual(row.findtext('quantity_in_stock'),'0')

    def test_hidden_paused_bundles_keep_zero_offers_without_reactivating_cached_stock(self):
        previous={'data':[{'code':sku,'stock':21,'availability':True,
                           'warehouses':[{'id':'HOME_FOOD','stock':21}]}
                          for sku in sorted(PAUSED_TREAT_BUNDLE_SKUS)]}
        current=mono.keep_paused_bundle_offers([],previous)
        self.assertEqual({item['code'] for item in current},set(PAUSED_TREAT_BUNDLE_SKUS))
        for item in current:
            self.assertFalse(item['availability'])
            self.assertEqual(item['stock'],0)
            self.assertTrue(all(w['stock']==0 for w in item['warehouses']))
        self.assertTrue(all(item['stock']==21 for item in previous['data']))
        self.assertEqual(len(mono.keep_paused_bundle_offers(current,previous)),10)

    def test_prom_marks_unavailable_treats_and_their_sets_unavailable(self):
        with patch.dict(os.environ,{'PROM_API_TOKEN':'test-only'}):
            import generate_prom_update_feed as prom
        skus=tuple(sorted(UNAVAILABLE_TREAT_SKUS))
        cards={s:{'id':i+1,'sku':s,'name':'HOME FOOD'} for i,s in enumerate(skus)}
        stale={s:offer((s,'HOME FOOD','HOME FOOD')) for s in skus}
        with contextlib.redirect_stdout(io.StringIO()):
            updates=prom.build_updates(cards,set(),stale,set())
        self.assertEqual(updates,[{'id':i+1,'presence':'not_available'} for i in range(len(skus))])

    def test_all_ten_doms_notice_rows_and_lung_products_are_blocked(self):
        for row in RETIRED:
            with self.subTest(row=row):
                self.assertTrue(is_discontinued(*row))

    def test_obsolete_articles_are_caught_by_recipe_and_exact_pack_size(self):
        for _, name, vendor in RETIRED[:10]:
            with self.subTest(name=name):
                self.assertTrue(is_discontinued("unrecognized-article", name, vendor))

    def test_other_pack_sizes_recipes_colors_and_brands_are_unchanged(self):
        for row in ACTIVE:
            with self.subTest(row=row):
                self.assertFalse(is_discontinued(*row))

    def test_lung_boxes_and_lung_bundle_remain_blocked_with_stale_stock(self):
        for sku in ["1016008_box", "1016008-10", "1016008*10шт", "3016004_", "1016008_BOX"]:
            with self.subTest(sku=sku):
                self.assertTrue(is_discontinued(sku))
        self.assertEqual(home_food.calculate_stock("1016008", {"1016008": 999}), 0)
        self.assertEqual(home_food.calculate_stock("70100_box7", {s:21 for s in home_food.BUNDLES['70100_box7']}), 0)

    def test_doms_stale_stock_is_zeroed_and_not_replenished_or_exported(self):
        rows = RETIRED[:10] + [ACTIVE[0]]
        catalog = {s:{"name":n,"brand":v.casefold().replace(' ','')} for s,n,v in rows}
        stock = {s:20 for s,_,_ in rows}
        doms.replenish(catalog, stock)
        for sku,_,_ in RETIRED[:10]:
            self.assertEqual(stock[sku], 0)
        self.assertEqual(stock[ACTIVE[0][0]], 20)
        codes = doms.build_yml(catalog, stock).xpath('.//vendorCode/text()')
        self.assertEqual(codes, [ACTIVE[0][0]])

    def test_home_food_supplier_feed_omits_lungs_and_beef_mix(self):
        rows = RETIRED[10:] + [ACTIVE[11]]
        products = {s:n for s,n,_ in rows}
        stock = {s:999 for s in products}
        codes = home_food.build_yml(products, stock).xpath('.//vendorCode/text()')
        self.assertEqual(codes, [ACTIVE[11][0]])

    def test_mono_stock_cannot_override_a_retired_product(self):
        for row in RETIRED:
            with self.subTest(row=row):
                self.assertIsNone(mono.build_offer(offer(row), {}, {row[0]:999}))
        self.assertIsNotNone(mono.build_offer(offer(ACTIVE[1]), {}, {ACTIVE[1][0]:3}))

    def test_xml_and_json_mono_feeds_exclude_the_same_retired_products(self):
        root=etree.Element('yml_catalog')
        offers=etree.SubElement(root,'offers')
        for row in RETIRED+[ACTIVE[1]]:
            offers.append(offer(row))
        class Response:
            content=etree.tostring(root)
            def raise_for_status(self): pass
        with tempfile.TemporaryDirectory() as tmp:
            old=os.getcwd()
            try:
                os.chdir(tmp)
                with patch.object(products_feed.requests,'get',return_value=Response()), patch.object(products_feed,'restore_confirmed_treats',side_effect=lambda root:root), contextlib.redirect_stdout(io.StringIO()):
                    products_feed.main()
                codes=etree.parse('public/products-feed.xml').xpath('.//vendorCode/text()')
            finally:
                os.chdir(old)
        self.assertEqual(codes,[ACTIVE[1][0]])

    def test_site_update_omits_retired_rows_even_with_own_and_supplier_stock(self):
        root=etree.Element('yml_catalog')
        offers=etree.SubElement(root,'offers')
        for i in range(2000):
            offers.append(offer((f'control-{i}',f'Control {i}','Untracked')))
        for row in RETIRED+[ACTIVE[1]]:
            offers.append(offer(row))
        quantities={s:999 for s,_,_ in RETIRED+[ACTIVE[1]]}
        feed,_=site.build_feed(root,quantities,quantities)
        self.assertEqual(feed.xpath('.//vendorCode/text()'),[ACTIVE[1][0]])

    def test_manual_platform_removal_is_not_overwritten_by_prom_sync(self):
        with patch.dict(os.environ,{'PROM_API_TOKEN':'test-only'}):
            import generate_prom_update_feed as prom
        cards={s.upper():{'id':i+1,'sku':s.upper(),'name':n} for i,(s,n,_) in enumerate(RETIRED) if s!='017954'}
        with contextlib.redirect_stdout(io.StringIO()):
            updates=prom.build_updates(cards,set(),{},set())
        self.assertEqual(updates,[])


if __name__=='__main__':
    unittest.main()
