/* ---------- Aeric: 6a PO Intake & Validation ---------- */

let intakeSamples = [];
let intakeResult = null;
let intakeFile = null;
let intakeSourceLabel = "manual entry";
let intakeTimer = null;
let intakeValidateSeq = 0;
let activeInboxItemId = null;
let inboxItems = [];
let inboxPollTimer = null;

// Scoped layout fixes kept in aeric/ (shared styles.css is locked): honour [hidden] on the empty state
// and stop the wide line-item table from pushing the panel past the viewport.
(function injectIntakeStyles() {
  const style = document.createElement("style");
  style.textContent = `
    .intake-empty[hidden], #intake-workspace[hidden], #intake-confidence-bar[hidden], #pa-setup-modal[hidden] { display: none !important; }
    .intake-grid > *, .intake-panel, #intake-workspace { min-width: 0; max-width: 100%; }
    .intake-table { display: block; max-width: 100%; overflow-x: auto; }
    .intake-fields { min-width: 0; }
    .intake-fields input, .intake-fields select { min-width: 0; max-width: 100%; }
    #intake-fields .f-group label { display: flex; align-items: center; gap: .25rem; }
    .intake-table input[name="sku"] { min-width: 130px; }
    .intake-table input[name="description"] { min-width: 210px; }
    [data-theme="dark"] .modal-box, [data-theme="dark"] .intake-panel { color-scheme: dark; }
    [data-theme="dark"] .email-fields textarea, [data-theme="dark"] .email-fields input,
    [data-theme="dark"] .intake-text-label textarea { background: transparent; color: inherit; color-scheme: dark; }
    @media (max-width: 1120px) { .intake-grid { grid-template-columns: minmax(0, 1fr); } }
    .nav-search-trigger { position: relative; }
    #nav-search-input { flex: 1; min-width: 0; background: transparent !important; border: 0 !important; padding: .15rem 0 !important; box-shadow: none !important; color: var(--text); outline: none; }
    .nav-search-results[hidden] { display: none !important; }
    .nav-search-results { position: absolute; top: calc(100% + 6px); left: 0; min-width: 100%; width: max(100%, 340px); background: var(--surface); border: 1px solid var(--line); border-radius: var(--radius); box-shadow: 0 12px 32px rgba(0,0,0,.28); padding: .35rem; display: grid; gap: .15rem; max-height: 320px; overflow-y: auto; z-index: 60; }
    .nav-search-item { width: 100%; display: flex; justify-content: space-between; align-items: center; gap: .75rem; padding: .5rem .65rem; border: 0; border-radius: 5px; background: transparent; color: var(--text); font: inherit; font-size: .8rem; text-align: left; cursor: pointer; }
    .nav-search-item:hover, .nav-search-item.active { background: var(--accent-soft); color: var(--accent); }
    .nav-search-group { font-size: .66rem; text-transform: uppercase; letter-spacing: .08em; color: var(--muted); white-space: nowrap; }

    /* Scoped Aeric 6a Power Automate Email Inbox (.pa-*) & Confidence UI (.conf-*) */
    #ord-intake .pa-panel {
      background: var(--surface);
      border: 1px solid var(--line);
      border-radius: var(--radius);
      padding: 1rem 1.2rem;
      margin-bottom: 1.2rem;
      display: grid;
      gap: .8rem;
    }
    #ord-intake .pa-head {
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      justify-content: space-between;
      gap: .75rem;
    }
    #ord-intake .pa-title-wrap { display: flex; flex-wrap: wrap; align-items: center; gap: .55rem; }
    #ord-intake .pa-title-wrap h3 { font-size: .95rem; font-weight: 700; margin: 0; color: var(--text); }
    #ord-intake .pa-tag {
      font-size: .66rem;
      font-weight: 700;
      text-transform: uppercase;
      letter-spacing: .09em;
      color: var(--accent);
      background: var(--accent-soft);
      border: 1px solid var(--accent-border);
      border-radius: 999px;
      padding: .14rem .55rem;
      white-space: nowrap;
    }
    #ord-intake .pa-controls { display: flex; flex-wrap: wrap; align-items: center; gap: .5rem; }
    #ord-intake .pa-sim-group { display: inline-flex; flex-wrap: wrap; align-items: center; gap: .4rem; }
    #ord-intake #pa-sim-select {
      font: inherit;
      font-size: .76rem;
      padding: .34rem .55rem;
      border-radius: var(--radius);
      border: 1px solid var(--line);
      background: var(--surface-2);
      color: var(--text);
      max-width: 240px;
    }
    #ord-intake .pa-list { display: grid; gap: .45rem; max-height: 240px; overflow-y: auto; }
    #ord-intake .pa-empty {
      border: 1px dashed var(--line);
      background: var(--surface-2);
      border-radius: var(--radius);
      padding: .85rem 1rem;
      font-size: .8rem;
      color: var(--muted);
    }
    #ord-intake .pa-row {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: .85rem;
      background: var(--surface-2);
      border: 1px solid var(--line);
      border-radius: var(--radius);
      padding: .6rem .8rem;
      transition: border-color .15s, background .15s;
    }
    #ord-intake .pa-row:hover { border-color: var(--accent-border); }
    #ord-intake .pa-row.active { border-color: var(--accent); background: var(--accent-soft); }
    #ord-intake .pa-row-main { min-width: 0; display: grid; gap: .18rem; flex: 1; }
    #ord-intake .pa-row-subject { font-size: .84rem; font-weight: 600; color: var(--text); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
    #ord-intake .pa-row-meta { display: flex; flex-wrap: wrap; align-items: center; gap: .4rem .6rem; font-size: .74rem; color: var(--muted); }
    #ord-intake .pa-att {
      font-size: .66rem;
      font-weight: 600;
      padding: .08rem .4rem;
      border-radius: var(--radius);
      background: var(--surface);
      border: 1px solid var(--line);
      color: var(--text);
    }
    #ord-intake .pa-row-actions { display: flex; flex-wrap: wrap; align-items: center; gap: .45rem; flex-shrink: 0; }
    #ord-intake .pa-status-pill {
      font-size: .66rem;
      font-weight: 700;
      text-transform: uppercase;
      letter-spacing: .06em;
      padding: .14rem .48rem;
      border-radius: 999px;
      border: 1px solid var(--line);
      white-space: nowrap;
    }
    #ord-intake .pa-status-pill.pending_review { color: var(--warn); background: var(--warn-bg); border-color: var(--warn-border); }
    #ord-intake .pa-status-pill.queued { color: var(--ok); background: var(--ok-bg); border-color: var(--ok-border); }

    #ord-intake .conf-bar-wrap {
      background: var(--surface-2);
      border: 1px solid var(--line);
      border-radius: var(--radius);
      padding: .7rem .9rem;
      display: grid;
      gap: .45rem;
    }
    #ord-intake .conf-bar-head {
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      justify-content: space-between;
      gap: .5rem;
    }
    #ord-intake .conf-bar-left { display: flex; flex-wrap: wrap; align-items: center; gap: .55rem; }
    #ord-intake .conf-label { font-size: .72rem; font-weight: 600; text-transform: uppercase; letter-spacing: .08em; color: var(--muted); }
    #ord-intake .conf-score { font-size: .95rem; font-weight: 700; color: var(--text); }
    #ord-intake .conf-breakdown { font-size: .74rem; color: var(--muted); }
    #ord-intake .conf-track { height: 6px; border-radius: 999px; background: var(--line); overflow: hidden; }
    #ord-intake .conf-fill { height: 100%; border-radius: 999px; transition: width .22s ease; }
    #ord-intake .conf-fill.high { background: var(--ok); }
    #ord-intake .conf-fill.medium { background: var(--warn); }
    #ord-intake .conf-fill.low { background: var(--bad); }

    #ord-intake .conf-pill {
      font-size: .68rem;
      font-weight: 700;
      text-transform: uppercase;
      letter-spacing: .06em;
      padding: .14rem .5rem;
      border-radius: 999px;
      border: 1px solid var(--line);
      white-space: nowrap;
    }
    #ord-intake .conf-tag {
      margin-left: auto;
      font-size: .64rem;
      font-weight: 700;
      padding: .08rem .38rem;
      border-radius: 999px;
      border: 1px solid var(--line);
      letter-spacing: .03em;
      text-transform: none;
      white-space: nowrap;
    }
    #ord-intake .conf-pill.high, #ord-intake .conf-tag.high { color: var(--ok); background: var(--ok-bg); border-color: var(--ok-border); }
    #ord-intake .conf-pill.medium, #ord-intake .conf-tag.medium { color: var(--warn); background: var(--warn-bg); border-color: var(--warn-border); }
    #ord-intake .conf-pill.low, #ord-intake .conf-tag.low { color: var(--bad); background: var(--bad-bg); border-color: var(--bad-border); }

    #pa-setup-modal .pa-setup-grid { display: grid; gap: .85rem; }
    #pa-setup-modal .pa-block { display: grid; gap: .35rem; }
    #pa-setup-modal .pa-block-head { display: flex; align-items: center; justify-content: space-between; gap: .5rem; }
    #pa-setup-modal .pa-block-label { font-size: .72rem; font-weight: 600; text-transform: uppercase; letter-spacing: .07em; color: var(--muted); }
    #pa-setup-modal .pa-code {
      background: var(--bg);
      border: 1px solid var(--line);
      border-radius: var(--radius);
      padding: .65rem .75rem;
      font-family: ui-monospace, SFMono-Regular, Consolas, monospace;
      font-size: .74rem;
      line-height: 1.45;
      white-space: pre-wrap;
      word-break: break-word;
      user-select: text;
      -webkit-user-select: text;
      color: var(--text);
    }
    #pa-setup-modal .pa-steps {
      padding-left: 1.2rem;
      display: grid;
      gap: .35rem;
      font-size: .82rem;
      color: var(--muted);
    }
    #pa-setup-modal .pa-steps strong { color: var(--text); }

    @media (max-width: 720px) {
      #ord-intake .pa-row { flex-direction: column; align-items: flex-start; }
      #ord-intake .pa-row-actions { width: 100%; justify-content: flex-start; }
      #ord-intake #pa-sim-select { max-width: 100%; }
    }
  `;
  document.head.appendChild(style);

  // No favicon is shipped, so stop the browser asking for /favicon.ico (404 in the console).
  if (!document.querySelector('link[rel~="icon"]')) {
    const icon = document.createElement("link");
    icon.rel = "icon";
    icon.href = "data:,";
    document.head.appendChild(icon);
  }

  // Browsers warn when a form control has neither id nor name; give any unnamed intake control a name.
  const nameControls = () => {
    document.querySelectorAll("#intake-workspace, #po-email-modal, #intake-empty, [data-section='ord-intake']")
      .forEach((root) => root.querySelectorAll("input, textarea, select").forEach((el, i) => {
        if (!el.id && !el.name) el.name = el.getAttribute("aria-label")?.toLowerCase().replace(/\W+/g, "-") || `po-field-${i}`;
      }));
  };
  document.addEventListener("DOMContentLoaded", () => {
    nameControls();
    if (typeof wireIntakeEvents === "function") wireIntakeEvents();
  });
  window.addEventListener("load", nameControls);
})();

