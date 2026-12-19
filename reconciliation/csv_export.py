import csv
from decimal import Decimal
from pathlib import Path
from tempfile import NamedTemporaryFile


def write_exceptions(file, findings):
    writer = csv.writer(file)
    writer.writerow(("issue_type", "order_id", "payment_id", "amount", "explanation"))
    for issue in findings:
        amount = format(Decimal(issue.paise).scaleb(-2), ".2f")
        writer.writerow((issue.issue_type, issue.order_id, issue.payment_id, amount, issue.explanation))


def export_csv(destination, findings):
    destination.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(
        mode="w", newline="", encoding="utf-8", dir=destination.parent, delete=False,
    ) as file:
        staged_file = Path(file.name)
        try:
            write_exceptions(file, findings)
            file.close()
            staged_file.replace(destination)
        finally:
            file.close()
            staged_file.unlink(missing_ok=True)
