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
            dict(settlement_id="batch", reference="UTR123", amount=50250, fee=200, tax=50,
                 paid_on="2026-11-28"),
        ]
        bank = [
            dict(narration="NEFT/UTR123/GATEWAY", credit=25000),
            dict(narration="NEFT/UTR999/GATEWAY", credit=50000),
        ]
        findings = list(bank_exceptions(settlements, [], bank, date(2026, 12, 9)))
        with tempfile.TemporaryDirectory() as folder:
            destination = Path(folder) / "output" / "exceptions.csv"
            export_csv(destination, findings)
            with destination.open(newline="", encoding="utf-8") as file:
                header, row = csv.reader(file)
        self.assertEqual(header, ["issue_type", "order_id", "payment_id", "amount", "explanation"])
        self.assertEqual(row[:4], ["BANK_CREDIT_SHORT", "", "batch", "250.00"])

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
