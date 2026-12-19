CREATE TABLE IF NOT EXISTS orders (
    order_id TEXT PRIMARY KEY NOT NULL,
    ordered_on TEXT NOT NULL,
    ordered_at TEXT NOT NULL,
    amount INTEGER NOT NULL,
    method TEXT NOT NULL,
    gateway TEXT NOT NULL,
    status TEXT NOT NULL,
    delivery_status TEXT NOT NULL,
    delivered_on TEXT
);
CREATE TABLE IF NOT EXISTS payments (
    gateway TEXT NOT NULL,
    payment_id TEXT NOT NULL,
    order_id TEXT NOT NULL,
    amount INTEGER NOT NULL,
    status TEXT NOT NULL,
    fee INTEGER NOT NULL,
    tax INTEGER NOT NULL,
    observed_on TEXT NOT NULL,
    PRIMARY KEY (gateway, payment_id)
);
CREATE TABLE IF NOT EXISTS settlements (
    gateway TEXT NOT NULL,
    settlement_id TEXT NOT NULL,
    kind TEXT NOT NULL,
    entity_id TEXT NOT NULL,
    amount INTEGER NOT NULL,
    fee INTEGER NOT NULL,
    tax INTEGER NOT NULL,
    paid_on TEXT NOT NULL,
    reference TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS refunds (
    gateway TEXT NOT NULL,
    refund_id TEXT NOT NULL,
    order_id TEXT NOT NULL,
    payment_id TEXT NOT NULL,
    amount INTEGER NOT NULL,
    status TEXT NOT NULL,
    observed_on TEXT NOT NULL,
    PRIMARY KEY (gateway, refund_id)
);
CREATE TABLE IF NOT EXISTS chargebacks (
    gateway TEXT NOT NULL,
    dispute_id TEXT NOT NULL,
    payment_id TEXT NOT NULL,
    amount INTEGER NOT NULL,
    status TEXT NOT NULL,
    observed_on TEXT NOT NULL,
    PRIMARY KEY (gateway, dispute_id)
);
CREATE TABLE IF NOT EXISTS remittances (
    awb TEXT NOT NULL,
    order_id TEXT NOT NULL,
    collected INTEGER NOT NULL,
    amount INTEGER NOT NULL,
    reference TEXT NOT NULL,
    paid_on TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS bank_lines (
    posted_on TEXT NOT NULL,
    narration TEXT NOT NULL,
    credit INTEGER NOT NULL
);
