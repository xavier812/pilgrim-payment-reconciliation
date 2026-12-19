"""Synchronous HTTP entry point for PythonAnywhere's single-worker WSGI plan."""

from datetime import date
from http import HTTPStatus
from urllib.parse import parse_qs

from fastapi import HTTPException
from fastapi.responses import JSONResponse, Response

from .api import (
    DEFAULT_CUTOFF, DEFAULT_MONTH, MAX_EVENT_BYTES, WEB, authorize_net_sandbox_payment,
    exceptions_csv, persist_webhook, razorpay_sandbox_payment, report,
)


ASSETS = {
    "/": ("index.html", "text/html"),
    "/assets/dashboard.css": ("dashboard.css", "text/css"),
    "/assets/dashboard.js": ("dashboard.js", "text/javascript"),
}


def period(query):
    fields = parse_qs(query, keep_blank_values=True)
    try:
        month = date.fromisoformat(fields["month"][-1]) if "month" in fields else DEFAULT_MONTH
        cutoff = date.fromisoformat(fields["as_of"][-1]) if "as_of" in fields else DEFAULT_CUTOFF
    except ValueError:
        raise HTTPException(422, "Use ISO dates for month and evidence date.") from None
    return month, cutoff


def serve(environ):
    method = environ["REQUEST_METHOD"]
    path = environ.get("PATH_INFO", "")
    if path == "/webhooks/payments":
        if method != "POST":
            raise HTTPException(405, "Use POST for payment webhooks.", headers={"Allow": "POST"})
        try:
            length = int(environ.get("CONTENT_LENGTH") or 0)
        except ValueError:
            raise HTTPException(400, "Invalid content length.") from None
        if not 0 <= length <= MAX_EVENT_BYTES:
            raise HTTPException(413, "Event body is too large.")
        return JSONResponse(persist_webhook(
            environ["wsgi.input"].read(length),
            environ.get("HTTP_X_SIGNATURE"), environ.get("HTTP_X_EVENT_ID"),
        ))
    if method not in ("GET", "HEAD"):
        raise HTTPException(405, "Use GET for reports and assets.", headers={"Allow": "GET, HEAD"})
    if path in ASSETS:
        name, content_type = ASSETS[path]
        return Response((WEB / name).read_bytes(), media_type=content_type)
    if path == "/api/report":
        return JSONResponse(report(*period(environ.get("QUERY_STRING", ""))))
    if path == "/api/exceptions.csv":
        return exceptions_csv(*period(environ.get("QUERY_STRING", "")))
    if path == "/api/sandbox/authorize-net/payment":
        return authorize_net_sandbox_payment()
    if path == "/api/sandbox/razorpay/payment":
        return razorpay_sandbox_payment()
    raise HTTPException(404, "Not found.")


def application(environ, start_response):
    try:
        response = serve(environ)
    except HTTPException as error:
        response = JSONResponse({"detail": error.detail}, status_code=error.status_code, headers=error.headers)
    status = HTTPStatus(response.status_code)
    start_response(f"{status.value} {status.phrase}", list(response.headers.items()))
    return [] if environ["REQUEST_METHOD"] == "HEAD" else [response.body]
