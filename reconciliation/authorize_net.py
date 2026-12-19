from dataclasses import dataclass
from decimal import Decimal
import json
import os
import re
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener

from .sandbox import SandboxUnavailable


class NoRedirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


@dataclass(frozen=True)
class SandboxTransaction:
    transaction_id: str
    status: str
    approved: bool
    captured: bool
    authorized_amount: str


def fetch_test_transaction():
    login_id = os.environ.get("AUTHORIZE_SANDBOX_LOGIN_ID", "")
    transaction_key = os.environ.get("AUTHORIZE_SANDBOX_TRANSACTION_KEY", "")
    transaction_id = os.environ.get("AUTHORIZE_SANDBOX_TRANSACTION_ID", "")
    if not login_id or not transaction_key or not re.fullmatch(r"[1-9][0-9]{0,19}", transaction_id):
        raise SandboxUnavailable("Configure the Authorize.net sandbox merchant and test transaction ID.")
    body = json.dumps({"getTransactionDetailsRequest": {
        "merchantAuthentication": {"name": login_id, "transactionKey": transaction_key},
        "transId": transaction_id,
    }}).encode("utf-8")
    request = Request("https://apitest.authorize.net/xml/v1/request.api", data=body, headers={
        "Content-Type": "application/json", "Accept": "application/json",
    })
    try:
        # urllib honors the HTTPS proxy supplied on PythonAnywhere's free tier.
        with build_opener(NoRedirects()).open(request, timeout=8) as response:
            raw = response.read(32_769)
    except HTTPError as error:
        raise SandboxUnavailable(f"Authorize.net Sandbox returned HTTP {error.code}.") from error
    except (OSError, URLError) as error:
        raise SandboxUnavailable("Could not reach Authorize.net Sandbox. Try again shortly.") from error
    if len(raw) > 32_768:
        raise SandboxUnavailable("Authorize.net returned an unexpectedly large transaction response.")
    try:
        payload = json.loads(raw.decode("utf-8-sig"), parse_float=Decimal)
        if payload["messages"]["resultCode"] != "Ok":
            raise SandboxUnavailable("Authorize.net could not verify the configured test transaction.")
        transaction = payload["transaction"]
        status = transaction["transactionStatus"]
        amount = transaction["authAmount"]
        if (transaction["transId"] != transaction_id or not isinstance(status, str) or not status
                or type(amount) not in (int, Decimal) or not 0 <= amount <= 10**12):
            raise ValueError
        amount = Decimal(amount)
        if amount != amount.quantize(Decimal("0.01")):
            raise ValueError
        approved = transaction["responseCode"] == 1
        captured = approved and status in {"capturedPendingSettlement", "settledSuccessfully"}
    except (ValueError, TypeError, KeyError, ArithmeticError, RecursionError) as error:
        raise SandboxUnavailable("Authorize.net returned an unexpected transaction record.") from error
    return SandboxTransaction(transaction_id, status, approved, captured, format(amount, ".2f"))
