import csv
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path


IST = timezone(timedelta(hours=5, minutes=30))


def rupees(value):
    paise = Decimal(value) * 100
    if paise != paise.to_integral_value():
        raise ValueError(f"Fractional paise in {value!r}")
    return int(paise)


def local_datetime(value):
    parsed = datetime.fromisoformat(value)
    return parsed.replace(tzinfo=IST) if parsed.tzinfo is None else parsed.astimezone(IST)


def local_date(value):
    return local_datetime(value).date().isoformat()


def unix_date(value):
    return datetime.fromtimestamp(int(value), IST).date().isoformat()


def cashfree_payment_date(value):
    return datetime.strptime(value, "%d-%m-%Y %H:%M:%S").date().isoformat()


def cashfree_settlement_date(value):
    return datetime.strptime(value, "%d/%m/%Y").date().isoformat()


def bank_date(value):
    return datetime.strptime(value, "%d-%b-%Y").date().isoformat()


def bank_credit(value):
    return rupees(value) if value else 0


# Keys specify the normalized column, source column, and optional conversion.
SOURCES = {
    "store_orders": ("orders", None, {
        "order_id": "order_id", "ordered_on": ("created_at", local_date),
        "ordered_at": ("created_at", lambda v: local_datetime(v).isoformat()),
        "amount": ("total", rupees), "method": "payment_method", "gateway": "gateway",
        "status": "financial_status", "delivery_status": "delivery_status",
        "delivered_on": ("delivered_at", lambda v: local_date(v) if v else None),
    }),
    "razorpay_payments": ("payments", "razorpay", {
        "payment_id": "id", "order_id": "order_receipt", "amount": ("amount", int),
        "status": ("status", lambda v: {"captured": "success", "failed": "failed"}[v]),
        "fee": ("fee", int), "tax": ("tax", int), "observed_on": ("created_at", unix_date),
    }),
    "cashfree_payments": ("payments", "cashfree", {
        "payment_id": "cf_payment_id", "order_id": "order_id", "amount": ("payment_amount", rupees),
        "status": ("payment_status", str.lower), "fee": ("service_charge", rupees),
        "tax": ("service_tax", rupees), "observed_on": ("payment_time", cashfree_payment_date),
    }),
    "razorpay_settlements": ("settlements", "razorpay", {
        "settlement_id": "settlement_id", "kind": "type", "entity_id": "entity_id",
        "amount": ("amount", int), "fee": ("fee", int), "tax": ("tax", int),
        "paid_on": ("settled_on", local_date), "reference": "utr",
    }),
    "cashfree_settlements": ("settlements", "cashfree", {
        "settlement_id": "settlement_id", "kind": ("transfer_type", str.lower),
        "entity_id": "reference_id", "amount": ("amount", rupees),
        "fee": ("service_charge", rupees), "tax": ("service_tax", rupees),
        "paid_on": ("settlement_date", cashfree_settlement_date), "reference": "utr_no",
    }),
    "refunds": ("refunds", None, {
        "refund_id": "refund_id", "gateway": "gateway", "order_id": "order_id",
        "payment_id": "payment_id", "amount": ("amount", rupees), "status": "status",
        "observed_on": ("created_at", local_date),
    }),
    "chargebacks": ("chargebacks", None, {
        "dispute_id": "dispute_id", "gateway": "gateway", "payment_id": "payment_id",
        "amount": ("amount", rupees), "status": "status", "observed_on": ("opened_at", local_date),
    }),
    "cod_remittances": ("remittances", None, {
        "awb": "awb", "order_id": "order_id", "collected": ("cod_collected", rupees),
        "amount": ("remitted_amount", rupees), "reference": "remittance_ref",
        "paid_on": ("remittance_date", local_date),
    }),
    "bank_statement": ("bank_lines", None, {
        "posted_on": ("date", bank_date), "narration": "narration", "credit": ("credit", bank_credit),
    }),
}


def read_source(folder, name, mapping, gateway):
    path = folder / f"{name}.csv"
    fields = {key: (spec, str) if isinstance(spec, str) else spec for key, spec in mapping.items()}
    with path.open(newline="", encoding="utf-8-sig") as file:
        reader = csv.DictReader(file, strict=True)
        header = reader.fieldnames or []
        missing = {source for source, _ in fields.values()} - set(header)
        if missing or len(header) != len(set(header)):
            raise ValueError(f"{path.name}: invalid header; missing {sorted(missing)}")
        for row in reader:
            try:
                if None in row or None in row.values():
                    raise ValueError("Row has a different number of cells than its header")
                record = {key: convert(row[source].strip()) for key, (source, convert) in fields.items()}
                if gateway:
                    record["gateway"] = gateway
                for key, value in record.items():
                    optional_order_link = key == "order_id" and name in {"razorpay_payments", "cashfree_payments"}
                    if not optional_order_link and (key.endswith("_id") or key in {"reference", "awb"}) and not value:
                        raise ValueError(f"Missing {key}")
                yield record
            except (ValueError, ArithmeticError, KeyError, OSError) as error:
                raise ValueError(f"{path.name}:{reader.line_num}: {error}") from error


def import_snapshot(database, folder):
    batches = [
        (table, list(read_source(folder, name, mapping, gateway)))
        for name, (table, gateway, mapping) in SOURCES.items()
    ]
    with closing(sqlite3.connect(database)) as connection, connection:
        connection.executescript(Path(__file__).with_name("schema.sql").read_text(encoding="utf-8"))
        connection.execute("BEGIN IMMEDIATE")
        order_columns = {column[1] for column in connection.execute("PRAGMA table_info(orders)")}
        if "ordered_at" not in order_columns:
            connection.execute("ALTER TABLE orders ADD COLUMN ordered_at TEXT NOT NULL DEFAULT ''")
        for table in dict.fromkeys(table for table, _ in batches):
            connection.execute(f"DELETE FROM {table}")
        for table, records in batches:
            if records:
                columns = ", ".join(records[0])
                parameters = ", ".join(f":{column}" for column in records[0])
                connection.executemany(f"INSERT INTO {table} ({columns}) VALUES ({parameters})", records)
    return {name: len(records) for name, (_, records) in zip(SOURCES, batches, strict=True)}
