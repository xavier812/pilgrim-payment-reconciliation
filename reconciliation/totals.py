from collections import Counter
from dataclasses import dataclass
from datetime import date

from .exceptions import bank_credits, group, overdue, payout_batches


@dataclass(frozen=True)
class Totals:
    gross_expected: int
    fees_and_tax: int
    processed_refunds: int
    chargebacks: int
    expected: int
    received: int
    in_transit: int
    explained: int
    difference: int
    transit_breakdown: dict[str, int]
    exception_breakdown: dict[str, int]


def eligible_orders(orders, cutoff):
    prepaid = {}
    cod = {}
    for order in orders:
        if order["method"] == "prepaid":
            prepaid[order["order_id"]] = order
        elif (order["method"] == "cod" and order["delivery_status"] == "delivered"
              and order["delivered_on"] and order["delivered_on"] <= cutoff.isoformat()):
            cod[order["order_id"]] = order
    return prepaid, cod


def gateway_obligations(snapshot, start, end, prepaid, lines):
    captures = {}
    for row in snapshot.payments:
        key = (row["gateway"], "payment", row["payment_id"])
        in_month = start <= date.fromisoformat(row["observed_on"]) < end
        if row["status"] == "success" and (row["order_id"] in prepaid or in_month or key in lines):
            captures[key] = row

    fees = sum(row["fee"] + row["tax"] for row in captures.values())
    expected = {key: (row["amount"] - row["fee"] - row["tax"], row["observed_on"])
                for key, row in captures.items()}
    captured_amounts = Counter()
    for row in captures.values():
        captured_amounts[row["order_id"]] += row["amount"]

    refunds = 0
    for row in snapshot.refunds:
        key = (row["gateway"], "refund", row["refund_id"])
        payment_key = (row["gateway"], "payment", row["payment_id"])
        if row["status"] == "processed" and (row["order_id"] in prepaid or payment_key in captures or key in lines):
            expected[key] = (-row["amount"], row["observed_on"])
            refunds += row["amount"]

    chargebacks = 0
    for row in snapshot.chargebacks:
        key = (row["gateway"], "adjustment", row["dispute_id"])
        payment_key = (row["gateway"], "payment", row["payment_id"])
        if row["status"] in {"open", "lost"} and (payment_key in captures or key in lines):
            expected[key] = (-row["amount"], row["observed_on"])
            chargebacks += row["amount"]
    return expected, captured_amounts, fees, refunds, chargebacks


def reconcile_totals(snapshot, start, end, cutoff):
    """Walk from store obligations to collections, payouts and bank evidence in signed paise."""
    transit = Counter()
    gaps = Counter()
    prepaid, cod = eligible_orders(snapshot.orders, cutoff)
    gross = sum(row["amount"] for row in (*prepaid.values(), *cod.values()))
    settlement_lines = group(snapshot.settlements, "gateway", "kind", "entity_id")
    expected, captures, fees, refunds, chargebacks = gateway_obligations(
        snapshot, start, end, prepaid, settlement_lines,
    )
    for order_id in prepaid.keys() | captures.keys():
        order = prepaid.get(order_id)
        captured = captures[order_id]
        if order:
            gaps["Store orders vs gateway captures"] += order["amount"] - captured
        else:
            gaps["Captured outside selected store orders"] -= captured

    for key in expected.keys() | settlement_lines.keys():
        amount, observed_on = expected.get(key, (0, None))
        rows = settlement_lines.get(key, [])
        reported = sum(row["amount"] - row["fee"] - row["tax"] for row in rows)
        if not rows and observed_on and not overdue(observed_on, 2, cutoff):
            transit["Gateway payouts and deductions pending"] += amount
        elif not observed_on:
            gaps["Payout lines without an in-scope source obligation"] -= reported
        else:
            gaps["Gateway obligations vs reported payouts"] += amount - reported

    remittances = group(snapshot.remittances, "order_id")
    for (order_id,) in remittances.keys() | {(order_id,) for order_id in cod}:
        order = cod.get(order_id)
        rows = remittances.get((order_id,), [])
        remitted = sum(row["amount"] for row in rows)
        if not order:
            gaps["Courier remittances outside selected delivered orders"] -= remitted
        elif not rows and not overdue(order["delivered_on"], 10, cutoff):
            transit["Courier remittances pending"] += order["amount"]
        else:
            gaps["Delivered COD orders vs reported remittances"] += order["amount"] - remitted

    received = 0
    credits = bank_credits(snapshot.bank_lines)
    for batch in payout_batches(snapshot.settlements, snapshot.remittances):
        reported = batch.reported
        bank_amount = sum(row["credit"] for row in credits[(batch.rail, batch.reference)])
        received += bank_amount
        if bank_amount == 0 and reported > 0 and batch.paid_on == cutoff.isoformat():
            transit["Reported payouts awaiting bank credit"] += reported
        elif bank_amount == 0 and reported < 0:
            gaps["Negative payout batches without linked bank movement"] += reported
        else:
            gaps["Reported payouts vs matched bank credits"] += reported - bank_amount

    net_expected = gross - fees - refunds - chargebacks
    pending = sum(transit.values())
    explained = sum(gaps.values())
    return Totals(gross, fees, refunds, chargebacks, net_expected,
                  received, pending, explained, net_expected - received - pending - explained,
                  dict(sorted(transit.items())), dict(sorted(gaps.items())))
