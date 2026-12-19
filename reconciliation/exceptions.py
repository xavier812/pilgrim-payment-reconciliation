from collections import defaultdict
from contextlib import closing
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from decimal import Decimal
import sqlite3

from .postgres_events import journal_url, postgres_events
from .webhooks import overlay_events, sqlite_events


@dataclass(frozen=True)
class ExceptionRow:
    issue_type: str
    order_id: str
    payment_id: str
    paise: int
    explanation: str


@dataclass(frozen=True)
class Snapshot:
    orders: list
    payments: list
    refunds: list
    chargebacks: list
    settlements: list
    remittances: list
    bank_lines: list


def group(rows, *columns):
    groups = defaultdict(list)
    for row in rows:
        groups[tuple(row[column] for column in columns)].append(row)
    return groups


def overdue(value, days, cutoff):
    return date.fromisoformat(value) + timedelta(days=days) < cutoff


def order_exceptions(orders, payments, remittances, cutoff, start):
    payments_by_order = group(payments, "order_id")
    cod_by_order = group(remittances, "order_id")
    for order in orders:
        order_id = order["order_id"]
        expected = order["amount"]
        if order["method"] == "prepaid" and expected > 0:
            attempts = payments_by_order[(order_id,)]
            successful = [row for row in attempts if row["status"] == "success"]
            if not successful:
                # The monthly Razorpay file begins at 05:30 IST on the first day.
                ordered_at = datetime.fromisoformat(order["ordered_at"])
                coverage_gap = (
                    order["gateway"] == "razorpay"
                    and ordered_at.date() == start
                    and ordered_at.time() < time(5, 30)
                )
                if order["status"] in {"paid", "refunded", "partially_refunded"} and not coverage_gap:
                    attempt = attempts[0]["payment_id"] if attempts else ""
                    yield ExceptionRow("ORDER_WITHOUT_CAPTURE", order_id, attempt, expected,
                                       "The store marks this order paid but the gateway records no successful payment.")
                continue
            successful.sort(key=lambda row: (
                row["amount"] != expected, row["gateway"] != order["gateway"],
                row["observed_on"], row["payment_id"],
            ))
            primary, *additional = successful
            if primary["amount"] != expected:
                yield ExceptionRow("PAYMENT_AMOUNT_MISMATCH", order_id, primary["payment_id"],
                                   abs(expected - primary["amount"]),
                                   "The successful payment amount differs from the store order total.")
            for extra in additional:
                if extra["amount"] > 0:
                    yield ExceptionRow("DUPLICATE_PAYMENT", order_id, extra["payment_id"], extra["amount"],
                                       "Another successful payment already covers this order's primary charge.")

        delivered = order["delivered_on"]
        if (order["method"] != "cod" or order["delivery_status"] != "delivered" or expected <= 0
                or not delivered or delivered > cutoff.isoformat()):
            continue
        rows = cod_by_order[(order_id,)]
        if not rows:
            if order["delivered_on"] and overdue(order["delivered_on"], 10, cutoff):
                yield ExceptionRow("COD_REMITTANCE_MISSING", order_id, "", expected,
                                   "The courier has reported no remittance more than ten days after delivery.")
            continue
        remitted = sum(row["amount"] for row in rows)
        if remitted < expected:
            yield ExceptionRow("COD_REMITTANCE_SHORT", order_id, rows[0]["awb"], expected - remitted,
                               "The courier reported remitting less than the store's cash-on-delivery total.")
        elif remitted > expected:
            yield ExceptionRow("COD_REMITTANCE_EXCESS", order_id, rows[0]["awb"], remitted - expected,
                               "The courier reported remitting more than the store's cash-on-delivery total.")


