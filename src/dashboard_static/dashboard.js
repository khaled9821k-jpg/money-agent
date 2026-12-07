"use strict";

let csrfToken = "";
let sessionToken = sessionStorage.getItem("dashboard_session") || "";
let busy = false;
let outputDirectory = "";
let productionHttpRestricted = false;
let previewSequence = 0;
const byId = (id) => document.getElementById(id);
const money = (amount) => new Intl.NumberFormat("en-US", { style: "currency", currency: "USD" }).format(amount);

function node(tag, className, text) {
  const element = document.createElement(tag);
  if (className) element.className = className;
  if (text !== undefined) element.textContent = text;
  return element;
}

function notice(message, isError = false) {
  const element = byId("notice");
  element.textContent = message;
  element.classList.toggle("error", isError);
  element.hidden = false;
}

function setBusy(value) {
  busy = value;
  document.querySelectorAll("button").forEach((button) => { button.disabled = value; });
  byId("generate").textContent = value ? "Working..." : "＋ Generate New Plan";
}

async function authenticatedFetch(path, options = {}) {
  const headers = new Headers(options.headers || {});
  if (sessionToken) headers.set("X-Dashboard-Session", sessionToken);
  const response = await fetch(path, { ...options, headers });
  if (!response.ok) {
    let detail;
    try { detail = (await response.json()).detail; } catch (error) { detail = null; }
    throw new Error(typeof detail === "string" ? detail : detail ? JSON.stringify(detail) : `Request failed (${response.status})`);
  }
  return response;
}

async function request(path, options = {}) {
  const response = await authenticatedFetch(path, options);
  try { return await response.json(); } catch (error) {
    throw new Error(`Invalid server response (${response.status}); check the server logs.`);
  }
}

function post(path, body = {}) {
  return request(path, {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-CSRF-Token": csrfToken },
    body: JSON.stringify(body),
  });
}

async function perform(operation, successMessage) {
  if (busy) return;
  setBusy(true);
  try {
    const result = await operation();
    notice(typeof successMessage === "function" ? successMessage(result) : successMessage);
  } catch (error) {
    notice(error.message || "The request failed.", true);
  }
  try {
    await refresh();
  } catch (error) {
    notice(`Could not refresh dashboard: ${error.message}`, true);
  } finally {
    setBusy(false);
  }
}

function renderPending(actions) {
  const list = byId("pending-list");
  list.replaceChildren();
  if (!actions.length) {
    list.append(node("div", "empty", "You're all caught up. New actions will appear here for your review."));
    return;
  }
  for (const action of actions) {
    const card = node("article", "action-card");
    const top = node("div", "card-top");
    const info = node("div");
    info.append(
      node("div", "card-plan", `${action.plan_title}  /  ${action.domain}`),
      node("div", "card-title", `Step ${action.step_number}: ${action.action_description}`),
      node("div", "card-meta", `Tool: ${action.tool_name}  ·  Action ID: ${action.action_id}${action.approval_id ? "" : "  ·  Approval request will be recorded with your decision"}`),
    );
    top.append(info, node("div", "cost-pill", `Est. ${money(action.estimated_cost)}`));
    const label = node("span", "input-label", "Tool inputs");
    const planDetails = node("details", "result-details");
    planDetails.append(
      node("summary", "", "Plan details & estimates"),
      node("div", "activity-meta", action.plan_description),
      node("div", "activity-meta", `Plan estimate: ${money(action.plan_estimated_cost)} cost · ${money(action.plan_estimated_revenue)} revenue`),
      node("div", "activity-meta", `Assumptions and risks: ${action.plan_reasoning || "Not provided"}`),
    );
    let input = action.tool_input;
    try { input = JSON.stringify(JSON.parse(input), null, 2); } catch (error) { /* Show the stored input. */ }
    const inputs = node("pre", "", input);
    const destination = node("div", "activity-meta", action.tool_name === "file" ? `File output directory: ${outputDirectory}` : "");
    if (action.tool_name === "http" && productionHttpRestricted) {
      destination.textContent = "Production HTTP actions require HTTPS and an exact host in HTTP_ALLOWED_HOSTS.";
    }
    const costDetails = node("div");
    if (action.cost_justification) {
      costDetails.append(
        node("span", "input-label", "Cost justification"),
        node("pre", "", JSON.stringify(action.cost_justification, null, 2)),
      );
    } else if (action.estimated_cost > 0) {
      costDetails.append(node("div", "activity-meta", "Cost justification was not provided for this existing action. Review carefully."));
    }
    const controls = node("div", "card-actions");
    const approve = node("button", "button button-approve", "Approve & Execute");
    approve.type = "button";
    approve.disabled = busy;
    approve.addEventListener("click", () => {
      const location = action.tool_name === "file" ? `\nFile output directory: ${outputDirectory}` : "";
      const message = `Approve and execute this action?\n\nPlan: ${action.plan_title}\nNiche: ${action.domain}\nStep: ${action.action_description}\nTool: ${action.tool_name}${location}\nEstimated cost: ${money(action.estimated_cost)}\n\nReview the complete tool inputs in the card before confirming.`;
      if (window.confirm(message)) {
        perform(
          () => post(`/api/actions/${encodeURIComponent(action.action_id)}/execute`, { fingerprint: action.fingerprint }),
          "Action executed. Review the audit trail for its status.",
        );
      }
    });
    const reason = node("textarea", "reason");
    reason.placeholder = "Reason for rejection";
    reason.setAttribute("aria-label", `Rejection reason for step ${action.step_number}`);
    reason.maxLength = 2000;
    reason.rows = 1;
    const reject = node("button", "button button-reject", "Reject");
    reject.type = "button";
    reject.disabled = busy;
    reject.addEventListener("click", () => {
      if (!reason.value.trim()) {
        notice("Enter a reason before rejecting this action.", true);
        reason.focus();
        return;
      }
      perform(
        () => post(`/api/actions/${encodeURIComponent(action.action_id)}/reject`, { fingerprint: action.fingerprint, reason: reason.value }),
        "Action rejected. Your reason is recorded in the audit trail.",
      );
    });
    controls.append(approve, reason, reject);
    card.append(top, planDetails, label, inputs, destination, costDetails, controls);
    list.append(card);
  }
}

