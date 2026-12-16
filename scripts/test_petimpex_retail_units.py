import unittest
from datetime import datetime
from zoneinfo import ZoneInfo
from lxml import etree
from generate_petimpex_catalog import clean_catalog
from generate_site_stock_feed import load_petimpex_prices, fresh_petimpex_availability
from generate_petimpex_stock import select_products
from petimpex_retail_units import retail_pack_price, add_retail_packs

class PetimpexRetailPackTests(unittest.TestCase):
    def payload(self):
        root = etree.Element('yml_catalog', date='16.12.2026 10:00:00')
        offers = etree.SubElement(root, 'offers')
        for i in range(1001):
            sku = ['720474 - 142', '720374 - 145'][i] if i < 2 else f'single-{i}'
            offer = etree.SubElement(offers, 'offer', id=sku, available='true')
            etree.SubElement(offer, 'name').text = 'Консерва 400 г (6 шт/уп)'
            etree.SubElement(offer, 'price').text = '388.38' if i == 1 else '270.84'
            etree.SubElement(offer, 'purchaseprice').text = '125.76'
            etree.SubElement(offer, 'vendorCode').text = f'ean-{i}'
            etree.SubElement(offer, 'quantity_in_stock').text = '2'
        return etree.tostring(root)

    def test_singles_preserved_and_new_kits_have_separate_prices(self):
        payload = self.payload()
        tracked = {'720474 - 142', '720374 - 145', '720474 - 142 - 6', '720374 - 145 - 6'} | {f'single-{i}' for i in range(2, 1001)}
        root, _, _, _ = clean_catalog(payload)
        rows = {o.findtext('vendorCode'): o for o in root.findall('.//offer')}
        expected = {'720474 - 142': '270.84', '720374 - 145': '388.38', '720474 - 142 - 6': '1625.04', '720374 - 145 - 6': '2330.28', 'single-2': '270.84'}
        for source in (payload, etree.tostring(root)):
            prices = load_petimpex_prices(source, tracked)
            for sku, price in expected.items():
                self.assertEqual(prices[sku], price)
                self.assertEqual(rows[sku].findtext('price'), price)
        self.assertIsNotNone(rows['720474 - 142'].find('barcode'))
        for sku in ('720474 - 142 - 6', '720374 - 145 - 6'):
            self.assertIsNone(rows[sku].find('barcode'))
            self.assertIsNone(rows[sku].find('purchaseprice'))
            self.assertIn('6 × 400 г', rows[sku].findtext('name'))
        self.assertEqual(len(root.findall('.//offer')), 1003)
        add_retail_packs(root)
        self.assertEqual(len(root.findall('.//offer')), 1003)

    def test_future_price_change_preserves_single_unit(self):
        self.assertEqual(retail_pack_price('720474 - 142', '300,50'), '300.50')
        self.assertEqual(retail_pack_price('720474 - 142 - 6', '300,50'), '1803.00')

    def test_conditional_availability_is_not_divided_by_six(self):
        root = add_retail_packs(etree.fromstring(self.payload()))
        supplier = {o.get('id'): {'name': o.findtext('name'), 'stock': int(o.findtext('quantity_in_stock'))} for o in root.findall('.//offer')}
        kits = {'720474 - 142 - 6', '720374 - 145 - 6'}
        products = select_products(supplier, set(), {sku: sku for sku in kits})
        self.assertEqual({sku: row['stock'] for sku, row in products.items()}, {sku: 2 for sku in kits})
        now = datetime(2026, 12, 16, 11, tzinfo=ZoneInfo('Europe/Kyiv'))
        self.assertTrue(fresh_petimpex_availability(self.payload(), kits, now)['720474 - 142 - 6'])
        raw = etree.fromstring(self.payload())
        raw.find('.//offer').set('available', 'false')
        raw.find('.//offer/quantity_in_stock').text = '0'
        availability = fresh_petimpex_availability(etree.tostring(raw), kits, now)
        self.assertFalse(availability['720474 - 142 - 6'])
        self.assertTrue(availability['720374 - 145 - 6'])

if __name__ == '__main__':
    unittest.main()
