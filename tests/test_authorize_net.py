import json
from unittest import TestCase
from unittest.mock import patch

from reconciliation.authorize_net import fetch_test_transaction
from reconciliation.sandbox import SandboxUnavailable


class AuthorizeNetTests(TestCase):
    @patch.dict("os.environ", {
        "AUTHORIZE_SANDBOX_LOGIN_ID": "fixture",
        "AUTHORIZE_SANDBOX_TRANSACTION_KEY": "fixture-key",
        "AUTHORIZE_SANDBOX_TRANSACTION_ID": "123",
    })
    @patch("reconciliation.authorize_net.build_opener")
    def test_verifies_the_configured_transaction_on_the_sandbox_host(self, transport):
        opener = transport.return_value
        response = opener.open.return_value.__enter__.return_value
        record = {"transId": "123", "transactionStatus": "capturedPendingSettlement",
                  "responseCode": 1, "authAmount": 1.01, "customer": {"email": "fixture"}}

        def provider_body():
            return json.dumps({"messages": {"resultCode": "Ok"}, "transaction": record}).encode("utf-8-sig")

        response.read.return_value = provider_body()
        transaction = fetch_test_transaction()
        transport.assert_called_once()
        request, = opener.open.call_args.args
        self.assertEqual(opener.open.call_args.kwargs["timeout"], 8)
        self.assertEqual(request.full_url, "https://apitest.authorize.net/xml/v1/request.api")
        self.assertEqual(request.get_method(), "POST")
        body = json.loads(request.data)
        self.assertEqual(list(body), ["getTransactionDetailsRequest"])
        self.assertEqual(body["getTransactionDetailsRequest"]["transId"], "123")
        self.assertEqual(transaction.authorized_amount, "1.01")
        self.assertTrue(transaction.captured)
        self.assertFalse(hasattr(transaction, "customer"))
        record["transId"] = "456"
        response.read.return_value = provider_body()
        with self.assertRaises(SandboxUnavailable):
            fetch_test_transaction()
