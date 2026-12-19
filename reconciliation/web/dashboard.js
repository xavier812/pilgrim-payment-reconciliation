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

function detailRows(id, entries) {
  const list = get(id);
  list.replaceChildren();
  for (const [label, value] of entries) {
    const row = document.createElement("div");
    const term = document.createElement("dt");
    const amount = document.createElement("dd");
    row.className = "breakdown-row";
    term.textContent = label;
    amount.textContent = value;
    row.append(term, amount);
    list.append(row);
  }
}

function breakdown(id, entries, emptyLabel) {
  detailRows(id, entries.length ? entries.map(([label, value]) => [label, money(value)]) : [[emptyLabel, money(0)]]);
}

function openEvidence(issue) {
  const evidence = issue.evidence;
  const dateLabel = value => formatDate.format(new Date(value));
  get("drawer-title").textContent = readableIssue(issue.issue_type);
  get("drawer-period").textContent = `Evidence through ${dateLabel(evidence.as_of)} IST`;
  detailRows("drawer-money", [
    [evidence.expected_label, money(evidence.expected_paise)],
    [evidence.observed_label, evidence.observed_paise === null ? "No matching record" : money(evidence.observed_paise)],
    ["Amount at stake", money(issue.paise)],
  ]);
  detailRows("drawer-facts", [["Reference", evidence.reference], ...evidence.facts]);
  const sources = get("drawer-sources");
  sources.replaceChildren();
  for (const source of evidence.sources) {
    const item = document.createElement("li");
    const file = document.createElement("code");
    file.textContent = source.file;
    item.append(file, document.createTextNode(source.detail));
    sources.append(item);
  }
  get("drawer-next").textContent = evidence.next_step;
  get("evidence-drawer").showModal();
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
    if (issue.evidence) {
      const button = document.createElement("button");
      button.type = "button";
      button.className = "secondary evidence-button";
      button.textContent = "View evidence";
      button.setAttribute("aria-haspopup", "dialog");
      button.addEventListener("click", () => openEvidence(issue));
      row.lastElementChild.append(button);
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