const INTAKE_FIELDS = ["po_number", "buyer", "buyer_email", "port", "order_date", "delivery_date", "currency"];

function collectIntakePayload() {
  const po = {};
  INTAKE_FIELDS.forEach((key) => {
    const el = $(`[data-po-field="${key}"]`);
    const v = el ? el.value.trim() : "";
    po[key] = v ? (key === "currency" ? v.toUpperCase() : v) : null;
  });
  po.lines = $$("#intake-line-rows tr[data-line-idx]").map((tr) => {
    const qRaw = $('[name="quantity"]', tr).value.trim();
    const pRaw = $('[name="unit_price"]', tr).value.trim();
    return {
      sku: $('[name="sku"]', tr).value.trim().toUpperCase() || null,
      description: $('[name="description"]', tr).value.trim() || null,
      quantity: qRaw === "" ? null : Number(qRaw),
      unit_price: pRaw === "" ? null : Number(pRaw),
    };
  });
  return po;
}

function matchBadgeLabel(m) {
  if (!m) return "";
  const pct = m.confidence ? ` ${Math.round(m.confidence * 100)}%` : "";
  if (m.status === "exact") return `Exact match · 100%`;
  if (m.status === "typo") return `1-char typo${pct}`;
  if (m.status === "near") return `Near match${pct}`;
  if (m.status === "missing") return "Missing SKU";
  return "Unknown SKU";
}

