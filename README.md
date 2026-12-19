# Payment reconciliation

Import Track 02 monthly files into SQLite, reconcile payments to the bank, and review the results in a FastAPI dashboard. Use Python 3.10 or newer.

Download and unzip Track 02 from the [Pilgrim challenge portal](https://hiring.discoverpilgrim.com/). Run these commands from the repo root, substituting the path to the extracted data folder.

```powershell
py -m reconciliation import "path/to/02-payment-reconciliation/data"
py -m reconciliation export --month 2026-11-01 --as-of 2026-12-09
py -m unittest discover -s tests -v
```

The export writes `output/exceptions.csv`. `--month` selects the store order month in IST. `--as-of` is the inclusive date through which evidence is available, including payouts that arrive after month-end. Set both from the files being reconciled. A second import replaces the current snapshot. Use `--db other-month.sqlite3` before the subcommand to retain separate snapshots.

## Run the dashboard

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn reconciliation.api:app --host 127.0.0.1 --port 8765
```

Open [the dashboard](http://127.0.0.1:8765/) and [API docs](http://127.0.0.1:8765/docs). The service reads `reconciliation.sqlite3` from the working directory, or an alternate database path specified by `RECON_DB`. The dashboard defaults to November's supplied snapshot and 9 December's evidence date. Use the date controls for a different snapshot.

| Route | Response |
| --- | --- |
| `GET /api/report?month=2026-11-01&as_of=2026-12-09` | Cash tie-out, signed breakdowns, and exceptions ranked by amount at stake. JSON amounts are integer paise. |
| `GET /api/exceptions.csv?month=2026-11-01&as_of=2026-12-09` | Full challenge CSV in rupees. The dashboard's issue filters only change the table. |

See [BUILD_LOG.md](BUILD_LOG.md) for rule choices, verification, and remaining challenge work.
