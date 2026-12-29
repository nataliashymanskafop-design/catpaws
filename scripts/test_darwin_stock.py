import unittest
import tempfile
from pathlib import Path
from lxml import etree
from unittest.mock import patch
import generate_darwin_stock as darwin


class DarwinPublishingTests(unittest.TestCase):
    def test_crm_failure_does_not_freeze_validated_supplier_snapshot(self):
        offers = ''.join(
            f'<offer available="true"><vendor>happyOne</vendor>'
            f'<vendorCode>new-{i}</vendorCode></offer>' for i in range(100)
        )
        payload = f'<yml_catalog><shop><offers>{offers}</offers></shop></yml_catalog>'.encode()
        with patch.dict(darwin.os.environ, {'SALESDRIVE_API_KEY': 'test-only'}), \
             patch.object(darwin, 'download', return_value=payload), \
             patch.object(darwin, 'load_state', return_value={'warehouse_id': 10}), \
             patch.object(darwin, 'load_supplier_snapshot', return_value={}), \
             patch.object(darwin, 'save_state') as save, \
             patch.object(darwin, 'update_salesdrive_stock', side_effect=RuntimeError('CRM 422')):
            with self.assertRaisesRegex(RuntimeError, 'CRM 422'):
                darwin.main()
        save.assert_called_once()
        self.assertEqual(save.call_args.args[0], 10)
        self.assertEqual(save.call_args.args[1], {f'new-{i}': 2 for i in range(100)})

    def test_incomplete_catalog_never_replaces_previous_snapshot(self):
        with patch.dict(darwin.os.environ, {'SALESDRIVE_API_KEY': 'test-only'}), \
             patch.object(darwin, 'download', return_value=b'<yml_catalog><shop><offers/></shop></yml_catalog>'), \
             patch.object(darwin, 'load_supplier_snapshot', return_value={}), \
             patch.object(darwin, 'save_state') as save, \
             patch.object(darwin, 'update_salesdrive_stock') as update:
            with self.assertRaisesRegex(RuntimeError, 'empty or incomplete'):
                darwin.main()
        save.assert_not_called()
        update.assert_not_called()

    def test_supplier_file_overrides_stale_site_in_both_directions(self):
        stock = {'5160': 2, '5161': 0, 'unmatched': 2}
        snapshot = {'5160': {'available': False}, '5161': {'available': True}}
        darwin.apply_supplier_snapshot(stock, snapshot)
        self.assertEqual(stock, {'5160': 0, '5161': 2, 'unmatched': 2})

    def test_snapshot_preserves_explicit_unavailability(self):
        stock = {}
        darwin.apply_supplier_snapshot(stock, {'5194': {'available': True}})
        self.assertEqual(stock, {'5194': 0})

    def test_targeted_import_has_no_home_food_prices_or_quantities(self):
        snapshot = darwin.load_supplier_snapshot()
        self.assertEqual(len(snapshot), 205)
        self.assertNotIn('4803', snapshot)  # 7 kg site card vs 6 kg supplier pack.
        self.assertEqual(snapshot['5211']['barcode'], '8011259004086')  # 7+ cats.
        self.assertFalse(snapshot['5684']['available'])
        self.assertTrue(snapshot['5161']['available'])
        stock = {}
        darwin.apply_supplier_snapshot(stock, snapshot)
        with tempfile.TemporaryDirectory() as directory, \
                patch.object(darwin, 'SITE_FILE', str(Path(directory) / 'darwin.xml')):
            darwin.save_site_feed(snapshot, stock)
            root = etree.parse(darwin.SITE_FILE)
        offers = root.findall('.//offer')
        self.assertEqual(len(offers), len(snapshot))
        self.assertTrue(all([child.tag for child in offer] == ['vendorCode'] for offer in offers))
        self.assertEqual({item['brand'] for item in snapshot.values()}, darwin.DARWIN_BRANDS)


if __name__ == '__main__':
    unittest.main()
