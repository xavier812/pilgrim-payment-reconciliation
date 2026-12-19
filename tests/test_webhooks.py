from contextlib import closing
from datetime import date
import hmac
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest

from reconciliation.exceptions import read_snapshot
from reconciliation.webhooks import EventConflict, accept_event, parse_event, valid_signature


SECRET = "unit-test-only"


def body(event_id, event_type="payment.captured", when="2026-11-01T00:05:00+05:30", amount=72.34):
    return json.dumps({
        "id": event_id, "type": event_type, "created_at": when,
        "data": {"gateway": "razorpay", "payment_id": "pay_new", "order_id": "PG1",
                 "amount": amount, "refund_id": "rfnd_new"},
    }, separators=(",", ":")).encode()


class WebhookTests(unittest.TestCase):
    def test_signature_binds_raw_bytes_and_event_id(self):
        original = body("evt_1")
        signature = hmac.digest(SECRET.encode(), original, "sha256").hex()
        self.assertTrue(valid_signature(SECRET, original, signature))
        self.assertFalse(valid_signature(SECRET, original + b" ", signature))
        self.assertFalse(valid_signature(SECRET, original, "é" * 64))
        self.assertEqual(parse_event(original, "evt_1").amount, 7234)
        with self.assertRaises(ValueError):
            parse_event(original, "evt_2")

    def test_duplicate_conflict_out_of_order_and_cutoff(self):
        with tempfile.TemporaryDirectory() as folder:
            database = Path(folder) / "data.sqlite3"
            schema = Path("reconciliation/schema.sql").read_text(encoding="utf-8")
            with closing(sqlite3.connect(database)) as connection, connection:
                connection.executescript(schema)
                connection.execute(
                    "INSERT INTO settlements VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    ("razorpay", "S1", "payment", "pay_new", 7234, 145, 26, "2026-11-02", "UTR123"),
                )

            def deliver(event_id, *args):
                payload = body(event_id, *args)
                return accept_event(database, parse_event(payload, event_id), payload)

            self.assertTrue(deliver("evt_capture"))
            self.assertFalse(deliver("evt_capture"))
            with self.assertRaises(EventConflict):
                deliver("evt_capture", "payment.failed")
            deliver("evt_failure", "payment.failed", "2026-11-01T00:00:00+05:30")
            deliver("evt_replayed_capture")
            deliver("evt_refund", "refund.processed", "2026-11-10T01:00:00+05:30")
            deliver("evt_refund_fail", "refund.failed", "2026-11-09T01:00:00+05:30")
            start, end = date(2026, 11, 1), date(2026, 12, 1)
            earlier = read_snapshot(database, start, end, date(2026, 11, 9))
            later = read_snapshot(database, start, end, date(2026, 11, 10))
            self.assertEqual(len(later.payments), 1)
            self.assertEqual(later.payments[0]["status"], "success")
            self.assertEqual((later.payments[0]["fee"], later.payments[0]["tax"]), (145, 26))
            self.assertEqual((earlier.refunds[0]["status"], later.refunds[0]["status"]), ("failed", "processed"))


if __name__ == "__main__":
    unittest.main()
