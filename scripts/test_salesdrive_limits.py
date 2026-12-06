import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch
from urllib.error import HTTPError

import generate_home_food_stock as stock


def quota_error(period):
    body = json.dumps({"status": "error", "message":
        f'API limit reached. API method: "/api/order/list/". '
        f'API period: {period}. API limit: 1000.'}).encode()
    return HTTPError(stock.ORDER_LIST_URL, 400, "Bad Request", {}, io.BytesIO(body))


class SalesDriveQuotaTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.marker = Path(self.directory.name) / "limit"
        env = patch.dict(os.environ, {"SALESDRIVE_ORDER_LIMIT_FILE": str(self.marker)})
        env.start()
        self.addCleanup(env.stop)

    def test_daily_limit_stops_without_retry_or_empty_success(self):
        with patch.object(stock, "urlopen", side_effect=quota_error("24 hour")) as request, \
                patch.object(stock.time, "sleep") as sleep:
            with self.assertRaisesRegex(RuntimeError, "24 hour"):
                stock.api_json(stock.ORDER_LIST_URL, "test-key")
        self.assertEqual(request.call_count, 1)
        sleep.assert_not_called()
        self.assertTrue(self.marker.exists())

    def test_next_generator_does_not_spend_another_order_request(self):
        self.marker.write_text("daily limit")
        with patch.object(stock, "urlopen") as request:
            with self.assertRaisesRegex(RuntimeError, "already reached"):
                stock.api_json(stock.ORDER_LIST_URL, "test-key", params={"page": 1})
        request.assert_not_called()

    def test_product_writes_are_not_blocked_by_order_quota(self):
        self.marker.write_text("daily limit")
        response = MagicMock()
        response.__enter__.return_value.read.return_value = b'{"success":true}'
        with patch.object(stock, "urlopen", return_value=response) as request:
            result = stock.api_json(stock.PRODUCT_UPDATE_URL, "test-key", payload={"action": "update"})
        self.assertTrue(result["success"])
        request.assert_called_once()

    def test_minute_limit_can_recover_and_does_not_set_daily_marker(self):
        response = MagicMock()
        response.__enter__.return_value.read.return_value = b'{"data":[]}'
        with patch.object(stock, "urlopen", side_effect=[quota_error("1 minute"), response]) as request, \
                patch.object(stock.time, "sleep") as sleep:
            self.assertEqual(stock.api_json(stock.ORDER_LIST_URL, "test-key"), {"data": []})
        self.assertEqual(request.call_count, 2)
        sleep.assert_called_once_with(65)
        self.assertFalse(self.marker.exists())


if __name__ == "__main__":
    unittest.main()
