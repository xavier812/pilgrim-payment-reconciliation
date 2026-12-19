from contextlib import closing
from dataclasses import astuple, dataclass
from datetime import datetime, timezone
from decimal import Decimal
import hashlib
import hmac
import json
import re
import sqlite3

from .import_csv import IST, rupees


EVENT_TYPES = {
    "payment.captured": ("payment", "success"),
    "payment.failed": ("payment", "failed"),
    "refund.processed": ("refund", "processed"),
    "refund.failed": ("refund", "failed"),
}
EVENT_TABLE = """
CREATE TABLE IF NOT EXISTS payment_events (
    event_id TEXT PRIMARY KEY NOT NULL,
    gateway TEXT NOT NULL,
    kind TEXT NOT NULL,
    status TEXT NOT NULL,
    payment_id TEXT NOT NULL,
    order_id TEXT NOT NULL,
    refund_id TEXT NOT NULL,
    amount BIGINT NOT NULL,
    occurred_at TEXT NOT NULL,
    observed_on TEXT NOT NULL,
    body BLOB NOT NULL
)
"""


class EventConflict(Exception):
    """An accepted event ID was reused for a different request."""


@dataclass(frozen=True)
class PaymentEvent:
    event_id: str
    gateway: str
    kind: str
    status: str
    payment_id: str
    order_id: str
    refund_id: str
    amount: int
    occurred_at: str
    observed_on: str


def valid_signature(secret, body, signature):
    if not signature or not re.fullmatch(r"[0-9a-fA-F]{64}", signature):
        return False
    expected = hmac.digest(secret.encode("utf-8"), body, hashlib.sha256).hex()
    return hmac.compare_digest(expected, signature.lower())


def identifier(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_.:-]{1,128}", value):
        raise ValueError("Invalid event identifier")
    return value


def parse_event(body, header_id):
    payload = json.loads(body.decode("utf-8"), parse_float=Decimal)
    if not isinstance(payload, dict) or not isinstance(payload.get("data"), dict):
        raise ValueError("Expected an event object with data")
    event_id = identifier(payload.get("id"))
    if event_id != header_id:
        raise ValueError("Header and signed event ID differ")
    event_type = payload.get("type")
    if not isinstance(event_type, str) or event_type not in EVENT_TYPES:
        raise ValueError("Unsupported event type")
    kind, status = EVENT_TYPES[event_type]
    created_at = payload.get("created_at")
    if not isinstance(created_at, str):
        raise ValueError("Missing event time")
    occurred = datetime.fromisoformat(created_at)
    if occurred.utcoffset() is None:
        raise ValueError("Event time must include an offset")
    data = payload["data"]
    gateway = data.get("gateway")
    if gateway not in ("razorpay", "cashfree"):
        raise ValueError("Unknown gateway")
    raw_amount = data.get("amount")
    if type(raw_amount) not in (int, Decimal) or not 0 <= raw_amount <= 1_000_000_000_000:
        raise ValueError("Invalid rupee amount")
    return PaymentEvent(
        event_id, gateway, kind, status, identifier(data.get("payment_id")),
        identifier(data.get("order_id")), identifier(data.get("refund_id")) if kind == "refund" else "",
        rupees(raw_amount), occurred.astimezone(timezone.utc).isoformat(timespec="microseconds"),
        occurred.astimezone(IST).date().isoformat(),
    )


def accept_event(database, event, body):
    with closing(sqlite3.connect(database)) as connection, connection:
        connection.execute("BEGIN IMMEDIATE")
        connection.execute(EVENT_TABLE)
        existing = connection.execute(
            "SELECT body FROM payment_events WHERE event_id = ?", (event.event_id,),
        ).fetchone()
        if existing:
            if existing[0] != body:
                raise EventConflict
            return False
        connection.execute(
            "INSERT INTO payment_events VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (*astuple(event), body),
        )
    return True


def sqlite_events(connection, as_of):
    table = connection.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'payment_events'",
    ).fetchone()
    if not table:
        return []
    return connection.execute(
        """SELECT event_id, gateway, kind, status, payment_id, order_id, refund_id, amount, occurred_at,
                  observed_on
           FROM payment_events WHERE observed_on <= ?
           ORDER BY (status = 'failed'), occurred_at DESC, event_id DESC""",
        (as_of,),
    ).fetchall()


def preferred_events(rows):
    preferred = {}
    for row in rows:
        key = (row["gateway"], row["kind"], row["refund_id"] or row["payment_id"])
        preferred.setdefault(key, row)
    return preferred


def overlay_events(connection, payments, refunds, as_of, rows):
    events = preferred_events(rows)
    if not events:
        return payments, refunds
    payments_by_id = {(row["gateway"], row["payment_id"]): row for row in payments}
    refunds_by_id = {(row["gateway"], row["refund_id"]): row for row in refunds}
    payout_fees = {}
    for row in connection.execute(
        """SELECT gateway, entity_id, SUM(fee) AS fee, SUM(tax) AS tax
           FROM settlements WHERE kind = 'payment' AND paid_on <= ? GROUP BY gateway, entity_id""",
        (as_of,),
    ):
        payout_fees[(row["gateway"], row["entity_id"])] = (row["fee"], row["tax"])
    for (gateway, kind, entity_id), event in events.items():
        key = gateway, entity_id
        records = payments_by_id if kind == "payment" else refunds_by_id
        current = records.get(key)
        if current and (current["status"] != "failed" or event["status"] == "failed"):
            continue
        normalized = {field: event[field] for field in (
            "gateway", "order_id", "payment_id", "amount", "status", "observed_on",
        )}
        if kind == "refund":
            normalized["refund_id"] = entity_id
        else:
            normalized["fee"], normalized["tax"] = payout_fees.get(key, (0, 0))
        records[key] = normalized
    return list(payments_by_id.values()), list(refunds_by_id.values())
