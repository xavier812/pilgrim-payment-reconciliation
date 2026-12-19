import csv
import sqlite3
import tempfile
import unittest
from datetime import date
from pathlib import Path

from reconciliation.__main__ import export_csv
from reconciliation.exceptions import bank_exceptions, order_exceptions
from reconciliation.import_csv import SOURCES, import_snapshot, rupees, unix_date


class ReconciliationTests(unittest.TestCase):
    def test_money_and_utc_boundary(self):
        self.assertEqual(rupees("23.01"), 2301)
        with self.assertRaises(ValueError):
            rupees("23.001")
        self.assertEqual(unix_date("1796065200"), "2026-12-01")

    def test_bank_reference_and_csv_contract(self):
        settlements = [
            dict(gateway="cashfree", settlement_id="batch", reference="UTR123", amount=50250, fee=200, tax=50,
                 paid_on="2026-11-28"),
        ]
        bank = [
            dict(narration="NEFT/UTR123/GATEWAY", credit=25000, posted_on="2026-11-29"),
            dict(narration="NEFT/UTR999/GATEWAY", credit=50000, posted_on="2026-11-29"),
        ]
        findings = list(bank_exceptions(settlements, [], bank, date(2026, 12, 9)))
        with tempfile.TemporaryDirectory() as folder:
            destination = Path(folder) / "output" / "exceptions.csv"
            export_csv(destination, findings)
            with destination.open(newline="", encoding="utf-8") as file:
                header, row = csv.reader(file)
        self.assertEqual(header, ["issue_type", "order_id", "payment_id", "amount", "explanation"])
        self.assertEqual(row[:4], ["BANK_CREDIT_SHORT", "", "batch", "250.00"])
        evidence = findings[0].evidence
        self.assertEqual((evidence.reference, evidence.expected_paise, evidence.observed_paise),
                         ("UTR123", 50000, 25000))
        self.assertEqual([source.file for source in evidence.sources],
                         ["cashfree_settlements.csv", "bank_statement.csv"])

        missing, = bank_exceptions(settlements, [], bank[1:], date(2026, 12, 9))
        self.assertEqual(missing.issue_type, "BANK_CREDIT_MISSING")
        self.assertIsNone(missing.evidence.observed_paise)
        self.assertIn("No matching credit", missing.evidence.sources[-1].detail)

    def test_overdue_cod_evidence_shows_delivery_and_due_date(self):
        order = dict(order_id="PG1", method="cod", amount=12500, delivery_status="delivered",
                     delivered_on="2026-11-28")
        start = date(2026, 11, 1)
        self.assertEqual(list(order_exceptions([order], [], [], date(2026, 12, 8), start)), [])
        issue, = order_exceptions([order], [], [], date(2026, 12, 9), start)
        self.assertEqual(issue.issue_type, "COD_REMITTANCE_MISSING")
        self.assertIn(("Remittance due", "2026-12-08"), issue.evidence.facts)
        self.assertIsNone(issue.evidence.observed_paise)

    def test_missing_razorpay_capture_at_utc_boundary_is_unconfirmed(self):
        first = date(2026, 11, 1)
        order = dict(order_id="order", amount=45000, method="prepaid", status="paid", gateway="razorpay",
                     ordered_at="2026-11-01T05:29:59+05:30")
        self.assertEqual(list(order_exceptions([order], [], [], date(2026, 12, 9), first)), [])
        order["ordered_at"] = "2026-11-01T05:30:00+05:30"
        findings = list(order_exceptions([order], [], [], date(2026, 12, 9), first))
        self.assertEqual([issue.issue_type for issue in findings], ["ORDER_WITHOUT_CAPTURE"])

    def test_duplicate_primary_key_rolls_back_the_replacement(self):
        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)
            database = folder / "test.sqlite3"
            for name, (_, _, mapping) in SOURCES.items():
                header = [spec if isinstance(spec, str) else spec[0] for spec in mapping.values()]
                with (folder / f"{name}.csv").open("w", newline="", encoding="utf-8") as file:
                    csv.writer(file).writerow(dict.fromkeys(header))

            path = folder / "store_orders.csv"
            first_order = ("order-1", "2026-11-15", "100.00", "prepaid", "razorpay", "paid", "pending", "")
            with path.open("a", newline="", encoding="utf-8") as file:
                csv.writer(file).writerow(first_order)
            import_snapshot(database, folder)
            import_snapshot(database, folder)
            with path.open("a", newline="", encoding="utf-8") as file:
                csv.writer(file).writerow(first_order)
            with self.assertRaises(sqlite3.IntegrityError):
                import_snapshot(database, folder)
            connection = sqlite3.connect(database)
            try:
                self.assertEqual(connection.execute("SELECT order_id FROM orders").fetchall(), [("order-1",)])
            finally:
                connection.close()


if __name__ == "__main__":
    unittest.main()
