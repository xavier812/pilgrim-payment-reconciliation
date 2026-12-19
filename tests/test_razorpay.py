import json
from unittest import TestCase
from unittest.mock import patch

from reconciliation.razorpay import SandboxUnavailable, fetch_test_payment


SETTINGS = {
    "RAZORPAY_KEY_ID": "rzp_test_fixture",
    "RAZORPAY_KEY_SECRET": "fixture-secret",
    "RAZORPAY_TEST_PAYMENT_ID": "pay_fixture",
}


class SandboxTests(TestCase):
    @patch.dict("os.environ", SETTINGS)
    @patch("reconciliation.razorpay.HTTPSConnection")
    def test_read_only_payment_lookup_returns_only_reconciliation_fields(self, transport):
        connection = transport.return_value
        response = connection.getresponse.return_value
        response.status = 200
        response.read.return_value = json.dumps({
            "id": "pay_fixture", "entity": "payment", "amount": 12345, "status": "captured",
            "currency": "INR", "captured": True, "amount_refunded": 100, "contact": "fixture-only",
        }).encode()
        payment = fetch_test_payment()
        transport.assert_called_once_with("api.razorpay.com", timeout=6)
        method, path = connection.request.call_args.args
        self.assertEqual((method, path), ("GET", "/v1/payments/pay_fixture"))
        self.assertTrue(connection.request.call_args.kwargs["headers"]["Authorization"].startswith("Basic "))
        self.assertEqual((payment.amount_paise, payment.amount_refunded_paise), (12345, 100))
        self.assertFalse(hasattr(payment, "contact"))

    @patch.dict("os.environ", dict(SETTINGS, RAZORPAY_KEY_ID="rzp_live_fixture"))
    @patch("reconciliation.razorpay.HTTPSConnection")
    def test_live_credentials_are_rejected_before_network_access(self, transport):
        with self.assertRaises(SandboxUnavailable):
            fetch_test_payment()
        transport.assert_not_called()
