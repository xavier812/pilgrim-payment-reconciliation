# Build log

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
