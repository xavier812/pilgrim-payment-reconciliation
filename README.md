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
| `POST /webhooks/payments` | Authenticate and record a payment or refund event from Pilgrim's replay tool. |

## Replay the supplied webhook events

Set `PAYMENT_WEBHOOK_SECRET` in the same environment as the server before starting it. For a local throwaway session, PowerShell can generate it with `$env:PAYMENT_WEBHOOK_SECRET = [Guid]::NewGuid().ToString('N')`. Keep the production secret in the deployment's environment settings.

Run the replay from a second shell with the same secret in its environment:

```powershell
py "path/to/02-payment-reconciliation/data/webhook_emitter.py" --url http://127.0.0.1:8765/webhooks/payments --secret $env:PAYMENT_WEBHOOK_SECRET
```

The replay intentionally includes one invalid signature and repeats some deliveries. Expect one non-2xx response and zero failures after retries. Re-importing the CSVs leaves the event journal in place. Use a separate DB file for a clean replay. The report at the same evidence date includes authenticated events and keeps bank-confirmed cash tied to the bank statement.

## Authorize.net Sandbox

Use the shared demo merchant published in [Authorize.net's Hello World guide](https://developer.authorize.net/hello_world.html) to run this verification without signing up for a merchant account. The app only calls `getTransactionDetailsRequest` on the [official sandbox host](https://developer.authorize.net/api/reference/index.html#transaction-reporting-get-transaction-details). It never creates a charge through the verification endpoint.

The tested demo transaction is `120095952826`. It was created using the provider's published test card for USD 1.00. Use that ID while it remains available, or run the Hello World sandbox charge example again and use the returned transaction ID.

```powershell
$env:AUTHORIZE_SANDBOX_LOGIN_ID = Read-Host "Authorize.net sandbox login ID"
$demoKey = Read-Host "Authorize.net sandbox transaction key" -AsSecureString
$env:AUTHORIZE_SANDBOX_TRANSACTION_KEY = [System.Net.NetworkCredential]::new("", $demoKey).Password
Remove-Variable demoKey
$env:AUTHORIZE_SANDBOX_TRANSACTION_ID = Read-Host "Authorize.net sandbox transaction ID"
```

Start the server from the same shell and open [the sandbox verification endpoint](http://127.0.0.1:8765/api/sandbox/authorize-net/payment). The response shows the provider's transaction ID, approval and capture status, and exact authorized amount. The result stays outside the INR reconciliation and its bank-confirmed total.

## Optional Razorpay Test Mode

In the [Razorpay Dashboard](https://dashboard.razorpay.com/), switch to Test Mode and use [Test Mode API keys](https://razorpay.com/docs/payments/dashboard/account-settings/api-keys/). Choose a payment from your test account's Payments list. Use a test checkout to create one if the list is empty. The IDs in the Pilgrim pack are fictional, so use a test payment ID from your own dashboard for this check.

Set the credentials in the app server's environment. This example keeps the secret out of the command history:

```powershell
$env:RAZORPAY_KEY_ID = Read-Host "Razorpay Test Mode key ID"
$testSecret = Read-Host "Razorpay Test Mode key secret" -AsSecureString
$env:RAZORPAY_KEY_SECRET = [System.Net.NetworkCredential]::new("", $testSecret).Password
Remove-Variable testSecret
$env:RAZORPAY_TEST_PAYMENT_ID = Read-Host "Razorpay Test Mode payment ID"
```

Start the server from the same shell and open [the sandbox lookup](http://127.0.0.1:8765/api/sandbox/razorpay/payment). The app uses Razorpay's [Fetch a Payment With ID](https://razorpay.com/docs/api/payments/fetch-with-id) endpoint and returns only payment status and reconciliation fields. A captured sandbox payment demonstrates provider connectivity. The result is kept separate from Pilgrim's fictional reporting dataset. No test keys or payment IDs are needed to run the core dashboard.

## Deploy the reviewer app

The PythonAnywhere release bundles the app and a fresh SQLite seed built from the fictional CSVs. It keeps the writable SQLite database and webhook journal in the account's home storage beside the releases. An update reuses the same database. Neither the raw challenge files nor the server configuration is committed to Git.

The live Beginner deployment is [xavierroy812.pythonanywhere.com](https://xavierroy812.pythonanywhere.com/). Its Web tab uses manual Python 3.12 WSGI configuration because the free worker does not support threads. Upload the archive as `~/pilgrim-track02/track02-release.pyz`, place the webhook and Authorize.net settings in a private `settings.json` beside it, and install `deploy/pythonanywhere_wsgi.py` as the site's WSGI file. Use **Reload** in the Web tab after replacing the release. The WSGI adapter and local FastAPI server share the same report, CSV, signature verification and storage logic.

The separate API-based ASGI recipe below is for accounts using PythonAnywhere's ASGI beta.

From the repo root, build a bundle outside the repo, set the three Authorize.net variables above, and generate a deployment-only `PAYMENT_WEBHOOK_SECRET`. The publish script prompts locally for the [PythonAnywhere API token](https://help.pythonanywhere.com/pages/GettingYourAPIToken/) unless `PYTHONANYWHERE_API_TOKEN` is already set.

```powershell
py deploy/build_release.py "path/to/02-payment-reconciliation/data" "../track02-release/app.pyz"
py deploy/publish_pythonanywhere.py YOUR_USERNAME "../track02-release/app.pyz"
py deploy/verify.py https://YOUR_USERNAME.pythonanywhere.com --replay "path/to/02-payment-reconciliation/data/webhook_emitter.py"
py deploy/publish_pythonanywhere.py YOUR_USERNAME --reload-only
py deploy/verify.py https://YOUR_USERNAME.pythonanywhere.com --expect-replayed
```

Use `--region eu` for an EU account and verify the matching `eu.pythonanywhere.com` hostname. The script uses the [PythonAnywhere ASGI API](https://help.pythonanywhere.com/pages/ASGIAPI/) and refuses to overwrite another application on the account's domain. The [Beginner account has one web app with a one-month expiry](https://help.pythonanywhere.com/pages/FreeAccountsFeatures/).

### Replit publishing

For an account with publishing and production database access, build a private ZIP import using `py deploy/build_replit.py "path/to/02-payment-reconciliation/data" "../track02-replit.zip"` from a committed revision. The ZIP contains the normalized fictional SQLite fixture as a project file. The published app uses that fixture for read-only source data and a production Postgres database for the verified event journal. Set the webhook secret and the three Authorize.net settings in deployment secrets. The journal uses Replit's production `DATABASE_URL` or an explicit `RECON_EVENT_DATABASE_URL`. The app rejects webhook delivery when that production connection is unavailable, so the sender can retry.

The checked account shows Free in Billing, but Replit blocked ZIP import with “The Starter plan is unavailable. Choose a paid plan to continue.” [Replit's current Starter documentation](https://docs.replit.com/billing/plans/starter-plan) says that Starter is closed to new builders. This deployment has not been published on Replit.

See [BUILD_LOG.md](BUILD_LOG.md) for rule choices, verification, and remaining challenge work.