def entity_exceptions(orders, payments, refunds, settlements, start, end, cutoff):
    orders_by_id = {row["order_id"]: row for row in orders}
    settlement_lines = group(settlements, "gateway", "kind", "entity_id")
    for payment in payments:
        if payment["status"] != "success" or payment["amount"] <= 0:
            continue
        gateway, payment_id, order_id = payment["gateway"], payment["payment_id"], payment["order_id"]
        if order_id not in orders_by_id and start <= date.fromisoformat(payment["observed_on"]) < end:
            yield ExceptionRow("PAYMENT_WITHOUT_ORDER", order_id, payment_id, payment["amount"],
                               "The gateway captured a payment with no matching order in the store export.")
        if order_id not in orders_by_id:
            continue
        lines = settlement_lines[(gateway, "payment", payment_id)]
        net = payment["amount"] - payment["fee"] - payment["tax"]
        if not lines and net > 0 and overdue(payment["observed_on"], 2, cutoff):
            yield ExceptionRow("PAYMENT_NOT_SETTLED", order_id, payment_id, net,
                               "The gateway captured the payment but no payout line appeared within two days.")
        elif lines:
            settled_net = sum(row["amount"] - row["fee"] - row["tax"] for row in lines)
            if settled_net != net:
                yield ExceptionRow("PAYMENT_SETTLEMENT_MISMATCH", order_id, payment_id, abs(net - settled_net),
                                   "The net payout lines differ from the captured amount less gateway fees and tax.")

    for refund in refunds:
        if refund["order_id"] not in orders_by_id or refund["amount"] <= 0:
            continue
        if refund["status"] == "failed":
            yield ExceptionRow("REFUND_FAILED", refund["order_id"], refund["payment_id"], refund["amount"],
                               f"The gateway reports that refund {refund['refund_id']} failed.")
            continue
        if refund["status"] == "processed":
            lines = settlement_lines[(refund["gateway"], "refund", refund["refund_id"])]
            recorded = -sum(row["amount"] for row in lines)
            if recorded != refund["amount"] and (lines or overdue(refund["observed_on"], 2, cutoff)):
                yield ExceptionRow("REFUND_SETTLEMENT_MISMATCH", refund["order_id"], refund["payment_id"],
                                   abs(refund["amount"] - recorded),
                                   f"The payout deductions do not reconcile to processed refund {refund['refund_id']}.")


def chargeback_exceptions(chargebacks, payments, settlements, cutoff):
    payment_orders = {(row["gateway"], row["payment_id"]): row["order_id"] for row in payments}
    disputes = {(row["gateway"], row["dispute_id"]): row for row in chargebacks}
    adjustments = group((row for row in settlements if row["kind"] == "adjustment"), "gateway", "entity_id")
    for key in disputes.keys() | adjustments.keys():
        dispute = disputes.get(key)
        lines = adjustments.get(key, [])
        recorded = -sum(row["amount"] - row["fee"] - row["tax"] for row in lines)
        if dispute is None:
            if recorded:
                yield ExceptionRow("CHARGEBACK_UNKNOWN", "", lines[0]["settlement_id"], abs(recorded),
                                   f"Payout adjustment {key[1]} has no corresponding dispute as of the evidence date.")
            continue
        payment_id = dispute["payment_id"]
        order_id = payment_orders.get((dispute["gateway"], payment_id), "")
        expected = dispute["amount"] if dispute["status"] in {"open", "lost"} else 0
        if expected == recorded:
            continue
        if not lines and not overdue(dispute["observed_on"], 2, cutoff):
            continue
        if not expected:
            issue = "CHARGEBACK_UNEXPECTED_DEDUCTION"
        elif not lines:
            issue = "CHARGEBACK_DEDUCTION_MISSING"
        else:
            issue = "CHARGEBACK_AMOUNT_MISMATCH"
        yield ExceptionRow(issue, order_id, payment_id, abs(expected - recorded),
                           f"Dispute {dispute['dispute_id']} expects INR {Decimal(expected).scaleb(-2):.2f} "
                           f"in deductions but the payout lines show INR {Decimal(recorded).scaleb(-2):.2f}.")


