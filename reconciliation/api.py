from dataclasses import asdict
from datetime import date
from io import StringIO
import logging
import os
from pathlib import Path
import sqlite3

from fastapi import FastAPI, HTTPException, Request
from starlette.concurrency import run_in_threadpool

from .authorize_net import fetch_test_transaction
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from .csv_export import write_exceptions
from .exceptions import read_snapshot, snapshot_exceptions
from .postgres_events import JournalUnavailable, accept_postgres_event, journal_url
from .razorpay import fetch_test_payment
from .sandbox import SandboxUnavailable
from .totals import reconcile_totals
from .webhooks import EventConflict, accept_event, parse_event, valid_signature


DEFAULT_MONTH = date(2026, 11, 1)
DEFAULT_CUTOFF = date(2026, 12, 9)
WEB = Path(__file__).with_name("web")
LOGGER = logging.getLogger(__name__)
MAX_EVENT_BYTES = 16 * 1024


def database_path():
    return Path(os.environ.get("RECON_DB", "reconciliation.sqlite3")).resolve()


def load_report(month, as_of):
    if month.day != 1 or as_of < month or month == date.max.replace(day=1):
        raise HTTPException(422, "Pick the first day of a reporting month and an evidence date on or after it.")
    end = date(month.year + (month.month == 12), month.month % 12 + 1, 1)
    database = database_path()
    try:
        snapshot = read_snapshot(database.as_uri() + "?mode=ro", month, end, as_of)
    except (sqlite3.Error, JournalUnavailable) as error:
        LOGGER.exception("Could not read the reconciliation database")
        raise HTTPException(503, "The reporting database is unavailable. Import the Track 02 CSVs first.") from error

    if not snapshot.orders:
        raise HTTPException(404, "The imported snapshot has no orders for this month and evidence date.")
    return (
        reconcile_totals(snapshot, month, end, as_of),
        snapshot_exceptions(snapshot, month, end, as_of),
    )


app = FastAPI(title="Payment reconciliation", version="0.2.0")
app.mount("/assets", StaticFiles(directory=WEB), name="assets")


@app.get("/", include_in_schema=False)
def dashboard():
    return FileResponse(WEB / "index.html")


@app.get("/api/report")
def report(month: date = DEFAULT_MONTH, as_of: date = DEFAULT_CUTOFF):
    """Return the totals, their signed components, and ranked exceptions. Amounts are in paise."""
    totals, findings = load_report(month, as_of)
    return {
        "month": month.isoformat(),
        "as_of": as_of.isoformat(),
        "currency": "INR",
        "amount_unit": "paise",
        "totals": asdict(totals),
        "exceptions": [asdict(finding) for finding in findings],
    }


@app.get("/api/exceptions.csv", response_class=Response)
def exceptions_csv(month: date = DEFAULT_MONTH, as_of: date = DEFAULT_CUTOFF):
    """Download the full exceptions CSV for the selected month and evidence date."""
    _, findings = load_report(month, as_of)
    buffer = StringIO(newline="")
    write_exceptions(buffer, findings)
    return Response(
        buffer.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="exceptions.csv"'},
    )


@app.post("/webhooks/payments")
async def payments_webhook(request: Request):
    """Verify and persist a signed Pilgrim gateway event before acknowledging it."""
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > MAX_EVENT_BYTES:
            raise HTTPException(413, "Event body is too large.")
        body.extend(chunk)
    return await run_in_threadpool(
        persist_webhook, bytes(body), request.headers.get("X-Signature"), request.headers.get("X-Event-Id"),
    )


def persist_webhook(payload, signature, event_id):
    secret = os.environ.get("PAYMENT_WEBHOOK_SECRET")
    if not secret:
        raise HTTPException(503, "Webhook secret is not configured.")
    if not valid_signature(secret, payload, signature):
        raise HTTPException(401, "Invalid event signature.")
    try:
        event = parse_event(payload, event_id)
    except (ValueError, ArithmeticError, OverflowError, RecursionError):
        raise HTTPException(422, "Invalid event payload or event ID.") from None
    try:
        url = journal_url()
        if url:
            inserted = accept_postgres_event(url, event, payload)
        else:
            inserted = accept_event(database_path(), event, payload)
    except EventConflict:
        raise HTTPException(409, "Event ID already exists with different content.") from None
    except (sqlite3.Error, JournalUnavailable):
        LOGGER.exception("Could not persist a verified payment event")
        raise HTTPException(503, "Could not persist the event. Retry later.") from None
    return {"status": "accepted" if inserted else "duplicate"}


@app.get("/api/sandbox/razorpay/payment")
def razorpay_sandbox_payment():
    """Fetch the configured INR payment from Razorpay Test Mode."""
    try:
        payment = fetch_test_payment()
    except SandboxUnavailable as error:
        raise HTTPException(503, str(error)) from None
    return JSONResponse(
        {"provider": "razorpay", "mode": "test", **asdict(payment)},
        headers={"Cache-Control": "no-store"},
    )


@app.get("/api/sandbox/authorize-net/payment")
def authorize_net_sandbox_payment():
    """Verify the configured payment against the official Authorize.net sandbox."""
    try:
        payment = fetch_test_transaction()
    except SandboxUnavailable as error:
        raise HTTPException(503, str(error)) from None
    return JSONResponse(
        {"provider": "authorize.net", "mode": "sandbox", **asdict(payment)},
        headers={"Cache-Control": "no-store"},
    )
