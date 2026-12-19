# Build log

## Submission snapshot

Finance needs to explain what happened to the money on each order. The app compares store orders, gateway payments and adjustments, courier remittances, and bank credits. It shows where a difference arose and gives the reviewer a ranked file of exceptions to investigate.

```text
Supplied CSVs -> validated SQLite snapshot ------+
                                                 +-> cash tie-out and exception rules
Signed webhook -> durable SQLite event journal --+                 |
                                                                  v
                                                    HTTPS dashboard, JSON and CSV

Authorize.net demo sandbox -> separate read-only payment lookup
```

- **Reviewer app.** [Live dashboard](https://xavierroy812.pythonanywhere.com/), [exceptions download](https://xavierroy812.pythonanywhere.com/api/exceptions.csv) and [sandbox proof](https://xavierroy812.pythonanywhere.com/api/sandbox/authorize-net/payment). The required export is also checked in at `output/exceptions.csv`.
- **Verified November results.** Evidence through 9 December 2026, after replay. The 52 findings accompany INR 5,359,029.56 expected, INR 5,091,837.59 bank-confirmed, INR 185,327.35 in transit and INR 81,864.62 explained, with INR 0.00 remaining. The CSV, dashboard and sandbox lookup were rechecked against the live link before submission.
- **AI tools and corrections.** Codex assisted with implementation, tests, deployment and draft documentation. The first CSV-only approach treated the Razorpay export as if its month lined up with the store. Comparing the timestamps exposed the UTC/IST boundary, and verified replay evidence recovered 22 missing captures. The first PythonAnywhere startup used the executable reported by uWSGI and failed. The private error log identified the mistake, so deployment now uses the matching Python binary and a synchronous WSGI entry point.
- **Remaining limitations.** The live deployment serves one imported report snapshot, with a CLI for replacing it. The settlement aging windows are assumptions where the brief does not give a contract. A webhook-only capture uses provisional zero fees until settlement evidence is available. Coverage was checked using the supplied evidence and tests, with the official answer key unavailable. Next steps would be side-by-side monthly imports and source-row drill-down for exception evidence.
- **Running cost.** The verified setup costs INR 0 per month under the PythonAnywhere Beginner allowance, INR 0 for the supplied replay, and INR 0 for the Authorize.net demo lookup. The free hosting slot expires on 19 January 2027 unless extended in the Web tab.

The milestones below record decisions and results as they stood at each stage.

## Milestone 1 · Monthly import and exceptions export

The finance team needs to follow an order's money from checkout to the bank and find the differences that need action before month-end. This milestone establishes the monthly data and exception rules.

```text
Store, gateways, courier and bank CSVs
                  |
                  v
 Validate and normalize all nine inputs
                  |
                  v
 SQLite snapshot (one replacement transaction)
                  |
                  v
 Compare orders, payment events in the exports, and bank evidence
                  |
                  v
 output/exceptions.csv
```

### Decisions and assumptions

- **Exact money.** Razorpay already uses paise. Convert rupee fields to integer paise on input and format as two decimal places on export. This preserves equality to the paisa across fees, GST, and payout lines.
- **Source ownership.** The store provides what the customer owes. A successful gateway attempt provides evidence of capture. Settlement reports show what should arrive after deductions. The bank confirms cash arrival. Match credits by transfer rail and UTR or remittance reference. Amount-only matching could pair two unrelated transfers of the same size.
- **Replace a snapshot atomically.** Validate the files before opening the write transaction. A repeat import replaces the same dataset, and a rejected insert rolls back the replacement. A read transaction sees one committed snapshot. The CSV is derived and can be rebuilt. It is written to a temporary file before replacing the previous export.
- **Dates and aging.** The bank and payout evidence for the supplied month ends on 9 December. Use a 10-day COD deadline from the brief, a two-day gateway settlement window based on the described payout cadence, and until the following day for a reported payout to appear in the bank feed. Treat the first 5 hours 30 minutes of the store month as incomplete Razorpay CSV coverage when no successful attempt exists. Correlate with webhook evidence in the next milestone. Exclude unknown-order captures outside the selected IST month.
- **Multiple successful payments.** Prefer a capture for the exact order total, then the listed gateway. Break further ties using payment date and ID. Each additional positive successful payment is a duplicate candidate. The identifiers provide a reproducible choice when multiple captures on the same day look alike.
- **Payout differences.** Use payout line net (gross less fees and tax) against bank credits. Compare COD amounts at the order and transfer levels. Review rows represent separate findings and can overlap in money at stake.

### Verification and course corrections

Codex assisted with inspecting the supplied data, implementing the importer and export, and running checks. The initial bank diagnostic did not distinguish missing evidence caused by reporting windows. Comparing store and gateway dates identified the UTC/IST boundary, and the export now treats early Razorpay orders without capture evidence as unresolved coverage. The supplied month imports 13,644 CSV rows and exports 52 findings as of 9 December. Transfer UTR919520984634 is 250.00 INR short and UTR231010945975 has no bank credit in the supplied statement. The organizer's answer key has not been used for verification.

### Remaining work and cost

The database currently holds one CSV snapshot per file. The first pass leaves early Razorpay gaps and adjustment-to-chargeback checks open. Chargeback records are imported, and settlement adjustments already affect net payout math. Add chargeback checks, a tie-out that avoids double-counting overlapping findings, and traceable evidence in the finance UI. Add authenticated and replay-safe webhook ingestion, a real third-party sandbox HTTP integration, deployment, and the demo recording. Update this log after exercising those paths.

The local import/export runs with Python and SQLite and incurs zero API spend. Estimate deployment and sandbox usage once those integrations are chosen.

## Milestone 2 · Chargebacks and money tie-out

- Open and lost disputes expect a payout deduction. Won disputes expect none. Compare the adjustment with the dispute ID within the same gateway. Allow two days for the deduction to appear before reporting it missing. Unexpected, mismatched, and unidentified adjustments surface separately. Records opened after the evidence date do not enter the report.
- Start with prepaid store orders and delivered COD orders, then subtract observed fees, processed refunds, and open or lost chargebacks to get net expected cash. Walk the money from orders to collections, then from gateway obligations and COD orders to payout reports, and finally from payout references to bank credits. Each stage contributes its own signed difference. The total is computed from those differences independently of the list of positive exception amounts.
- The monthly store cohort uses its own dates. The payout and bank stages follow **all supplied payout references dated from the start of that month through the evidence date**, including batches that combine multiple orders. This keeps whole bank transfers intact. Out-of-cohort captures and payout lines appear separately in the bridge. Unmatched bank lines are outside the bank-confirmed total until their reference can be attributed. Negative payout batches without linked bank movement are shown as a separate signed difference.
- Of the disputes known by 9 December, all three required deductions reconcile and the won dispute has no adjustment. The November exception export therefore still has 52 rows. On the supplied snapshot, net expected is INR 5,359,590.90, bank-confirmed is INR 5,091,837.59, in transit is INR 185,327.35 and explained difference is INR 82,425.96, leaving INR 0.00.
- A synthetic regression combines an order shortfall, a payout shortfall, a bank shortfall, and a correctly deducted chargeback in one case. It verifies that each gap is counted once and that the chargeback lowers net expected only once. Separate checks cover missing and unexpected deductions and COD aging.

## Milestone 3 · Reporting API and dashboard

```text
SQLite read transaction
          |
          +-- Cash totals and signed movements
          +-- Chargeback, payment, COD and bank findings
                          |
                          v
             FastAPI JSON and CSV endpoints
                          |
                          v
             Dashboard and full CSV download
```

- The report derives its totals and findings from the same SQLite snapshot on every request. The CLI and HTTP download share a CSV writer. Serving the dashboard and API from one process keeps the reviewer setup small and keeps calculations on the server.
- The dashboard separates the signed cash bridge from the positive amounts at stake. Finance can check the evidence date, search by order or payout reference, and filter by issue type while keeping the full monthly export available.
- Verified all seven Python tests, the JSON totals and CSV bytes against the supplied snapshot, and desktop and mobile layouts in Edge. The browser check exercised issue filters, evidence-date changes, and the CSV download.
- The API serves the supplied fixture locally. The dashboard and API currently cover read-only monthly reporting. Signed webhook replay, an actual third-party sandbox HTTP integration, durable deployment and the recording remain challenge work.

## Milestone 4 · Signed payment and refund events

- Verify the emitter's HMAC over the original bytes before parsing and require the header event ID to match the signed body. Invalid signatures never reach SQLite. Acknowledge only after commit. The signature check uses the Python standard library and a constant-time comparison.
- Keep a durable event journal beside the CSV tables. Repeated deliveries with identical bytes acknowledge the stored event, and reusing an accepted ID for different bytes returns a conflict. A retry after an uncertain commit can resend the same event safely. Re-importing a snapshot leaves the journal intact.
- Reduce the journal by gateway and payment or refund ID. A capture or processed refund wins over failure for the same attempt or refund, and event time makes evidence cutoffs and ordering deterministic. The supplied format has no reversal event. When a successful CSV already exists it provides the canonical values; a successful event fills a gap or supersedes a failed CSV record. Use settlement fee and tax for webhook-only captures where those amounts are known. Without a fee source, the estimate uses zero until the payout arrives.
- Ran Pilgrim's emitter twice with seeds 7 and 19 against the local endpoint. Each run delivered 3,740 requests, got 3,739 successful responses and one expected signature rejection, with zero retry failures. The 7,238 retained sender IDs reduce to 3,619 payment and refund entities. The reducer recovered 22 captured Razorpay payments absent from the UTC CSV and associated their payout lines with the source payments.
- The committed exception export is identical after replay. In the supplied November report, net expected becomes INR 5,359,029.56 after adding fee evidence for the recovered captures. Bank-confirmed stays INR 5,091,837.59 and the residual remains zero.

## Milestone 5 · Razorpay Test Mode lookup

- Added a server-side read-only lookup for one configured Razorpay test payment. It calls the official Payments API over HTTPS with test credentials from the server environment. The endpoint returns a small set of fields needed for payment verification. It has no arbitrary merchant payment lookup or write actions.
- The real sandbox and the fictional Pilgrim snapshot have separate identities. A Razorpay test response demonstrates payment evidence and provider connectivity. It does not establish a settlement or change the challenge's bank-confirmed total.
- Tested the outbound request contract, timeout configuration, field allowlist, and rejection of Live Mode credentials without making a request. An authenticated real lookup still requires a Razorpay Test Mode account, credentials, and a test payment. Cost so far remains zero API spend on the local replay.

## Milestone 6 · Verified payment in Authorize.net Sandbox

- Razorpay onboarding asked for PAN verification. Authorize.net's official Hello World merchant let us create a sample payment without merchant onboarding. Used the developer guide's public demo credentials as runtime configuration and sent the documented test-card charge only to `apitest.authorize.net`.
- Created sandbox transaction `120095952826` for USD 1.00. The app's read-only lookup called `getTransactionDetailsRequest` for that exact ID and confirmed the provider reported it approved and captured pending settlement. The lookup returns payment evidence without importing a foreign-currency demo payment into the fictional INR data.
- Kept the checkout action outside the app. The app's endpoint can fetch just the one configured transaction, returns only reconciliation fields, and distinguishes capture from settlement. No API credentials are tracked in Git.

## Milestone 7 · Deployment and remote verification

- Pushed the complete commit history to the dedicated private GitHub repository. Reviewer sharing can be arranged there before submission. The repository contains the required exceptions output. The release seed is generated locally from the supplied fictional data and is excluded from Git.
- Prepared a PythonAnywhere release that separates code versions from its writable SQLite database. A restart or code release reuses payment state and the webhook journal. Set deployment secrets in server-side configuration. Authorize.net uses a proxy-aware HTTPS request because the free host routes outbound traffic through an allowlisted proxy. Redirects are disabled for requests carrying provider credentials.
- Added a deployment check for the dashboard assets, byte-for-byte CSV, confirmed Authorize.net capture, the full supplied webhook replay, and the post-replay fee evidence and bank tie-out. The managed deployment needs a signed-in PythonAnywhere account and API token.

## Milestone 8 · Replit eligibility and persistent journal

- Checked the signed-in Replit account before publishing. It shows Free with no payment method, and the ZIP import was rejected because Starter was unavailable. No paid plan was selected. The Replit bundle is available for an account with publishing and production database access.
- Treat the SQLite data in the Replit release as a fixed reconciliation snapshot and use Postgres for accepted events, with idempotency enforced by the primary key. A published Replit process requires the production journal connection before accepting webhook events. Local operation and the PythonAnywhere layout retain the original SQLite journal.
- Exercised the Replit storage path over a local PostgreSQL-protocol connection backed by an on-disk database. A fresh Python process recovered the webhook-only capture, an identical redelivery was idempotent, and reusing the ID with a different body was rejected. Removing the database connection in Replit mode also failed closed. This tests the adapter across application processes; the Replit-hosted restart test is still pending.
- Verified the dashboard and the required CSV download over the public Cloudflare preview and confirmed the recorded Authorize.net test transaction through its API. Pilgrim's complete replay over that public URL returned 3,739 successes, one expected signature rejection and zero unrecovered requests. The CSV stayed unchanged and the reported bank receipts and zero residual were verified after replay. The preview depends on the local process and is separate from a Replit deployment.

## Milestone 9 · PythonAnywhere reload verification

- Added a reload operation scoped to the known Track 02 site and a verifier that checks for replayed evidence without resending any events. This distinguishes a durable journal from one that only appears populated because the test just replayed it.
- Built the current release, copied the replayed SQLite database using SQLite's backup API, and successfully ran two independent local app processes against it. Each retained the recovered Razorpay fee evidence, the exact exceptions CSV, the Authorize.net lookup, and the zero cash residual. PythonAnywhere deployment and its separate live reload test await authenticated account access.

## Milestone 10 · PythonAnywhere Beginner hosting

- Created the free Python 3.12 web slot and deployed the app through manual WSGI configuration. The initial startup failed because uWSGI exposed its own executable in `sys.executable`. Used the matching versioned Python binary for the virtual environment and a synchronous entry point because PythonAnywhere's WSGI workers do not support threads.
- The WSGI and ASGI entry points share the reconciliation and webhook persistence functions. The release seeds SQLite once and leaves the existing database in the user's persistent home directory across code uploads or worker reloads. The HTTPS app is at https://xavierroy812.pythonanywhere.com/ and the free slot shows a 19 January 2027 expiry unless extended.
- Verified the live dashboard in a browser at desktop and mobile sizes, including issue filters, evidence-date changes, and a CSV download identical to the committed file. The sandbox lookup confirmed Authorize.net transaction `120095952826`.
- Used Pilgrim's seed-7 delivery plan and unmodified signing and send function with 12 concurrent requests to reduce network wait. All 3,739 valid deliveries were acknowledged. The forged request returned HTTP 401, and no deliveries needed retry. The resulting report kept bank-confirmed INR 5,091,837.59 and a zero residual.
- Reloaded the hosted web worker without resending the journal. The report still included the recovered Razorpay fee evidence, and subsequent redeliveries of the first, middle, and last recorded events all returned `duplicate`. The dashboard, exact CSV and sandbox lookup also passed after the reload.

## Milestone 11 · Exception evidence

- Added read-only evidence for short bank credits, missing bank credits, and overdue COD remittances. The drawer shows the actual transfer or order reference, amounts, cutoff, relevant source files, and a suggested follow-up. Missing records are displayed as unavailable through the cutoff rather than as zero-valued transactions.
- The bank evidence comes from the same matched credits and payout batches used in the cash tie-out. COD evidence shows delivery and the ten-day due date. Evidence is attached to the report JSON and leaves Pilgrim's five-column export intact.
- After deploying and reloading on PythonAnywhere, checked the drawer data for the INR 250.00 Cashfree shortfall, the missing transfer, and all ten overdue COD orders. The live CSV matched the committed file byte for byte, replay evidence was retained, and the cash residual remained INR 0.00.