function renderTransactions(transactions) {
  const list = byId("transactions");
  list.replaceChildren();
  if (!transactions.length) {
    list.append(node("div", "empty", "No recorded transactions yet."));
    return;
  }
  for (const transaction of transactions) {
    const row = node("div", "activity-row");
    const details = node("div");
    details.append(
      node("div", "activity-title", transaction.description || transaction.category),
      node("div", "activity-meta", `${transaction.category} · ${transaction.created_at} · ${transaction.action_id || "No action ID"}`),
    );
    const isCost = transaction.transaction_type === "cost";
    row.append(details, node("div", `amount${isCost ? " cost" : ""}`, `${isCost ? "−" : "+"}${money(transaction.amount)}`));
    list.append(row);
  }
}

function renderHistory(history) {
  const list = byId("history");
  list.replaceChildren();
  if (!history.length) {
    list.append(node("div", "empty", "No action history yet. Your decisions will appear here."));
    return;
  }
  for (const action of history) {
    const status = action.approval_status === "rejected" ? "rejected" : action.status;
    const row = node("div", "activity-row");
    const details = node("div");
    details.append(
      node("div", "activity-title", `Step ${action.step_number}: ${action.description}`),
      node("div", "activity-meta", `${action.plan_title} · ${action.domain} · ${action.tool_name}`),
      node("div", "activity-meta", `${action.executed_at || action.decided_at || "Time unavailable"} · ${action.id}`),
    );
    if (action.error) details.append(node("div", "activity-meta", `Reason / error: ${action.error}`));
    if (status === "executing") details.append(node("div", "activity-meta", "In progress or interrupted. Check the external result before retrying."));
    if (action.result) {
      const resultDetails = node("details", "result-details");
      resultDetails.append(node("summary", "", "Tool result"), node("pre", "", action.result));
      details.append(resultDetails);
    }
    row.append(details, node("span", `badge ${status}`, status));
    list.append(row);
  }
}

async function previewOutput(file) {
  const sequence = ++previewSequence;
  byId("output-preview-title").textContent = file.path;
  byId("output-preview-note").textContent = "Loading preview...";
  byId("output-preview-content").textContent = "";
  byId("output-preview").showModal();
  try {
    const preview = await request(`/api/outputs/preview?path=${encodeURIComponent(file.path)}`);
    if (sequence !== previewSequence) return;
    byId("output-preview-content").textContent = preview.content;
    byId("output-preview-note").textContent = `${preview.encoding === "hex" ? "Binary preview (hex)" : "UTF-8 text preview"}${preview.truncated ? " · First 256 KiB only" : ""}`;
  } catch (error) {
    if (sequence !== previewSequence) return;
    byId("output-preview-note").textContent = `Unable to preview: ${error.message}`;
  }
}

