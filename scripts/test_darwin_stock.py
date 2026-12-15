import unittest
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
             patch.object(darwin, 'save_state') as save, \
             patch.object(darwin, 'update_salesdrive_stock') as update:
            with self.assertRaisesRegex(RuntimeError, 'empty or incomplete'):
                darwin.main()
        save.assert_not_called()
        update.assert_not_called()


if __name__ == '__main__':
    unittest.main()
