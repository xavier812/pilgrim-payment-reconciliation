from contextlib import closing
from dataclasses import dataclass
from decimal import Decimal
from http.client import HTTPSConnection, HTTPException
import json
import os
import re

from .sandbox import SandboxUnavailable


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
    try:
        with closing(HTTPSConnection("apitest.authorize.net", timeout=8)) as connection:
            connection.request("POST", "/xml/v1/request.api", body=body, headers={
                "Content-Type": "application/json", "Accept": "application/json",
            })
            with closing(connection.getresponse()) as response:
                if response.status != 200:
                    raise SandboxUnavailable(f"Authorize.net Sandbox returned HTTP {response.status}.")
                raw = response.read(32_769)
    except (OSError, HTTPException) as error:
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
