from datetime import date
import unittest

from reconciliation.exceptions import Snapshot, chargeback_exceptions
from reconciliation.totals import reconcile_totals


START = date(2026, 11, 1)
END = date(2026, 12, 1)
CUTOFF = date(2026, 12, 9)


class TotalsTests(unittest.TestCase):
    def test_shortfalls_at_each_stage_and_chargeback_counted_once(self):
        payment = dict(gateway="razorpay", payment_id="P1", order_id="O1", amount=900, status="success",
                       fee=100, tax=0, observed_on="2026-11-19")
        dispute = dict(gateway="razorpay", dispute_id="D1", payment_id="P1", status="lost",
                       amount=200, observed_on="2026-11-20")
        batch = dict(gateway="razorpay", settlement_id="S1", reference="UTR1", fee=0, tax=0,
                     paid_on="2026-11-21")
        snapshot = Snapshot(
            orders=[dict(order_id="O1", amount=1000, method="prepaid")],
            payments=[payment],
            refunds=[],
            chargebacks=[dispute],
            settlements=[dict(batch, kind="payment", entity_id="P1", amount=700),
                         dict(batch, kind="adjustment", entity_id="D1", amount=-200)],
            remittances=[],
            bank_lines=[dict(narration="NEFT/UTR1/GATEWAY", credit=300)],
        )
        totals = reconcile_totals(snapshot, START, END, CUTOFF)
        self.assertEqual(list(chargeback_exceptions([dispute], [payment], snapshot.settlements, CUTOFF)), [])
        self.assertEqual(totals.expected, 700)
        self.assertEqual(totals.received, 300)
        self.assertEqual(totals.in_transit, 0)
        self.assertEqual(totals.explained, 400)
        self.assertEqual(totals.difference, 0)
        self.assertEqual(totals.exception_breakdown, {
            "Gateway obligations vs reported payouts": 100,
            "Reported payouts vs matched bank credits": 200,
            "Store orders vs gateway captures": 100,
        })

    def test_missing_open_chargeback_and_unexpected_won_deduction(self):
        dispute = dict(gateway="cashfree", dispute_id="D1", payment_id="P1", status="open",
                       amount=500, observed_on="2026-11-20")
        missing = list(chargeback_exceptions([dispute], [], [], CUTOFF))
        self.assertEqual([(row.issue_type, row.paise) for row in missing],
                         [("CHARGEBACK_DEDUCTION_MISSING", 500)])
        dispute["status"] = "won"
        adjustment = dict(gateway="cashfree", kind="adjustment", entity_id="D1",
                          settlement_id="S1", amount=-499, fee=0, tax=0)
        unexpected = list(chargeback_exceptions([dispute], [], [adjustment], CUTOFF))
        self.assertEqual([(row.issue_type, row.paise) for row in unexpected],
                         [("CHARGEBACK_UNEXPECTED_DEDUCTION", 499)])

    def test_pending_cod_payment_is_separate_from_overdue_cod(self):
        recent = dict(method="cod", order_id="C1", amount=450, delivery_status="delivered",
                      delivered_on="2026-12-01")
        late = dict(recent, order_id="C2", delivered_on="2026-11-28", amount=500)
        totals = reconcile_totals(Snapshot([recent, late], [], [], [], [], [], []), START, END, CUTOFF)
        self.assertEqual((totals.expected, totals.received, totals.in_transit, totals.explained), (950, 0, 450, 500))
        self.assertEqual(totals.difference, 0)


if __name__ == "__main__":
    unittest.main()
