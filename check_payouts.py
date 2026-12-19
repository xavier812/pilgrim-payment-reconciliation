"""Compare reported payout batches against bank credits by transfer reference."""

import argparse
import csv
from collections import defaultdict
from decimal import Decimal
from pathlib import Path


def rows(folder, filename):
    with (folder / filename).open(newline="", encoding="utf-8-sig") as source:
        yield from csv.DictReader(source)


def to_paise(rupees):
    scaled = Decimal(rupees) * 100
    if scaled != scaled.to_integral_value():
        raise ValueError(f"Amount has fractional paise: {rupees}")
    return int(scaled)


def reported_payouts(folder):
    totals = defaultdict(int)
    for row in rows(folder, "razorpay_settlements.csv"):
        key = ("NEFT", row["utr"].strip())
        totals[key] += int(row["amount"]) - int(row["fee"]) - int(row["tax"])
    for row in rows(folder, "cashfree_settlements.csv"):
        key = ("NEFT", row["utr_no"].strip())
        totals[key] += (
            to_paise(row["amount"])
            - to_paise(row["service_charge"])
            - to_paise(row["service_tax"])
        )
    for row in rows(folder, "cod_remittances.csv"):
        key = ("IMPS", row["remittance_ref"].strip())
        totals[key] += to_paise(row["remitted_amount"])
    return totals


def bank_credits(folder):
    credits = defaultdict(list)
    for row in rows(folder, "bank_statement.csv"):
        parts = row["narration"].split("/", 2)
        if len(parts) < 2 or not row["credit"].strip():
            continue
        key = (parts[0].strip(), parts[1].strip())
        credits[key].append(to_paise(row["credit"]))
    return credits


def rupees(paise):
    return f"{Decimal(paise).scaleb(-2):,.2f}"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("data", type=Path, help="Path to the Track 02 data folder")
    args = parser.parse_args()
    payouts = reported_payouts(args.data)
    credits = bank_credits(args.data)
    exact = 0
    for key, expected in sorted(payouts.items()):
        matches = credits.get(key, [])
        if matches == [expected]:
            exact += 1
            continue
        rail, reference = key
        amounts = ", ".join(rupees(amount) for amount in matches) or "none"
        print(f"{rail}/{reference} | reported INR {rupees(expected)} | bank credits: {amounts}")
    print(f"{exact} of {len(payouts)} reported transfers have one exact bank credit.")
    print(f"Total reported payouts: INR {rupees(sum(payouts.values()))}")


if __name__ == "__main__":
    main()
