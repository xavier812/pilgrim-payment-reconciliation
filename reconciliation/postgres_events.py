"""Store Replit's live event journal separately from the bundled CSV snapshot."""

from dataclasses import astuple
import os

from .webhooks import EVENT_TABLE, EventConflict


class JournalUnavailable(Exception):
    pass


def journal_url():
    url = os.environ.get("RECON_EVENT_DATABASE_URL")
    if os.environ.get("REPLIT_DEPLOYMENT") == "1":
        url = url or os.environ.get("DATABASE_URL")
        if not url:
            raise JournalUnavailable("A persistent production event database is required.")
    return url


def initialize(connection):
    # Serialize only the one-time table creation across cold starts.
    if connection.execute("SELECT to_regclass('payment_events')").fetchone()[0] is None:
        connection.execute("SELECT pg_advisory_xact_lock(901592006)")
        connection.execute(EVENT_TABLE.replace("body BLOB", "body BYTEA"))


def accept_postgres_event(url, event, body):
    import psycopg

    try:
        with psycopg.connect(url, connect_timeout=5) as connection:
            initialize(connection)
            inserted = connection.execute(
                """INSERT INTO payment_events VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                   ON CONFLICT (event_id) DO NOTHING RETURNING event_id""",
                (*astuple(event), body),
            ).fetchone()
            if inserted is None:
                existing = connection.execute(
                    "SELECT body FROM payment_events WHERE event_id = %s", (event.event_id,),
                ).fetchone()
                if existing is None or existing[0] != body:
                    raise EventConflict
        return inserted is not None
    except psycopg.Error as error:
        raise JournalUnavailable("Could not commit the event to PostgreSQL.") from error


def postgres_events(url, as_of):
    import psycopg
    from psycopg.rows import dict_row, tuple_row

    try:
        with psycopg.connect(url, connect_timeout=5, row_factory=tuple_row) as connection:
            initialize(connection)
            with connection.cursor(row_factory=dict_row) as cursor:
                cursor.execute(
                    """SELECT event_id, gateway, kind, status, payment_id, order_id, refund_id, amount,
                              occurred_at, observed_on
                       FROM payment_events WHERE observed_on <= %s
                       ORDER BY (status = 'failed'), occurred_at DESC, event_id DESC""",
                    (as_of,),
                )
                return cursor.fetchall()
    except psycopg.Error as error:
        raise JournalUnavailable("Could not read the event journal from PostgreSQL.") from error
