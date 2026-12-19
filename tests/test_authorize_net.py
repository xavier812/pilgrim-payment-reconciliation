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
    @patch("reconciliation.authorize_net.HTTPSConnection")
    def test_verifies_the_configured_transaction_on_the_sandbox_host(self, transport):
        connection = transport.return_value
        response = connection.getresponse.return_value
        response.status = 200
        record = {"transId": "123", "transactionStatus": "capturedPendingSettlement",
                  "responseCode": 1, "authAmount": 1.01, "customer": {"email": "fixture"}}

        def provider_body():
            return json.dumps({"messages": {"resultCode": "Ok"}, "transaction": record}).encode("utf-8-sig")

        response.read.return_value = provider_body()
        transaction = fetch_test_transaction()
        transport.assert_called_once_with("apitest.authorize.net", timeout=8)
        self.assertEqual(connection.request.call_args.args, ("POST", "/xml/v1/request.api"))
        body = json.loads(connection.request.call_args.kwargs["body"])
        self.assertEqual(list(body), ["getTransactionDetailsRequest"])
        self.assertEqual(body["getTransactionDetailsRequest"]["transId"], "123")
        self.assertEqual(transaction.authorized_amount, "1.01")
        self.assertTrue(transaction.captured)
        self.assertFalse(hasattr(transaction, "customer"))
        record["transId"] = "456"
        response.read.return_value = provider_body()
        with self.assertRaises(SandboxUnavailable):
            fetch_test_transaction()
