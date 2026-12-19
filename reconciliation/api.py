from dataclasses import asdict
from datetime import date
from io import StringIO
import logging
import os
from pathlib import Path
import sqlite3

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles

from .csv_export import write_exceptions
from .exceptions import read_snapshot, snapshot_exceptions
from .totals import reconcile_totals


DEFAULT_MONTH = date(2026, 11, 1)
DEFAULT_CUTOFF = date(2026, 12, 9)
WEB = Path(__file__).with_name("web")
LOGGER = logging.getLogger(__name__)


def load_report(month, as_of):
    if month.day != 1 or as_of < month or month == date.max.replace(day=1):
        raise HTTPException(422, "Pick the first day of a reporting month and an evidence date on or after it.")
    end = date(month.year + (month.month == 12), month.month % 12 + 1, 1)
    database = Path(os.environ.get("RECON_DB", "reconciliation.sqlite3")).resolve()
    try:
        snapshot = read_snapshot(database.as_uri() + "?mode=ro", month, end, as_of)
    except sqlite3.Error as error:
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