function renderConfidenceBar(conf) {
  const bar = $("#intake-confidence-bar");
  if (!bar) return;
  if (!conf) {
    bar.hidden = true;
    bar.innerHTML = "";
    return;
  }
  const pct = Math.max(0, Math.min(100, Math.round((conf.overall ?? 0) * 100)));
  const tier = conf.tier || (pct >= 85 ? "high" : pct >= 60 ? "medium" : "low");
  const tierLabel = tier === "high" ? "High Confidence" : tier === "medium" ? "Medium Confidence" : "Low Confidence";
  bar.hidden = false;
  bar.innerHTML = `
    <div class="conf-bar-head">
      <div class="conf-bar-left">
        <span class="conf-label">Extraction Confidence</span>
        <span class="conf-score">${pct}%</span>
        <span class="conf-pill ${esc(tier)}">${esc(tierLabel)}</span>
      </div>
      <span class="conf-breakdown">${esc(conf.breakdown || "")}</span>
    </div>
    <div class="conf-track" role="progressbar" aria-valuenow="${pct}" aria-valuemin="0" aria-valuemax="100" aria-label="Overall PO extraction confidence">
      <div class="conf-fill ${esc(tier)}" style="width:${pct}%"></div>
    </div>
  `;
}

function renderInboxRows() {
  const list = $("#pa-inbox-list");
  if (!list) return;
  if (!inboxItems.length) {
    list.innerHTML = `<div class="pa-empty">No captured emails yet. Connect Microsoft Power Automate or click <strong>+ Simulate Email</strong> to test live auto-extraction.</div>`;
    return;
  }
  list.innerHTML = inboxItems
    .map((item) => {
      const pct = Math.round((item.confidence?.overall ?? 0) * 100);
      const tier = item.confidence?.tier || (pct >= 85 ? "high" : pct >= 60 ? "medium" : "low");
      const timeStr = item.received_at ? new Date(item.received_at).toLocaleString([], { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" }) : "";
      const statusLabel = item.status === "queued" ? `Queued${item.linked_order_id ? ` · ${item.linked_order_id}` : ""}` : "Pending Review";
      const activeCls = activeInboxItemId === item.id ? " active" : "";
      return `<div class="pa-row${activeCls}" data-inbox-row="${esc(item.id)}">
        <div class="pa-row-main">
          <div class="pa-row-subject">${esc(item.subject || "(No subject)")}</div>
          <div class="pa-row-meta">
            <span>${esc(item.sender || "unknown")}</span>
            ${timeStr ? `<span>· ${esc(timeStr)}</span>` : ""}
            ${item.po_number ? `<span>· PO ${esc(item.po_number)}</span>` : ""}
            ${item.attachment_name ? `<span class="pa-att">${esc(item.attachment_name)}</span>` : ""}
            ${item.received_source === "simulated" ? `<span class="pa-att">Simulated</span>` : ""}
          </div>
        </div>
        <div class="pa-row-actions">
          <span class="conf-pill ${esc(tier)}" title="${esc(item.confidence?.breakdown || "")}">${pct}% ${esc(tier)}</span>
          <span class="pa-status-pill ${esc(item.status)}">${esc(statusLabel)}</span>
          <button type="button" class="btn btn-outline btn-sm" data-open-inbox="${esc(item.id)}">Open in Editor</button>
          <button type="button" class="icon-btn link" data-delete-inbox="${esc(item.id)}" title="Dismiss email" aria-label="Dismiss email ${esc(item.subject || item.id)}">✕</button>
        </div>
      </div>`;
    })
    .join("");
}

function getPaJsonTemplate() {
  return JSON.stringify(
    {
      from: "@{triggerOutputs()?['body/from']}",
      subject: "@{triggerOutputs()?['body/subject']}",
      body: "@{triggerOutputs()?['body/body']}",
      received_at: "@{triggerOutputs()?['body/receivedDateTime']}",
      message_id: "@{triggerOutputs()?['body/id']}",
      attachments: [
        {
          name: "@{items('Apply_to_each')?['name']}",
          content_type: "@{items('Apply_to_each')?['contentType']}",
          content_bytes: "@{outputs('Get_Attachment_(V2)')?['body/contentBytes']}",
        },
      ],
    },
    null,
    2
  );
}

function ensureIntakeEnhancements() {
  const section = $("#ord-intake");
  if (!section || $("#pa-inbox-panel")) return;

  const grid = $(".intake-grid", section);
  if (grid) {
    const panel = document.createElement("div");
    panel.id = "pa-inbox-panel";
    panel.className = "pa-panel";
    panel.innerHTML = `
      <div class="pa-head">
        <div class="pa-title-wrap">
          <h3>Auto Email Grab Inbox</h3>
          <span class="pa-tag">Power Automate</span>
          <span class="pill ready" id="pa-pending-pill">0 pending</span>
        </div>
        <div class="pa-controls">
          <div class="pa-sim-group">
            <select id="pa-sim-select" aria-label="Simulated Power Automate email scenario">
              <option value="outlook_clean">Outlook HTML PO (Pottery Barn)</option>
              <option value="outlook_typo">Outlook SKU Typo &amp; TBC Port (Costco)</option>
              <option value="outlook_attachment">Outlook + CSV Attachment (West Elm)</option>
            </select>
            <button type="button" class="btn btn-accent btn-sm" id="pa-sim-btn">+ Simulate Email</button>
          </div>
          <button type="button" class="btn btn-outline btn-sm" id="pa-setup-btn">Power Automate Setup</button>
          <button type="button" class="btn btn-outline btn-sm" id="pa-refresh-btn">Refresh</button>
        </div>
      </div>
      <div id="pa-inbox-list" class="pa-list"></div>
    `;
    section.insertBefore(panel, grid);
  }

  const summary = $("#intake-summary");
  if (summary && !$("#intake-confidence-bar")) {
    const bar = document.createElement("div");
    bar.id = "intake-confidence-bar";
    bar.className = "conf-bar-wrap";
    bar.hidden = true;
    summary.insertAdjacentElement("afterend", bar);
  }

  if (!$("#pa-setup-modal")) {
    const modal = document.createElement("div");
    modal.className = "modal-backdrop";
    modal.id = "pa-setup-modal";
    modal.hidden = true;
    modal.setAttribute("role", "dialog");
    modal.setAttribute("aria-modal", "true");
    modal.setAttribute("aria-labelledby", "pa-setup-title");
    modal.innerHTML = `
      <div class="modal-box modal-wide">
        <div class="email-modal-head">
          <div>
            <p class="modal-eyebrow">6a Auto Email Grabbing</p>
            <h3 id="pa-setup-title">Connect Microsoft Power Automate</h3>
          </div>
          <span class="pill ready" id="pa-auth-pill">Demo Open</span>
        </div>
        <div class="pa-setup-grid">
          <div class="pa-block">
            <div class="pa-block-head">
              <span class="pa-block-label">Webhook Endpoint (HTTP POST)</span>
              <button type="button" class="btn btn-outline btn-sm" id="pa-copy-url">Copy URL</button>
            </div>
            <pre class="pa-code" id="pa-webhook-url"></pre>
          </div>
          <div class="pa-block">
            <span class="pa-block-label">Headers</span>
            <pre class="pa-code">Content-Type: application/json
X-Webhook-Secret: &lt;optional POWER_AUTOMATE_WEBHOOK_SECRET&gt;</pre>
          </div>
          <div class="pa-block">
            <div class="pa-block-head">
              <span class="pa-block-label">JSON Body Template (Power Automate Dynamic Content)</span>
              <button type="button" class="btn btn-outline btn-sm" id="pa-copy-json">Copy JSON</button>
            </div>
            <pre class="pa-code" id="pa-json-template"></pre>
          </div>
          <div class="pa-block">
            <span class="pa-block-label">4-Step Setup Guide</span>
            <ol class="pa-steps">
              <li><strong>Create Automated Cloud Flow</strong> using trigger <em>When a new email arrives (V3)</em> (Outlook or Gmail), filtered on Subject containing <code>PO</code> or <code>Purchase Order</code>.</li>
              <li><strong>Collect Attachments (Optional)</strong> with <em>Get Attachment (V2)</em> to pass base64 <code>contentBytes</code> for PDF, CSV, TXT, or image POs.</li>
              <li><strong>Add HTTP Action (POST)</strong> pointing to the Webhook URL above with the headers and JSON body template.</li>
              <li><strong>Auto-Extract &amp; Review:</strong> Incoming buyer POs are deduplicated by <code>message_id</code>, scored for confidence, and appear live in the Auto Email Grab Inbox.</li>
            </ol>
          </div>
        </div>
        <div class="modal-actions">
          <button type="button" class="btn btn-outline" id="pa-setup-close">Close</button>
        </div>
      </div>
    `;
    document.body.appendChild(modal);
    $("#pa-json-template").textContent = getPaJsonTemplate();
  }
}

async function loadEmailInbox({ silent = false } = {}) {
  if (!$("#pa-inbox-panel")) return;
  try {
    const data = await api("/api/po-intake/inbox");
    inboxItems = data.items || [];
    const pending = data.counts?.pending_review ?? 0;
    const pill = $("#pa-pending-pill");
    if (pill) {
      pill.textContent = `${pending} pending`;
      pill.className = `pill ${pending > 0 ? "needs_attention" : "ready"}`;
    }
    const authPill = $("#pa-auth-pill");
    if (authPill) {
      authPill.textContent = data.webhook_secret_configured ? "Secret Required" : "Demo Open";
      authPill.className = `pill ${data.webhook_secret_configured ? "needs_attention" : "ready"}`;
    }
    const select = $("#pa-sim-select");
    if (select && Array.isArray(data.scenarios) && data.scenarios.length) {
      const prev = select.value;
      select.innerHTML = data.scenarios
        .map((s) => `<option value="${esc(s.id)}" title="${esc(s.hint || "")}">${esc(s.label)}</option>`)
        .join("");
      if (data.scenarios.some((s) => s.id === prev)) select.value = prev;
    }
    renderInboxRows();
  } catch (err) {
    if (!silent) await noticeModal("Inbox Load Failed", err.message, "Email Inbox Error");
  }
}

function renderIntake(res) {
  intakeResult = res;
  $("#intake-empty").hidden = true;
  $("#intake-workspace").hidden = false;

  const pill = $("#intake-status-pill");
  pill.hidden = false;
  pill.className = `pill ${res.status}`;
  pill.textContent = label(res.status);

  if (res.meta) {
    const m = res.meta;
    const tokLabel = m.ai_used ? `AI tokens: ${m.tokens}` : "0 AI tokens (rules)";
    $("#intake-meta-line").textContent =
      `Source: ${m.source} · Parser: ${m.method} · ${tokLabel} · ${m.elapsed_ms} ms`;
  }

  const s = res.summary || {};
  const cur = res.po?.currency || "USD";
  $("#intake-summary").innerHTML = `
    <div class="sum-card"><span>SKUs Matched</span><strong>${s.exact ?? 0} / ${s.lines ?? 0}</strong></div>
    <div class="sum-card ${(s.sku_flags || 0) > 0 ? "bad" : "ok"}"><span>SKU Flags</span><strong>${s.sku_flags ?? 0}</strong></div>
    <div class="sum-card ${(s.errors || 0) > 0 ? "bad" : "ok"}"><span>Blocking Errors</span><strong>${s.errors ?? 0}</strong></div>
    <div class="sum-card"><span>PO Total</span><strong>${money(s.total ?? 0, cur)}</strong></div>
  `;

  renderConfidenceBar(res.confidence);

  // Issues & parser warning banner
  const alertsEl = $("#intake-alerts");
  const issues = res.issues || [];
  const metaNote = res.meta?.note;
  if (issues.length || metaNote) {
    alertsEl.hidden = false;
    alertsEl.className = `intake-alerts ${issues.some((i) => i.level === "error") ? "has-errors" : ""}`;
    alertsEl.innerHTML =
      (metaNote ? `<p class="warn"><strong>Note:</strong> ${esc(metaNote)}</p>` : "") +
      (issues.length
        ? `<ul>${issues.map((i) => `<li class="${i.level === "error" ? "err" : "warn"}">${esc(i.message)}</li>`).join("")}</ul>`
        : "");
  } else {
    alertsEl.hidden = true;
    alertsEl.innerHTML = "";
  }

  // Header inputs + field validation highlights + per-field confidence badges
  const po = res.po || {};
  const fields = res.fields || {};
  INTAKE_FIELDS.forEach((key) => {
    const input = $(`[data-po-field="${key}"]`);
    const group = $(`#intake-fields [data-field="${key}"]`);
    const msgEl = $(`#intake-fields [data-msg="${key}"]`);
    const labelEl = group ? $("label", group) : null;
    if (input) input.value = po[key] ?? "";
    const f = fields[key] || { state: "ok", message: "" };
    if (group) {
      group.classList.remove("field-error", "field-warn", "field-ok");
      if (f.state === "missing" || f.state === "invalid") group.classList.add("field-error");
      else if (f.state === "warning") group.classList.add("field-warn");
      else group.classList.add("field-ok");
    }
    if (labelEl && f.confidence) {
      let badge = $(".conf-tag", labelEl);
      if (!badge) {
        badge = document.createElement("span");
        labelEl.appendChild(badge);
      }
      const fpct = Math.round((f.confidence.score ?? 0) * 100);
      const ftier = f.confidence.tier || (fpct >= 85 ? "high" : fpct >= 60 ? "medium" : "low");
      badge.className = `conf-tag ${ftier}`;
      badge.textContent = `${fpct}%`;
      badge.title = f.confidence.reason || "";
    }
    if (msgEl) msgEl.textContent = f.message || "";
  });

  // Editable line items table + Fuzzy SKU match + 1-click Accept suggestion
  const lines = res.lines || [];
  const tbody = $("#intake-line-rows");
  tbody.innerHTML = lines.length
    ? lines
        .map((line, idx) => {
          const m = line.match || { status: "unknown" };
          const hasErr = (line.problems || []).some((p) => p.level === "error");
          const canAccept = m.suggested_sku && m.status !== "exact";
          const hint = m.message || (m.suggested_name ? m.suggested_name : "");
          const linePct = line.confidence ? Math.round((line.confidence.score ?? 0) * 100) : null;
          const matchPct = Math.round((m.confidence ?? 0) * 100);
          const showLineConf = linePct !== null && linePct !== matchPct;
          return `<tr data-line-idx="${idx}" class="${hasErr ? "row-bad" : ""}">
            <td>${idx + 1}</td>
            <td><input name="sku" value="${esc(line.sku || "")}" placeholder="e.g. KD-CH-2047" maxlength="40" aria-label="SKU line ${idx + 1}" /></td>
            <td>
              <div class="sku-match-cell">
                <span class="match-chip ${esc(m.status)}">${esc(matchBadgeLabel(m))}</span>
                ${hint ? `<span class="match-hint">${esc(hint)}</span>` : ""}
                ${showLineConf ? `<span class="match-hint">Line conf: ${linePct}%</span>` : ""}
                ${canAccept ? `<button type="button" class="btn-accept-sku" data-accept-sku="${esc(m.suggested_sku)}" data-accept-name="${esc(m.suggested_name || "")}" data-accept-price="${m.list_price ?? ""}">Accept ${esc(m.suggested_sku)}</button>` : ""}
              </div>
            </td>
            <td><input name="description" value="${esc(line.description || "")}" list="catalog-names" placeholder="Item description" maxlength="200" aria-label="Description line ${idx + 1}" /></td>
            <td><input name="quantity" type="number" min="0" step="1" value="${line.quantity ?? ""}" aria-label="Quantity line ${idx + 1}" /></td>
            <td><input name="unit_price" type="number" min="0" step="0.01" value="${line.unit_price ?? ""}" aria-label="Unit price line ${idx + 1}" /></td>
            <td class="num">${line.amount == null ? "—" : Number(line.amount).toFixed(2)}</td>
            <td><button type="button" class="icon-btn link" data-remove-line="${idx}" title="Remove line" aria-label="Remove line ${idx + 1}">✕</button></td>
          </tr>`;
        })
        .join("")
    : `<tr><td colspan="8" class="muted">No line items yet. Click "+ Add SKU Line" below.</td></tr>`;

  const blockerEl = $("#intake-blocker");
  const submitBtn = $("#intake-submit-btn");
  submitBtn.disabled = !res.can_submit;
  if (res.can_submit) {
    blockerEl.className = "intake-blocker ready";
    blockerEl.textContent = "All required fields & SKUs verified — ready to queue.";
  } else {
    blockerEl.className = "intake-blocker blocked";
    blockerEl.textContent = `${s.errors || 1} blocking error(s) must be fixed before sending to Order Queue.`;
  }
}

async function revalidateIntake() {
  if (!intakeResult) return;
  const seq = ++intakeValidateSeq;
  const payload = collectIntakePayload();
  const prevMeta = intakeResult.meta;
  const res = await api("/api/po-intake/validate", { method: "POST", body: JSON.stringify(payload) });
  if (seq !== intakeValidateSeq) return;
  res.meta = prevMeta;
  renderIntake(res);
}

function scheduleIntakeValidate() {
  clearTimeout(intakeTimer);
  intakeTimer = setTimeout(() => {
    revalidateIntake().catch(() => {});
  }, 240);
}

async function parseIntakeSource({ file = null, text = null, labelText = "pasted text" } = {}) {
  const parseBtn = $("#intake-parse-btn");
  const hint = $("#intake-parse-hint");
  parseBtn.disabled = true;
  parseBtn.textContent = "Parsing...";
  if (hint) hint.textContent = "Running hybrid parser & catalog check...";
  try {
    const fd = new FormData();
    if (file) fd.append("file", file);
    else fd.append("text", text || "");
    const res = await api("/api/po-intake", { method: "POST", body: fd });
    intakeSourceLabel = file ? file.name : labelText;
    renderIntake(res);
    if (hint) hint.textContent = res.meta?.ai_used ? `Parsed with AI (${res.meta.tokens} tokens).` : "Parsed cleanly via deterministic rules (0 tokens).";
  } catch (err) {
    await noticeModal("PO Intake Failed", err.message, "Upload / Parse Error");
    if (hint) hint.textContent = err.message;
  } finally {
    parseBtn.disabled = false;
    parseBtn.textContent = "Extract & Validate";
  }
}

async function loadIntakeSamples() {
  if (intakeSamples.length) return;
  intakeSamples = await api("/api/po-intake/samples");
  const wrap = $("#intake-sample-chips");
  if (!wrap) return;
  wrap.innerHTML = intakeSamples
    .map((s) => `<button type="button" class="chip" data-sample="${esc(s.id)}" title="${esc(s.hint)}">${esc(s.label)}</button>`)
    .join("");
  $$("[data-sample]", wrap).forEach((btn) =>
    btn.addEventListener("click", () => {
      const sample = intakeSamples.find((x) => x.id === btn.dataset.sample);
      if (!sample) return;
      $$(".chip", wrap).forEach((c) => c.classList.remove("active"));
      btn.classList.add("active");
      intakeFile = null;
      activeInboxItemId = null;
      renderInboxRows();
      if ($("#intake-file")) $("#intake-file").value = "";
      $("#intake-file-name").textContent = "Drop a PO file here or click to browse";
      $("#intake-raw-text").value = sample.text;
      parseIntakeSource({ text: sample.text, labelText: sample.label });
    })
  );
}

function wireIntakeEvents() {
  ensureIntakeEnhancements();
  const dz = $("#intake-dropzone");
  const fileIn = $("#intake-file");
  const browseBtn = $("#intake-browse-btn");
  if (!dz || dz.dataset.wired) return;
  dz.dataset.wired = "1";

  const copyWithFeedback = async (btn, text, defaultLabel) => {
    try {
      await navigator.clipboard.writeText(text);
      btn.textContent = "Copied";
      setTimeout(() => (btn.textContent = defaultLabel), 1600);
    } catch {
      btn.textContent = "Copy Failed";
      setTimeout(() => (btn.textContent = defaultLabel), 1600);
    }
  };

  $("#pa-sim-btn")?.addEventListener("click", async () => {
    const btn = $("#pa-sim-btn");
    const scenario = $("#pa-sim-select")?.value || "outlook_clean";
    btn.disabled = true;
    btn.textContent = "Grabbing...";
    try {
      const data = await api("/api/po-intake/inbox/simulate", {
        method: "POST",
        body: JSON.stringify({ scenario }),
      });
      activeInboxItemId = data.item.id;
      intakeFile = null;
      intakeSourceLabel = data.item.attachment_name || data.item.subject || "Power Automate email";
      $$("#intake-sample-chips .chip").forEach((c) => c.classList.remove("active"));
      await loadEmailInbox({ silent: true });
      renderIntake(data.result);
    } catch (err) {
      await noticeModal("Simulation Failed", err.message, "Email Grab Error");
    } finally {
      btn.disabled = false;
      btn.textContent = "+ Simulate Email";
    }
  });

  $("#pa-refresh-btn")?.addEventListener("click", () => loadEmailInbox());
  $("#pa-setup-btn")?.addEventListener("click", () => {
    $("#pa-webhook-url").textContent = `${location.origin}/api/po-intake/webhooks/power-automate`;
    $("#pa-json-template").textContent = getPaJsonTemplate();
    $("#pa-setup-modal").hidden = false;
  });
  $("#pa-setup-close")?.addEventListener("click", () => ($("#pa-setup-modal").hidden = true));
  $("#pa-setup-modal")?.addEventListener("click", (e) => {
    if (e.target.id === "pa-setup-modal") $("#pa-setup-modal").hidden = true;
  });
  $("#pa-copy-url")?.addEventListener("click", (e) =>
    copyWithFeedback(e.currentTarget, $("#pa-webhook-url").textContent, "Copy URL")
  );
  $("#pa-copy-json")?.addEventListener("click", (e) =>
    copyWithFeedback(e.currentTarget, $("#pa-json-template").textContent, "Copy JSON")
  );

  $("#pa-inbox-list")?.addEventListener("click", async (e) => {
    const openBtn = e.target.closest("[data-open-inbox]");
    if (openBtn) {
      const id = openBtn.dataset.openInbox;
      try {
        const data = await api(`/api/po-intake/inbox/${encodeURIComponent(id)}`);
        activeInboxItemId = id;
        intakeFile = null;
        intakeSourceLabel = data.item.attachment_name || data.item.subject || "Power Automate email";
        $$("#intake-sample-chips .chip").forEach((c) => c.classList.remove("active"));
        renderInboxRows();
        renderIntake(data.result);
        $("#intake-editor-panel")?.scrollIntoView({ behavior: "smooth", block: "nearest" });
      } catch (err) {
        await noticeModal("Could Not Open Email", err.message, "Email Inbox Error");
      }
      return;
    }
    const delBtn = e.target.closest("[data-delete-inbox]");
    if (delBtn) {
      const id = delBtn.dataset.deleteInbox;
      try {
        await api(`/api/po-intake/inbox/${encodeURIComponent(id)}`, { method: "DELETE" });
        if (activeInboxItemId === id) activeInboxItemId = null;
        await loadEmailInbox({ silent: true });
      } catch (err) {
        await noticeModal("Dismiss Failed", err.message, "Email Inbox Error");
      }
    }
  });

  loadEmailInbox({ silent: true });
  if (!inboxPollTimer) {
    inboxPollTimer = setInterval(() => {
      const section = $("#ord-intake");
      if (!document.hidden && section && section.offsetParent !== null) {
        loadEmailInbox({ silent: true });
      }
    }, 10000);
  }

  const pickFile = (file) => {
    if (!file) return;
    const allowed = /\.(pdf|csv|txt|png|jpe?g|webp)$/i;
    if (!allowed.test(file.name)) {
      noticeModal("Unsupported File", "Please upload a PDF, CSV, TXT, PNG, JPG, or WEBP purchase order.", "File Type Error");
      return;
    }
    intakeFile = file;
    activeInboxItemId = null;
    renderInboxRows();
    $("#intake-file-name").textContent = file.name;
    $$("#intake-sample-chips .chip").forEach((c) => c.classList.remove("active"));
    parseIntakeSource({ file });
  };

  browseBtn?.addEventListener("click", (e) => {
    e.stopPropagation();
    fileIn.click();
  });
  $("#intake-scan-btn")?.addEventListener("click", async (e) => {
    e.stopPropagation();
    if (!window.Scanner) return;
    const file = await window.Scanner.open();
    if (file) pickFile(file);
  });
  dz.addEventListener("click", (e) => {
    if (e.target.closest("#intake-scan-btn, #intake-browse-btn, button")) return;
    fileIn.click();
  });
  dz.addEventListener("keydown", (e) => {
    if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      fileIn.click();
    }
  });
  fileIn.addEventListener("change", () => pickFile(fileIn.files[0]));
  ["dragover", "dragleave", "drop"].forEach((evt) =>
    dz.addEventListener(evt, (e) => {
      e.preventDefault();
      dz.classList.toggle("drag", evt === "dragover");
      if (evt === "drop" && e.dataTransfer.files[0]) pickFile(e.dataTransfer.files[0]);
    })
  );

  $("#intake-parse-btn")?.addEventListener("click", () => {
    const text = $("#intake-raw-text").value.trim();
    if (!text && intakeFile) {
      parseIntakeSource({ file: intakeFile });
      return;
    }
    if (!text) {
      noticeModal("Nothing to Parse", "Upload a PO file, paste PO text, or choose one of the test samples first.", "Input Required");
      return;
    }
    intakeFile = null;
    parseIntakeSource({ text });
  });

  $("#intake-blank-btn")?.addEventListener("click", async () => {
    intakeFile = null;
    activeInboxItemId = null;
    renderInboxRows();
    $("#intake-file").value = "";
    $("#intake-file-name").textContent = "Drop a PO file here or click to browse";
    $("#intake-raw-text").value = "";
    intakeSourceLabel = "blank form";
    const blank = { po_number: null, buyer: null, buyer_email: null, port: null, order_date: new Date().toISOString().slice(0, 10), delivery_date: null, currency: "USD", lines: [{ sku: "", description: "", quantity: 1, unit_price: 0 }] };
    const res = await api("/api/po-intake/validate", { method: "POST", body: JSON.stringify(blank) });
    res.meta = { source: "blank PO", method: "manual", ai_used: false, tokens: 0, elapsed_ms: 0 };
    renderIntake(res);
  });

  $("#intake-reset-btn")?.addEventListener("click", () => {
    intakeResult = null;
    intakeFile = null;
    activeInboxItemId = null;
    renderInboxRows();
    renderConfidenceBar(null);
    if ($("#intake-file")) $("#intake-file").value = "";
    $("#intake-file-name").textContent = "Drop a PO file here or click to browse";
    $("#intake-raw-text").value = "";
    $("#intake-workspace").hidden = true;
    $("#intake-empty").hidden = false;
    $("#intake-status-pill").hidden = true;
    $("#intake-meta-line").textContent = "Load a sample, upload a file, or start a blank PO to inspect.";
    $("#intake-parse-hint").textContent = "Rules parse structured POs with 0 AI tokens.";
    $$("#intake-sample-chips .chip").forEach((c) => c.classList.remove("active"));
  });

  // Live header re-validation
  $("#intake-fields")?.addEventListener("input", scheduleIntakeValidate);
  $("#intake-fields")?.addEventListener("change", () => revalidateIntake().catch(() => {}));

  // Inline line editing, catalog autocomplete, 1-click Accept Suggested SKU, remove line
  const lineBody = $("#intake-line-rows");
  lineBody?.addEventListener("input", (e) => {
    const tr = e.target.closest("tr");
    if (!tr) return;
    if (e.target.name === "description") {
      const hit = catalog.find((c) => c.name.toLowerCase() === e.target.value.trim().toLowerCase());
      if (hit) {
        $('[name="sku"]', tr).value = hit.sku;
        if (!$('[name="unit_price"]', tr).value) $('[name="unit_price"]', tr).value = hit.unit_price;
      }
    }
    scheduleIntakeValidate();
  });
  lineBody?.addEventListener("click", async (e) => {
    const acceptBtn = e.target.closest("[data-accept-sku]");
    if (acceptBtn) {
      const tr = acceptBtn.closest("tr");
      $('[name="sku"]', tr).value = acceptBtn.dataset.acceptSku;
      if (!$('[name="description"]', tr).value.trim() && acceptBtn.dataset.acceptName) {
        $('[name="description"]', tr).value = acceptBtn.dataset.acceptName;
      }
      if ((!$('[name="unit_price"]', tr).value || Number($('[name="unit_price"]', tr).value) === 0) && acceptBtn.dataset.acceptPrice) {
        $('[name="unit_price"]', tr).value = acceptBtn.dataset.acceptPrice;
      }
      await revalidateIntake().catch(() => {});
      return;
    }
    const rmBtn = e.target.closest("[data-remove-line]");
    if (rmBtn) {
      rmBtn.closest("tr")?.remove();
      await revalidateIntake().catch(() => {});
    }
  });

  $("#intake-add-line")?.addEventListener("click", async () => {
    if (!intakeResult) return;
    const payload = collectIntakePayload();
    payload.lines.push({ sku: null, description: null, quantity: 1, unit_price: 0 });
    const prevMeta = intakeResult.meta;
    const res = await api("/api/po-intake/validate", { method: "POST", body: JSON.stringify(payload) });
    res.meta = prevMeta;
    renderIntake(res);
  });

  // 1-Click AI Buyer Clarification Email modal
  const updateMailto = () => {
    const to = encodeURIComponent($("#po-email-to").value.trim());
    const sub = encodeURIComponent($("#po-email-subject").value);
    const body = encodeURIComponent($("#po-email-body").value);
    $("#po-email-mailto").href = `mailto:${to}?subject=${sub}&body=${body}`;
  };
  ["#po-email-to", "#po-email-subject", "#po-email-body"].forEach((sel) =>
    $(sel)?.addEventListener("input", updateMailto)
  );
  $("#po-email-close")?.addEventListener("click", () => ($("#po-email-modal").hidden = true));
  $("#po-email-modal")?.addEventListener("click", (e) => {
    if (e.target.id === "po-email-modal") $("#po-email-modal").hidden = true;
  });
  $("#po-email-copy")?.addEventListener("click", async () => {
    const copyBtn = $("#po-email-copy");
    const full = `To: ${$("#po-email-to").value}\nSubject: ${$("#po-email-subject").value}\n\n${$("#po-email-body").value}`;
    try {
      await navigator.clipboard.writeText(full);
      copyBtn.textContent = "Copied";
      setTimeout(() => (copyBtn.textContent = "Copy Email"), 1600);
    } catch {
      $("#po-email-body").select();
    }
  });

  $("#intake-email-btn")?.addEventListener("click", async () => {
    const payload = collectIntakePayload();
    const btn = $("#intake-email-btn");
    btn.disabled = true;
    btn.textContent = "Drafting...";
    try {
      const draft = await api("/api/po-intake/email", { method: "POST", body: JSON.stringify(payload) });
      $("#po-email-to").value = draft.to || "";
      $("#po-email-subject").value = draft.subject || "";
      $("#po-email-body").value = draft.body || "";
      $("#po-email-mailto").href = draft.mailto || "#";
      const srcBadge = $("#po-email-source");
      srcBadge.textContent = draft.generator === "ai" ? "AI Polished" : "Deterministic Template";
      srcBadge.className = `pill ${draft.generator === "ai" ? "generated" : "ready"}`;
      $("#po-email-modal").hidden = false;
    } catch (err) {
      await noticeModal("Email Draft Failed", err.message);
    } finally {
      btn.disabled = false;
      btn.textContent = "Draft Buyer Clarification Email";
    }
  });

  $("#intake-submit-btn")?.addEventListener("click", async () => {
    const payload = collectIntakePayload();
    const by = (adminInput?.value || "").trim() || "Order desk";
    const btn = $("#intake-submit-btn");
    btn.disabled = true;
    btn.textContent = "Sending...";
    try {
      const out = await api("/api/po-intake/submit", {
        method: "POST",
        body: JSON.stringify({ ...payload, created_by: by, source: intakeSourceLabel }),
      });
      if (activeInboxItemId) {
        const queuedEmailId = activeInboxItemId;
        activeInboxItemId = null;
        await api(`/api/po-intake/inbox/${encodeURIComponent(queuedEmailId)}/mark-queued`, {
          method: "POST",
          body: JSON.stringify({ order_id: out.order.id }),
        }).catch(() => {});
        await loadEmailInbox({ silent: true });
      }
      selectedOrderId = out.order.id;
      await loadOrders();
      await noticeModal("PO Queued", `${out.order.order_number} has been validated and added to the Order Queue (${out.order.id}).`, "Sent to Queue");
      if (location.hash === "#orders/queue") $("#ord-queue")?.scrollIntoView({ behavior: "smooth", block: "start" });
      else location.hash = "#orders/queue";
    } catch (err) {
      await noticeModal("Cannot Queue PO", err.message, "Validation Error");
    } finally {
      btn.textContent = "Send to Order Queue";
      if (intakeResult) $("#intake-submit-btn").disabled = !intakeResult.can_submit;
    }
  });
}