async function downloadOutput(file) {
  try {
    const response = await authenticatedFetch(`/api/outputs/download?path=${encodeURIComponent(file.path)}`);
    const url = URL.createObjectURL(await response.blob());
    const link = node("a");
    link.href = url;
    link.download = file.path.split("/").pop();
    document.body.append(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 60000);
  } catch (error) {
    notice(`Unable to download: ${error.message}`, true);
  }
}

async function refreshOutputs() {
  const list = byId("output-list");
  try {
    const { files } = await request("/api/outputs");
    list.replaceChildren();
    if (!files.length) {
      list.append(node("div", "empty", "No generated files yet. Approved file actions will appear here."));
      return;
    }
    for (const file of files) {
      const row = node("div", "activity-row");
      const details = node("div");
      details.append(node("div", "activity-title", file.path), node("div", "activity-meta", `${file.size.toLocaleString()} bytes`));
      const controls = node("div", "output-controls");
      const preview = node("button", "button button-reject", "Preview");
      preview.type = "button";
      preview.disabled = busy;
      preview.setAttribute("aria-label", `Preview ${file.path}`);
      preview.addEventListener("click", () => previewOutput(file));
      const download = node("button", "button button-approve", "Download");
      download.type = "button";
      download.disabled = busy;
      download.setAttribute("aria-label", `Download ${file.path}`);
      download.addEventListener("click", () => downloadOutput(file));
      controls.append(preview, download);
      row.append(details, controls);
      list.append(row);
    }
  } catch (error) {
    list.replaceChildren(node("div", "empty", `Could not load generated files: ${error.message}`));
  }
}

async function refresh() {
  const state = await request("/api/state");
  outputDirectory = state.output_directory;
  productionHttpRestricted = state.production_http_restricted;
  byId("revenue").textContent = money(state.balance.total_revenue);
  byId("costs").textContent = money(state.balance.total_costs);
  byId("profit").textContent = money(state.balance.net_profit);
  for (const id of ["nav-count", "heading-count", "pending-count"]) byId(id).textContent = state.pending.length;
  renderPending(state.pending);
  renderTransactions(state.transactions);
  renderHistory(state.history);
  await refreshOutputs();
}

byId("refresh-outputs").addEventListener("click", refreshOutputs);
byId("close-preview").addEventListener("click", () => byId("output-preview").close());
byId("output-preview").addEventListener("close", () => { previewSequence += 1; });

byId("generate").addEventListener("click", () => {
  byId("plan-dialog").showModal();
  byId("plan-goal").focus();
});

byId("cancel-plan").addEventListener("click", () => byId("plan-dialog").close());

byId("plan-form").addEventListener("submit", (event) => {
  event.preventDefault();
  const goal = byId("plan-goal").value.trim();
  byId("plan-dialog").close();
  perform(() => post("/api/plans", { goal }), (result) => {
    byId("plan-goal").value = "";
    return `Plan "${result.title}" created with ${result.action_count} actions awaiting review.`;
  });
});

async function start() {
  try {
    csrfToken = (await request("/api/session")).csrf_token;
    byId("auth-overlay").hidden = true;
    byId("shell").inert = false;
    await refresh();
  } catch (error) {
    if (!error.message.includes("Sign in")) {
      byId("login-error").textContent = `Could not connect: ${error.message}`;
      byId("login-error").hidden = false;
    }
  }
}

byId("login-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const errorBox = byId("login-error");
  errorBox.hidden = true;
  const button = byId("login-form").querySelector("button");
  button.disabled = true;
  try {
    const login = await post("/api/login", { code: byId("access-code").value });
    sessionToken = login.session_token;
    sessionStorage.setItem("dashboard_session", sessionToken);
    byId("access-code").value = "";
    csrfToken = (await request("/api/session")).csrf_token;
    byId("auth-overlay").hidden = true;
    byId("shell").inert = false;
    await refresh();
  } catch (error) {
    errorBox.textContent = error.message || "Could not sign in.";
    errorBox.hidden = false;
  } finally {
    button.disabled = false;
  }
});
start();
