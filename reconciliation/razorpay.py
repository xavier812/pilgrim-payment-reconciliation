from base64 import b64encode
from contextlib import closing
from dataclasses import dataclass
from http.client import HTTPSConnection, HTTPException
import json
import os
import re


class SandboxUnavailable(Exception):
    """Razorpay Test Mode is unconfigured or could not produce usable evidence."""


@dataclass(frozen=True)
class SandboxPayment:
    payment_id: str
    amount_paise: int
    currency: str
    status: str
    captured: bool
    amount_refunded_paise: int


def fetch_test_payment():
    """Read a single configured payment from the real Razorpay Test Mode API."""
    key_id = os.environ.get("RAZORPAY_KEY_ID", "")
    secret = os.environ.get("RAZORPAY_KEY_SECRET", "")
    payment_id = os.environ.get("RAZORPAY_TEST_PAYMENT_ID", "")
    if not secret or not re.fullmatch(r"rzp_test_[A-Za-z0-9]+", key_id):
        raise SandboxUnavailable("Configure a Razorpay Test Mode key ID and secret on the server.")
    if not re.fullmatch(r"pay_[A-Za-z0-9]+", payment_id):
        raise SandboxUnavailable("Configure the ID of a payment from your Razorpay Test Mode account.")

    auth = b64encode(f"{key_id}:{secret}".encode("utf-8")).decode("ascii")
    try:
        with closing(HTTPSConnection("api.razorpay.com", timeout=6)) as connection:
            connection.request("GET", f"/v1/payments/{payment_id}", headers={
                "Authorization": f"Basic {auth}", "Accept": "application/json",
            })
            with closing(connection.getresponse()) as response:
                if response.status in (401, 403):
                    raise SandboxUnavailable("Razorpay rejected the Test Mode credentials.")
                if response.status == 404:
                    raise SandboxUnavailable("Razorpay could not find the configured test payment.")
                if response.status != 200:
                    raise SandboxUnavailable(f"Razorpay Test Mode returned HTTP {response.status}.")
                payload = response.read(32_769)
    except (OSError, HTTPException) as error:
        raise SandboxUnavailable("Could not reach Razorpay Test Mode. Try again shortly.") from error
    if len(payload) > 32_768:
        raise SandboxUnavailable("Razorpay returned an unexpectedly large payment response.")
    try:
        record = json.loads(payload)
    except (ValueError, RecursionError) as error:
        raise SandboxUnavailable("Razorpay returned an unreadable payment response.") from error
    if (
        not isinstance(record, dict) or record.get("entity") != "payment" or record.get("id") != payment_id
        or record.get("currency") != "INR"
        or record.get("status") not in ("created", "authorized", "captured", "refunded", "failed")
        or type(record.get("captured")) is not bool
        or type(record.get("amount")) is not int or type(record.get("amount_refunded")) is not int
        or not 0 <= record["amount_refunded"] <= record["amount"]
    ):
        raise SandboxUnavailable("Razorpay returned an unexpected INR payment record.")
    return SandboxPayment(payment_id, record["amount"], record["currency"], record["status"],
                          record["captured"], record["amount_refunded"])
