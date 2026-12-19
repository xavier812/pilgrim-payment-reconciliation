import argparse
import csv
import sqlite3
from datetime import date
from decimal import Decimal
from pathlib import Path
from tempfile import NamedTemporaryFile

from .exceptions import find_exceptions
from .import_csv import import_snapshot


def export_csv(destination, findings):
    destination.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(
        mode="w", newline="", encoding="utf-8", dir=destination.parent, delete=False,
    ) as file:
        staged_file = Path(file.name)
        try:
            writer = csv.writer(file)
            writer.writerow(("issue_type", "order_id", "payment_id", "amount", "explanation"))
            for issue in findings:
                amount = format(Decimal(issue.paise).scaleb(-2), ".2f")
                writer.writerow((issue.issue_type, issue.order_id, issue.payment_id, amount, issue.explanation))
            file.close()
            staged_file.replace(destination)
        finally:
            file.close()
            staged_file.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description="Import and reconcile a monthly payment snapshot.")
    parser.add_argument("--db", type=Path, default=Path("reconciliation.sqlite3"))
    commands = parser.add_subparsers(dest="command", required=True)
    load = commands.add_parser("import", help="Replace the database snapshot from nine CSV files")
    load.add_argument("data", type=Path)
    export = commands.add_parser("export", help="Generate an exceptions CSV from the saved snapshot")
    export.add_argument("--month", type=date.fromisoformat, required=True, help="First day (YYYY-MM-DD)")
    export.add_argument("--as-of", type=date.fromisoformat, required=True, help="Inclusive evidence date in IST")
    export.add_argument("--output", type=Path, default=Path("output/exceptions.csv"))
    args = parser.parse_args()

    try:
        if args.command == "import":
            counts = import_snapshot(args.db, args.data)
            print(f"Imported {sum(counts.values()):,} rows from {len(counts)} CSV files into {args.db}.")
            return

        start = args.month
        if start.day != 1 or args.as_of < start:
            parser.error("--month must be the first day of the month and --as-of must be on or after it")
        end = date(start.year + (start.month == 12), start.month % 12 + 1, 1)
        findings = find_exceptions(args.db.resolve().as_uri() + "?mode=ro", start, end, args.as_of)
        export_csv(args.output, findings)
        print(f"Exported {len(findings):,} exceptions to {args.output}.")
    except (OSError, ValueError, sqlite3.Error, csv.Error) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
