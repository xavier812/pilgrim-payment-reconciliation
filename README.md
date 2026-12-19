# Payment reconciliation

The first milestone imports the Track 02 monthly files into SQLite and generates the review CSV. Python 3.10 or newer is sufficient.

Download and unzip Track 02 from the [Pilgrim challenge portal](https://hiring.discoverpilgrim.com/). Run these commands from the repo root, substituting the path to the extracted data folder.

```powershell
py -m reconciliation import "path/to/02-payment-reconciliation/data"
py -m reconciliation export --month 2026-11-01 --as-of 2026-12-09
py -m unittest discover -s tests -v
```

The export writes `output/exceptions.csv`. `--month` selects the store order month in IST. `--as-of` is the inclusive date through which evidence is available, including payouts that arrive after month-end. Set both from the files being reconciled. A second import replaces the current snapshot. Use `--db other-month.sqlite3` before the subcommand to retain separate snapshots.

See [BUILD_LOG.md](BUILD_LOG.md) for rule choices, verification, and remaining challenge work.
