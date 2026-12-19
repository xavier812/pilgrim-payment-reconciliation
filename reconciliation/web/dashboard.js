const get = id => document.getElementById(id);
const formatMoney = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR" });
const formatDate = new Intl.DateTimeFormat("en-IN", {
  dateStyle: "medium", timeZone: "UTC",
});
const formatMonth = new Intl.DateTimeFormat("en-IN", {
  month: "long", year: "numeric", timeZone: "UTC",
});
const money = paise => formatMoney.format(paise / 100);
const readableIssue = value => value.toLowerCase().replaceAll("_", " ").replace(/^./, c => c.toUpperCase());
let findings = [];

function breakdown(id, entries, emptyLabel) {
  const list = get(id);
  list.replaceChildren();
  if (entries.length === 0) entries = [[emptyLabel, 0]];
  for (const [label, value] of entries) {
    const row = document.createElement("div");
    const term = document.createElement("dt");
    const amount = document.createElement("dd");
    row.className = "breakdown-row";
    term.textContent = label;
    amount.textContent = money(value);
    row.append(term, amount);
    list.append(row);
  }
}

function showIssues() {
  const type = get("issue-type").value;
  const query = get("search").value.trim().toLowerCase();
  const matching = findings.filter(issue => (
    (!type || issue.issue_type === type) && [issue.order_id, issue.payment_id, issue.explanation]
      .some(text => text.toLowerCase().includes(query))
  ));
  const body = get("issues");
  body.replaceChildren();
  get("count").textContent = matching.length === findings.length
    ? findings.length.toString() : `${matching.length} of ${findings.length}`;
  get("empty-issues").hidden = matching.length !== 0;
  for (const issue of matching) {
    const row = document.createElement("tr");
    const cells = [
      [readableIssue(issue.issue_type), ""],
      [issue.order_id || "–", "ref"],
      [issue.payment_id || "–", "ref"],
      [money(issue.paise), "money"],
      [issue.explanation, ""],
    ];
    for (const [value, className] of cells) {
      const cell = document.createElement("td");
      cell.textContent = value;
      cell.className = className;
      row.append(cell);
    }
    body.append(row);
  }
}

function showReport(report, params) {
  const totals = report.totals;
  get("period").textContent = `${formatMonth.format(new Date(report.month))} · Evidence through ${formatDate.format(new Date(report.as_of))} IST`;
  get("expected").textContent = money(totals.expected);
  get("received").textContent = money(totals.received);
  get("in-transit").textContent = money(totals.in_transit);
  get("explained").textContent = money(totals.explained);
  get("balance").textContent = totals.difference === 0
    ? "Balances to ₹0.00" : `${money(totals.difference)} unaccounted`;
  get("balance").dataset.unbalanced = String(totals.difference !== 0);
  breakdown("expected-breakdown", [
    ["Gross order value", totals.gross_expected],
    ["Gateway fees and GST", -totals.fees_and_tax],
    ["Processed refunds", -totals.processed_refunds],
    ["Open and lost chargebacks", -totals.chargebacks],
  ]);
  breakdown("transit-breakdown", Object.entries(totals.transit_breakdown), "No cash in transit");
  breakdown("exception-breakdown", Object.entries(totals.exception_breakdown), "No differences");

  findings = report.exceptions;
  const select = get("issue-type");
  select.replaceChildren(new Option("All types", ""));
  for (const issueType of [...new Set(findings.map(issue => issue.issue_type))].sort()) {
    select.add(new Option(readableIssue(issueType), issueType));
  }
  get("search").value = "";
  showIssues();
  get("download").href = `/api/exceptions.csv?${params}`;
  get("download").hidden = false;
  get("report").hidden = false;
}

async function loadReport(event) {
  event?.preventDefault();
  const button = get("run");
  if (button.disabled || !get("period-form").reportValidity()) return;
  button.disabled = true;
  get("report").hidden = true;
  get("download").hidden = true;
  get("notice").textContent = "Loading report…";
  const params = new URLSearchParams({
    month: `${get("month").value}-01`,
    as_of: get("cutoff").value,
  });
  try {
    const response = await fetch(`/api/report?${params}`);
    if (!response.ok) {
      const problem = await response.json();
      throw new Error(typeof problem.detail === "string" ? problem.detail : "Check the month and evidence date.");
    }
    showReport(await response.json(), params);
    get("notice").textContent = "";
  } catch (error) {
    get("notice").textContent = error instanceof Error ? error.message : "Could not load the report.";
  } finally {
    button.disabled = false;
  }
}

get("period-form").addEventListener("submit", loadReport);
get("issue-type").addEventListener("change", showIssues);
get("search").addEventListener("input", showIssues);
loadReport();