def bank_credits(bank_lines):
    credits = defaultdict(list)
    for row in bank_lines:
        parts = row["narration"].split("/", 2)
        if len(parts) >= 2 and row["credit"] > 0:
            credits[(parts[0].strip(), parts[1].strip())].append(row["credit"])
    return credits


def payout_batches(settlements, remittances):
    for rail, rows in (("NEFT", settlements), ("IMPS", remittances)):
        for (reference,), batch in group(rows, "reference").items():
            ids = sorted({row["settlement_id"] for row in batch}) if rail == "NEFT" else [reference]
            reported = sum(row["amount"] - row["fee"] - row["tax"] for row in batch) if rail == "NEFT" else sum(
                row["amount"] for row in batch
            )
            yield rail, reference, ids[0], reported, max(row["paid_on"] for row in batch)


def bank_exceptions(settlements, remittances, bank_lines, cutoff):
    credits = bank_credits(bank_lines)
    for rail, reference, batch_id, reported, paid_on in payout_batches(settlements, remittances):
        matches = credits[(rail, reference)]
        received = sum(matches)
        if reported > 0 and not matches and paid_on < cutoff.isoformat():
            yield ExceptionRow("BANK_CREDIT_MISSING", "", batch_id, reported,
                               f"Reported payout {reference} has no matching credit on the bank statement.")
        elif matches and received != reported:
            issue = "BANK_CREDIT_SHORT" if received < reported else "BANK_CREDIT_EXCESS"
            yield ExceptionRow(issue, "", batch_id, abs(received - reported),
                               f"Bank credits for {reference} differ from the reported net payout.")


def read_snapshot(database, start, end, cutoff):
    with closing(sqlite3.connect(database, uri=True)) as connection, connection:
        connection.row_factory = sqlite3.Row
        connection.execute("BEGIN")
        as_of = cutoff.isoformat()
        orders = connection.execute(
            "SELECT * FROM orders WHERE ordered_on >= ? AND ordered_on < ? AND ordered_on <= ?",
            (start.isoformat(), end.isoformat(), as_of),
        ).fetchall()
        payments = connection.execute("SELECT * FROM payments WHERE observed_on <= ?", (as_of,)).fetchall()
        refunds = connection.execute("SELECT * FROM refunds WHERE observed_on <= ?", (as_of,)).fetchall()
        chargebacks = connection.execute("SELECT * FROM chargebacks WHERE observed_on <= ?", (as_of,)).fetchall()
        dates = (start.isoformat(), as_of)
        settlements = connection.execute("SELECT * FROM settlements WHERE paid_on BETWEEN ? AND ?", dates).fetchall()
        remittances = connection.execute("SELECT * FROM remittances WHERE paid_on BETWEEN ? AND ?", dates).fetchall()
        bank_lines = connection.execute("SELECT * FROM bank_lines WHERE posted_on BETWEEN ? AND ?", dates).fetchall()
        url = journal_url()
        events = postgres_events(url, as_of) if url else sqlite_events(connection, as_of)
        payments, refunds = overlay_events(connection, payments, refunds, as_of, events)
    return Snapshot(orders, payments, refunds, chargebacks, settlements, remittances, bank_lines)


def snapshot_exceptions(snapshot, start, end, cutoff):
    findings = [
        *order_exceptions(snapshot.orders, snapshot.payments, snapshot.remittances, cutoff, start),
        *entity_exceptions(snapshot.orders, snapshot.payments, snapshot.refunds, snapshot.settlements,
                           start, end, cutoff),
        *chargeback_exceptions(snapshot.chargebacks, snapshot.payments, snapshot.settlements, cutoff),
        *bank_exceptions(snapshot.settlements, snapshot.remittances, snapshot.bank_lines, cutoff),
    ]
    return sorted(findings, key=lambda row: (-row.paise, row.issue_type, row.order_id, row.payment_id, row.explanation))


def find_exceptions(database, start, end, cutoff):
    return snapshot_exceptions(read_snapshot(database, start, end, cutoff), start, end, cutoff)
