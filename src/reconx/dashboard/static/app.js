// RECONX local dashboard. Every value comes from SQLite through the local API.

import { Pipeline } from "./pipeline.js";

const TOKEN = document.body.dataset.token;
const $ = (id) => document.getElementById(id);

const state = {
  scanId: null,
  scan: null,
  ai: {},
  surface: { nodes: [], edges: [] },
  execution: { nodes: [], edges: [] },
  events: [],
  scans: [],
  view: "overview",
  selectedSurface: null,
  surfaceView: { x: 0, y: 0, k: 1 },
  surfaceFit: true,
  resultTab: "findings",
  comparison: null,
  comparisonScan: null,
  comparisonLoading: false,
  filters: { findings: true, endpoints: true },
  search: "",
  socket: null,
  snapshotTimer: null,
  reconnectTimer: null,
  live: false,
};

const KIND_COLOR = {
  target: "#4c8dff",
  domain: "#4c8dff",
  subdomain: "#58a6d8",
  ip: "#35b37e",
  service: "#d5a044",
  technology: "#a8b6c6",
  certificate: "#768596",
  endpoint: "#5f89b5",
  finding: "#d95c55",
};

const RESULT_LABELS = {
  findings: "Findings",
  assets: "Assets",
  evidence: "Evidence",
};

const SEVERITY_COLOR = {
  critical: "#d95c55",
  high: "#d95c55",
  medium: "#d5a044",
  low: "#49a7e8",
  info: "#768596",
};

let pipeline = null;
let surfaceBound = false;

function esc(value) {
  return String(value ?? "").replace(/[&<>"']/g, (c) =>
    ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]),
  );
}

function short(value, limit = 80) {
  const text = String(value ?? "").replace(/\s+/g, " ").trim();
  return text.length > limit ? text.slice(0, limit - 1) + "…" : text;
}

function fmtDate(value) {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "—";
  return date.toLocaleString([], {
    month: "short",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  });
}

function fmtDuration(scan) {
  if (!scan?.started_at) return "—";
  const end = scan.finished_at ? new Date(scan.finished_at) : new Date();
  const seconds = Math.max(0, Math.round((end - new Date(scan.started_at)) / 1000));
  const h = Math.floor(seconds / 3600);
  const m = Math.floor((seconds % 3600) / 60);
  const s = seconds % 60;
  return h ? `${h}h ${m}m` : m ? `${m}m ${s}s` : `${s}s`;
}

function size(bytes) {
  const value = Number(bytes || 0);
  if (value < 1024) return `${value} B`;
  if (value < 1024 * 1024) return `${(value / 1024).toFixed(1)} KB`;
  return `${(value / (1024 * 1024)).toFixed(1)} MB`;
}

function statusTone(status) {
  if (status === "completed") return "ok";
  if (status === "running") return "run";
  if (["awaiting_approval", "paused"].includes(status)) return "warn";
  if (["failed", "timed_out", "cancelled"].includes(status)) return "err";
  return "muted";
}

function tone(status) {
  return (
    {
      completed: "completed",
      running: "running",
      failed: "failed",
      timed_out: "failed",
      cancelled: "failed",
      awaiting_approval: "awaiting_approval",
      paused: "awaiting_approval",
      skipped: "skipped",
      pending: "pending",
      queued: "pending",
    }[status] || "pending"
  );
}

async function api(path, options = {}) {
  const response = await fetch(path, { cache: "no-store", ...options });
  if (!response.ok) throw new Error(`HTTP ${response.status}`);
  return response.json();
}

async function post(path, body) {
  return api(path, {
    method: "POST",
    headers: { "content-type": "application/json", "x-reconx-token": TOKEN },
    body: JSON.stringify(body),
  });
}

function setLive(text, mode) {
  const chip = $("live-status");
  chip.textContent = text;
  chip.className = `chip ${mode || ""}`;
  $("live-dot").className = `live-dot ${mode === "ok" ? "on" : mode === "err" ? "off" : ""}`;
}

function activeOperation(scan) {
  const tool = (scan?.tools || []).find((item) => item.status === "running");
  if (tool) {
    return `${tool.adapter}${tool.stage ? ` · ${tool.stage}` : ""}${tool.duration != null ? ` · ${tool.duration}s` : ""}`;
  }
  if (scan?.status === "awaiting_approval") return "waiting for approval";
  if (scan?.status === "running") return "waiting for tool output";
  return "idle";
}

// --------------------------------------------------------------------- header

function renderHeader() {
  const scan = state.scan;
  document.body.dataset.scanStatus = scan?.status || "idle";
  if (!scan) {
    $("scan-target").textContent = "No scan selected";
    $("scan-status").textContent = "idle";
    $("scan-scope").textContent = "";
    return;
  }
  $("scan-target").textContent = scan.target;
  $("scan-status").textContent = scan.status;
  const scope = scan.scope || {};
  $("scan-scope").textContent = `${(scope.includes || []).length} include · ${(scope.excludes || []).length} exclude`;
  const ai = state.ai || {};
  const aiChip = $("ai-status");
  if (!ai.enabled) {
    aiChip.textContent = "AI off";
    aiChip.className = "chip";
  } else if (!ai.configured) {
    aiChip.textContent = "AI needs key";
    aiChip.className = "chip warn";
  } else {
    aiChip.textContent = `AI · ${ai.model || "ready"}`;
    aiChip.className = "chip run";
  }
  $("approval-count").textContent = String(
    (scan.approvals || []).filter((approval) => approval.status === "pending").length,
  );
  $("tool-summary").textContent = `${(scan.tools || []).length} stages · ${scan.progress?.tools_done || 0}/${scan.progress?.tools_total || 0} done`;
}

function renderScanSelect() {
  const select = $("scan-select");
  if (!select) return;
  select.innerHTML = state.scans
    .map(
      (scan) =>
        `<option value="${esc(scan.id)}">${esc(scan.target)} · ${esc(fmtDate(scan.created_at))} · ${esc(scan.status)}</option>`,
    )
    .join("");
  if (state.scanId) select.value = state.scanId;
}

// ------------------------------------------------------------------- overview

function metric(label, value, cls = "") {
  return `<div class="metric"><div class="label">${esc(label)}</div><div class="value ${cls}">${esc(value)}</div></div>`;
}

function renderOverview() {
  const scan = state.scan;
  if (!scan) {
    $("metrics").innerHTML = "";
    $("overview-operation").innerHTML = '<div class="empty">Run <code>reconx scan &lt;target&gt;</code> to start.</div>';
    $("overview-events").innerHTML = "";
    return;
  }
  const counts = scan.counts || {};
  const tools = scan.tools || [];
  const running = tools.filter((tool) => tool.status === "running").length;
  const failed = tools.filter((tool) => ["failed", "timed_out", "cancelled"].includes(tool.status)).length;
  $("metrics").innerHTML = [
    metric("Assets", counts.assets ?? 0),
    metric("Endpoints", counts.endpoints ?? 0),
    metric("Findings", counts.findings ?? 0, counts.findings ? "warn" : ""),
    metric("Running", running, running ? "run" : ""),
    metric("Failed", failed, failed ? "err" : ""),
    metric("Approvals", counts.approvals_pending ?? 0, counts.approvals_pending ? "warn" : ""),
  ].join("");

  const progress = scan.progress || {};
  const pct = progress.tools_total ? Math.round((progress.tools_done / progress.tools_total) * 100) : null;
  const canControl = !scan.finished_at;
  $("overview-operation").innerHTML = `
    <div class="row"><span class="key">target</span><span class="val">${esc(scan.target)}</span></div>
    <div class="row"><span class="key">status</span><span class="val">${esc(scan.status)} · ${esc(fmtDuration(scan))}</span></div>
    <div class="row"><span class="key">active</span><span class="val">${esc(activeOperation(scan))}</span></div>
    <div class="row"><span class="key">stages</span><span class="val">${progress.tools_done || 0}/${progress.tools_total || 0} finished · ${progress.tools_failed || 0} failed</span></div>
    <div class="progress" title="Finished stages / recorded stages"><span style="width:${pct ?? 0}%"></span></div>
    <div class="row actions">
      <button class="btn ghost" data-control="pause" ${canControl ? "" : "disabled"}>Pause</button>
      <button class="btn ghost" data-control="resume" ${canControl ? "" : "disabled"}>Resume</button>
      <button class="btn danger" data-control="cancel" ${canControl ? "" : "disabled"}>Cancel</button>
    </div>`;
  $("overview-progress").textContent = pct == null ? "" : `${pct}% of recorded stages finished`;

  const events = state.events.slice(-20).reverse();
  $("overview-events").innerHTML = events.length
    ? events
        .map((event) => {
          const detail = eventDetail(event);
          return `<div class="event compact"><span class="ts">${esc((event.ts || "").slice(11, 19))}</span><span class="type">${esc(event.type)}</span><span class="detail" title="${esc(detail)}">${esc(short(detail, 100))}</span></div>`;
        })
        .join("")
    : '<div class="empty">No events recorded.</div>';
  renderAI();
}

function eventDetail(event) {
  const payload = event.payload || {};
  return Object.entries(payload)
    .filter(([key, value]) => value !== null && value !== "" && ["adapter", "tool", "value", "warning", "error", "approval_id", "stage"].includes(key))
    .map(([key, value]) => `${key}=${typeof value === "object" ? JSON.stringify(value) : value}`)
    .join(" ");
}

function renderAI() {
  const ai = state.ai || {};
  const analysis = ai.analysis;
  $("ai-model").textContent = analysis?.model || ai.model || (ai.enabled ? "enabled" : "off");
  if (!analysis) {
    $("ai-body").innerHTML = ai.enabled
      ? '<div class="empty">No stored AI analysis for this scan.</div>'
      : '<div class="empty">AI operator is disabled. Core reconnaissance does not need it.</div>';
    return;
  }
  if (analysis.available === false) {
    $("ai-body").innerHTML = `<div class="empty">Stored analysis ${esc(analysis.file || "")} is not readable.</div>`;
    return;
  }
  const list = (title, items) =>
    items?.length
      ? `<div class="ai-block"><div class="ai-title">${esc(title)}</div><ul>${items.map((item) => `<li>${esc(item)}</li>`).join("")}</ul></div>`
      : "";
  $("ai-body").innerHTML = `
    <p>${esc(analysis.summary || "No summary recorded.")}</p>
    <div class="small muted">${esc(analysis.model || ai.model || "")} · evidence ${esc((analysis.evidence?.sha256 || "").slice(0, 12) || "—")}</div>
    ${list("Observations", analysis.observations)}
    ${list("Gaps", analysis.gaps)}
    ${list("Tool failures", analysis.tool_failures)}
    ${list("Next steps", analysis.next_steps)}
    ${list("Grounding checks", analysis.grounding)}
    ${
      analysis.proposals?.length
        ? `<div class="ai-block"><div class="ai-title">Proposed operations</div><ul>${analysis.proposals
            .map(
              (proposal) =>
                `<li><span class="mono">${esc(proposal.tool)}</span> ${esc(proposal.target)} · ${esc(proposal.risk || "")}<br><span class="small muted">evidence ${esc((proposal.evidence || []).join(", ") || "—")} · approval ${proposal.approval_required === false ? "required by policy" : "required"}</span><br>${esc(proposal.reason || "")}<br><span class="small muted">${esc(proposal.expected_outcome || "No expected outcome recorded.")}</span></li>`,
            )
            .join("")}</ul></div>`
        : ""
    }`;
}

// ------------------------------------------------------------------- pipeline

function initPipeline() {
  if (pipeline) return;
  pipeline = new Pipeline({
    svg: $("pipeline"),
    minimap: $("pipeline-minimap"),
    detail: $("node-detail"),
    stats: $("pipeline-stats"),
    legend: $("pipeline-legend"),
    fetchDetail: (scanId, executionId) =>
      api(`/api/scans/${encodeURIComponent(scanId)}/executions/${encodeURIComponent(executionId)}`),
  });
}

function renderPipeline() {
  initPipeline();
  pipeline.setData(state.execution, state.scan);
  if (state.view === "pipeline") pipeline.activate();
}

// -------------------------------------------------------------------- surface

function surfaceNodes() {
  return state.surface.nodes.filter((node) => {
    if (node.kind === "finding" && !state.filters.findings) return false;
    if (node.kind === "endpoint" && !state.filters.endpoints) return false;
    if (state.search) {
      const needle = state.search.toLowerCase();
      return `${node.label} ${node.kind}`.toLowerCase().includes(needle);
    }
    return true;
  });
}

function renderSurface() {
  const svg = $("surface");
  if (!svg) return;
  const nodes = surfaceNodes();
  const allowed = new Set(nodes.map((node) => node.id));
  const edges = state.surface.edges.filter((edge) => allowed.has(edge.source) && allowed.has(edge.target));
  const columns = {
    target: 80,
    domain: 380,
    subdomain: 380,
    ip: 680,
    service: 680,
    technology: 680,
    certificate: 680,
    endpoint: 980,
    finding: 1240,
  };
  const groups = new Map();
  for (const node of nodes) {
    const x = columns[node.kind] ?? 980;
    if (!groups.has(x)) groups.set(x, []);
    groups.get(x).push(node);
  }
  const positions = new Map();
  const maxRows = Math.max(1, ...[...groups.values()].map((group) => group.length));
  for (const [x, group] of groups) {
    group
      .slice()
      .sort((a, b) => String(a.label).localeCompare(String(b.label)))
      .forEach((node, index) => {
        const offset = (maxRows - group.length) * 29;
        positions.set(node.id, { x, y: 70 + offset + index * 58 });
      });
  }
  const parts = ['<g id="surface-viewport">'];
  for (const edge of edges) {
    const a = positions.get(edge.source);
    const b = positions.get(edge.target);
    if (!a || !b) continue;
    const mid = (a.x + b.x) / 2;
    parts.push(
      `<path class="edge" d="M ${a.x} ${a.y} C ${mid} ${a.y}, ${mid} ${b.y}, ${b.x} ${b.y}"></path>`,
    );
  }
  for (const node of nodes) {
    const point = positions.get(node.id);
    const selected = state.selectedSurface === node.id ? " selected" : "";
    const fill = node.kind === "finding" ? SEVERITY_COLOR[node.severity] || KIND_COLOR.finding : KIND_COLOR[node.kind] || "#768596";
    const radius = node.kind === "target" ? 13 : node.kind === "subdomain" || node.kind === "ip" ? 7 : 5;
    const label = nodes.length <= 120 || state.selectedSurface === node.id
      ? `<text x="${radius + 5}" y="3">${esc(short(node.label, 34))}</text>`
      : "";
    parts.push(
      `<g class="node${selected}" data-id="${esc(node.id)}" transform="translate(${point.x},${point.y})"><circle r="${radius}" fill="${fill}"></circle>${label}</g>`,
    );
  }
  parts.push("</g>");
  svg.removeAttribute("viewBox");
  svg.innerHTML = parts.join("");
  svg.querySelectorAll(".node").forEach((element) => {
    element.addEventListener("click", (event) => {
      event.stopPropagation();
      selectSurface(element.dataset.id);
    });
  });
  $("surface-count").textContent = `${nodes.length} nodes · ${edges.length} edges`;
  if (state.surfaceFit) {
    fitSurface();
    state.surfaceFit = false;
  } else {
    applySurfaceView();
  }
}

function applySurfaceView() {
  const svg = $("surface");
  if (!svg) return;
  const { x, y, k } = state.surfaceView;
  const group = svg.querySelector("#surface-viewport");
  if (group) group.setAttribute("transform", `translate(${x},${y}) scale(${k})`);
}

function fitSurface() {
  const svg = $("surface");
  if (!svg) return;
  const nodes = svg.querySelectorAll(".node");
  if (!nodes.length) {
    state.surfaceView = { x: 0, y: 0, k: 1 };
    return;
  }
  let minX = Infinity;
  let minY = Infinity;
  let maxX = -Infinity;
  let maxY = -Infinity;
  nodes.forEach((node) => {
    const transform = node.getAttribute("transform") || "";
    const match = transform.match(/translate\(([-\d.]+),([-\d.]+)\)/);
    if (!match) return;
    const x = Number(match[1]);
    const y = Number(match[2]);
    minX = Math.min(minX, x - 40);
    minY = Math.min(minY, y - 20);
    maxX = Math.max(maxX, x + 240);
    maxY = Math.max(maxY, y + 20);
  });
  const width = svg.clientWidth || 800;
  const height = svg.clientHeight || 500;
  const scale = Math.max(
    0.2,
    Math.min(1.4, Math.min((width - 20) / Math.max(maxX - minX, 1), (height - 20) / Math.max(maxY - minY, 1))),
  );
  state.surfaceView = {
    k: scale,
    x: (width - (maxX - minX) * scale) / 2 - minX * scale,
    y: (height - (maxY - minY) * scale) / 2 - minY * scale,
  };
  applySurfaceView();
}

function selectSurface(id) {
  const node = state.surface.nodes.find((item) => item.id === id);
  if (!node) return;
  state.selectedSurface = id;
  const rows = [
    ["type", node.kind],
    ["value", node.label],
    ["source", node.source || "—"],
    ["first seen", node.first_seen || "—"],
    ...(node.status_code != null ? [["http status", node.status_code]] : []),
    ...(node.severity ? [["severity", node.severity]] : []),
    ...(node.status ? [["status", node.status]] : []),
  ];
  $("surface-detail").innerHTML = `
    <h3>${esc(short(node.label, 40))}</h3>
    <dl>${rows.map(([key, value]) => `<dt>${esc(key)}</dt><dd>${esc(value)}</dd>`).join("")}</dl>
    <div class="section-label">Stored data</div>
    <div class="excerpt"><pre>${esc(JSON.stringify(node.data || {}, null, 2))}</pre></div>`;
  renderSurface();
}

function bindSurface() {
  if (surfaceBound) return;
  surfaceBound = true;
  const svg = $("surface");
  let drag = null;
  svg.addEventListener("pointerdown", (event) => {
    if (event.target.closest(".node")) return;
    drag = { x: event.clientX, y: event.clientY, vx: state.surfaceView.x, vy: state.surfaceView.y };
    svg.classList.add("dragging");
    svg.setPointerCapture(event.pointerId);
  });
  svg.addEventListener("pointermove", (event) => {
    if (!drag) return;
    state.surfaceView.x = drag.vx + event.clientX - drag.x;
    state.surfaceView.y = drag.vy + event.clientY - drag.y;
    applySurfaceView();
  });
  const end = () => {
    drag = null;
    svg.classList.remove("dragging");
  };
  svg.addEventListener("pointerup", end);
  svg.addEventListener("pointercancel", end);
  svg.addEventListener(
    "wheel",
    (event) => {
      event.preventDefault();
      const rect = svg.getBoundingClientRect();
      const px = event.clientX - rect.left;
      const py = event.clientY - rect.top;
      const factor = event.deltaY < 0 ? 1.12 : 0.89;
      const next = Math.min(4, Math.max(0.2, state.surfaceView.k * factor));
      const wx = (px - state.surfaceView.x) / state.surfaceView.k;
      const wy = (py - state.surfaceView.y) / state.surfaceView.k;
      state.surfaceView.k = next;
      state.surfaceView.x = px - wx * next;
      state.surfaceView.y = py - wy * next;
      applySurfaceView();
    },
    { passive: false },
  );
}

// -------------------------------------------------------------------- results

function renderResults() {
  if (!state.scan) return;
  const tab = state.resultTab;
  const title = $("results-title");
  const body = $("results-body");
  const count = $("results-count");
  if (tab === "findings") {
    const rows = state.surface.nodes.filter((node) => node.kind === "finding");
    title.textContent = "Findings";
    count.textContent = `${rows.length} observations`;
    body.innerHTML = rows.length
      ? rows
          .map(
            (node) =>
              `<div class="row"><span class="key"><span class="sev ${esc(node.severity || "info")}">${esc(node.severity || "info")}</span> ${esc(short(node.label, 70))}</span><span class="sub">${esc(node.target || "—")}</span><span class="sub">${esc(node.source || "—")}</span><span class="sub">${esc(node.status || "observed")}</span></div>`,
          )
          .join("")
      : '<div class="empty">No findings recorded. Scanner output is an observation, not a confirmed vulnerability.</div>';
  } else if (tab === "assets") {
    const kinds = new Set(["target", "domain", "subdomain", "ip", "service", "technology", "certificate"]);
    const rows = state.surface.nodes.filter((node) => kinds.has(node.kind));
    title.textContent = "Assets";
    count.textContent = `${rows.length} assets`;
    body.innerHTML = rows.length
      ? rows
          .map(
            (node) =>
              `<div class="row"><span class="key">${esc(short(node.label, 70))}</span><span class="sub">${esc(node.kind)}</span><span class="sub">${esc(node.source || "—")}</span><span class="sub">${esc(node.first_seen || "")}</span></div>`,
          )
          .join("")
      : '<div class="empty">No assets recorded.</div>';
  } else if (tab === "comparison") {
    title.textContent = "Changes since the previous scan";
    count.textContent = "";
    if (state.comparisonScan !== state.scanId) {
      state.comparison = null;
      state.comparisonScan = state.scanId;
      state.comparisonLoading = false;
    }
    if (!state.comparison) {
      body.innerHTML = '<div class="empty">Loading stored comparison…</div>';
      if (!state.comparisonLoading) {
        state.comparisonLoading = true;
        api(`/api/scans/${encodeURIComponent(state.scanId)}/comparison`)
          .then((result) => {
            state.comparison = result;
            state.comparisonLoading = false;
            if (state.resultTab === "comparison") renderResults();
          })
          .catch(() => {
            state.comparisonLoading = false;
            body.innerHTML = '<div class="empty">Comparison is not available.</div>';
          });
      }
      return;
    }
    const comparison = state.comparison;
    if (!comparison.available) {
      body.innerHTML = `<div class="empty">${esc(comparison.reason || "No comparison is available.")}</div>`;
      return;
    }
    count.textContent = `previous ${fmtDate(comparison.previous.created_at)}`;
    const sections = [
      ["New assets", comparison.assets.added],
      ["Removed assets", comparison.assets.removed],
      ["New endpoints", comparison.endpoints.added],
      ["Removed endpoints", comparison.endpoints.removed],
      ["New findings", comparison.findings.added],
      ["Resolved findings", comparison.findings.resolved],
      ["New technologies", comparison.technologies.added],
      ["Removed technologies", comparison.technologies.removed],
    ];
    body.innerHTML = `${sections
      .map(
        ([label, values]) => `<div class="compare-block"><div class="section-label">${esc(label)} (${values.length})</div>${
          values.length
            ? values.slice(0, 50).map((value) => `<div class="row"><span class="key">${esc(short(value, 110))}</span></div>`).join("")
            : '<div class="empty">none</div>'
        }</div>`,
      )
      .join("")}<p class="small muted">${esc(comparison.note)}</p>`;
  } else {
    const rows = state.scan.artifacts || [];
    title.textContent = "Evidence";
    count.textContent = `${rows.length} artifacts`;
    body.innerHTML = rows.length
      ? rows
          .map(
            (item) =>
              `<div class="row"><span class="key">${esc(item.path.split("/").pop())}</span><span class="sub">${esc(item.kind)}</span><span class="sub">${esc(size(item.bytes))}</span><span class="sub mono">${esc(short(item.sha256 || "", 16))}</span></div>`,
          )
          .join("")
      : '<div class="empty">No evidence written.</div>';
  }
}

// ------------------------------------------------------------- history etc.

function renderHistory() {
  const rows = state.scans;
  $("history-list").innerHTML = rows.length
    ? rows
        .map(
          (scan) => `<div class="row"><span class="key">${esc(scan.target)}${scan.id === state.scanId ? " · current" : ""}</span><span class="sub">${esc(fmtDate(scan.created_at))}</span><span class="sub">${esc(scan.status)}</span><span class="actions"><button class="btn ghost" data-open-scan="${esc(scan.id)}">Open</button></span></div>`,
        )
        .join("")
    : '<div class="empty">No scans yet.</div>';
}

function proposalSummary(approval) {
  const proposal = approval.proposal || {};
  return {
    tool: proposal.tool || approval.kind,
    target: proposal.target || "—",
    risk: proposal.risk || "operator decision required",
    reason: proposal.reason || proposal.why || approval.kind,
    evidence: (proposal.evidence || []).join(", "),
    expected: proposal.expected_outcome || "not stated",
  };
}

function renderApprovals() {
  const rows = state.scan?.approvals || [];
  if (!rows.length) {
    $("approvals-list").innerHTML = '<div class="empty">No approvals requested.</div>';
    return;
  }
  const scope = state.scan?.scope || {};
  $("approvals-list").innerHTML = rows
    .map((approval) => {
      const proposal = proposalSummary(approval);
      const pending = approval.status === "pending";
      return `<article class="approval">
        <div class="approval-head"><span class="approval-title">${esc(approval.title)}</span><span class="chip ${approval.status === "approved" ? "ok" : approval.status === "pending" ? "warn" : "muted"}">${esc(approval.status)}</span></div>
        <dl>
          <dt>operation</dt><dd>${esc(proposal.tool)}</dd>
          <dt>target</dt><dd>${esc(proposal.target)}</dd>
          <dt>why</dt><dd>${esc(proposal.reason)}</dd>
          <dt>evidence</dt><dd>${esc(proposal.evidence || "—")}</dd>
          <dt>expected</dt><dd>${esc(proposal.expected)}</dd>
          <dt>scope</dt><dd>${esc((scope.includes || []).join(", ") || "—")}</dd>
          <dt>impact</dt><dd>${esc(proposal.risk)}</dd>
          <dt>requested</dt><dd>${esc(approval.requested_at || "—")}</dd>
        </dl>
        ${pending ? `<div class="approval-actions"><button class="btn primary" data-approve="${esc(approval.id)}">Approve</button><button class="btn danger" data-reject="${esc(approval.id)}">Reject</button></div>` : ""}
      </article>`;
    })
    .join("");
}

function renderActivity() {
  $("event-count").textContent = `${state.events.length} stored events`;
  $("event-list").innerHTML = state.events.length
    ? state.events
        .slice(-400)
        .reverse()
        .map((event) => {
          const detail = eventDetail(event);
          return `<div class="event"><span class="ts">${esc(event.ts || "")}</span><span class="type">${esc(event.type)}</span><span class="detail" title="${esc(detail)}">${esc(short(detail, 160))}</span></div>`;
        })
        .join("")
    : '<div class="empty">No events recorded.</div>';
}

function renderReports() {
  const rows = state.scan?.reports || [];
  $("reports-list").innerHTML = rows.length
    ? rows
        .map((report, index) => {
          const name = report.path.split("/").pop();
          const format = name.split(".").pop()?.toUpperCase() || "REPORT";
          return `<div class="report"><span class="format">${esc(format)}</span><span class="name" title="${esc(report.path)}">${esc(name)}</span><span class="small muted">${esc(size(report.bytes))}</span><button class="btn ghost" data-report="${index}">Open</button></div>`;
        })
        .join("")
    : '<div class="empty">No reports written yet.</div>';
}

function renderSettings() {
  const scan = state.scan;
  if (!scan) return;
  const ai = state.ai || {};
  const scope = scan.scope || {};
  const rows = [
    ["scan id", scan.id],
    ["target", scan.target],
    ["status", scan.status],
    ["created", scan.created_at || "—"],
    ["authorization", scan.authorization || "—"],
    ["includes", (scope.includes || []).join(", ") || "—"],
    ["excludes", (scope.excludes || []).join(", ") || "none"],
    ["workspace", "local"],
    ["AI operator", ai.enabled ? (ai.configured ? `enabled · ${ai.model || "ready"}` : "enabled · key missing") : "disabled"],
    ["stages", `${scan.progress?.tools_done || 0}/${scan.progress?.tools_total || 0} finished`],
    ["pending approvals", String((scan.approvals || []).filter((row) => row.status === "pending").length)],
  ];
  $("settings-list").innerHTML = rows
    .map(([key, value]) => `<dt>${esc(key)}</dt><dd>${esc(value)}</dd>`)
    .join("");
}

function renderAll() {
  renderHeader();
  renderScanSelect();
  renderOverview();
  renderPipeline();
  renderSurface();
  renderResults();
  renderHistory();
  renderApprovals();
  renderActivity();
  renderReports();
  renderSettings();
}

// ------------------------------------------------------------------ transport

function applySnapshot(payload) {
  state.scan = payload.scan;
  state.ai = payload.ai || {};
  state.surface = payload.surface || { nodes: [], edges: [] };
  state.execution = payload.execution || { nodes: [], edges: [] };
  state.events = payload.events || [];
  if (state.selectedSurface && !state.surface.nodes.some((node) => node.id === state.selectedSurface)) {
    state.selectedSurface = null;
  }
  renderAll();
}

async function loadSnapshot() {
  if (!state.scanId) return;
  try {
    const snapshot = await api(`/api/scans/${encodeURIComponent(state.scanId)}/snapshot`);
    applySnapshot(snapshot);
  } catch (error) {
    setLive(`snapshot failed: ${error.message}`, "err");
  }
}

function scheduleSnapshot() {
  if (document.hidden || state.snapshotTimer) return;
  state.snapshotTimer = setTimeout(async () => {
    state.snapshotTimer = null;
    await loadSnapshot();
  }, 450);
}

function connect() {
  if (!state.scanId) return;
  clearTimeout(state.reconnectTimer);
  const scheme = location.protocol === "https:" ? "wss" : "ws";
  const socket = new WebSocket(`${scheme}://${location.host}/ws/${encodeURIComponent(state.scanId)}`);
  state.socket = socket;
  socket.addEventListener("open", () => {
    state.live = true;
    setLive("live", "ok");
    $("live-text").textContent = "connected to the local server";
  });
  socket.addEventListener("message", (message) => {
    let payload;
    try {
      payload = JSON.parse(message.data);
    } catch {
      return;
    }
    if (payload.type === "snapshot") applySnapshot(payload);
    if (payload.type === "events") {
      const known = new Set(state.events.map((event) => event.seq));
      for (const event of payload.events) if (!known.has(event.seq)) state.events.push(event);
      state.events = state.events.slice(-800);
      if (state.view === "activity") renderActivity();
      if (state.view === "overview") renderOverview();
      scheduleSnapshot();
    }
    if (payload.type === "summary") {
      if (state.scan) {
        state.scan.status = payload.status;
        state.scan.counts = payload.counts;
        renderHeader();
        renderOverview();
      }
      scheduleSnapshot();
    }
  });
  socket.addEventListener("close", () => {
    state.live = false;
    setLive("offline", "err");
    $("live-text").textContent = "reconnecting…";
    state.reconnectTimer = setTimeout(connect, 2500);
  });
  socket.addEventListener("error", () => socket.close());
}

// --------------------------------------------------------------------- wiring

function activateView(view) {
  const item = document.querySelector(`.nav-item[data-view="${view}"]`);
  if (!item) return;
  document.querySelectorAll(".nav-item").forEach((element) => element.classList.remove("active"));
  item.classList.add("active");
  document.querySelectorAll(".view").forEach((element) => element.classList.remove("active"));
  $(`view-${view}`).classList.add("active");
  state.view = view;
  if (view === "pipeline") pipeline?.activate();
  if (view === "surface") {
    bindSurface();
    state.surfaceFit = true;
    renderSurface();
  }
}

function chooseScan(scanId, updateUrl = true) {
  if (!scanId || scanId === state.scanId) return;
  state.scanId = scanId;
  state.selectedSurface = null;
  state.surfaceFit = true;
  if (updateUrl) {
    const url = new URL(location.href);
    url.searchParams.set("scan", scanId);
    history.replaceState(null, "", url);
  }
  state.socket?.close();
  loadSnapshot().then(connect);
  renderScanSelect();
}

document.querySelectorAll(".nav-item").forEach((item) => {
  item.addEventListener("click", () => {
    activateView(item.dataset.view);
    if (location.hash !== `#${item.dataset.view}`) {
      history.replaceState(null, "", `#${item.dataset.view}`);
    }
  });
});
window.addEventListener("hashchange", () => activateView(location.hash.slice(1) || "overview"));

document.querySelectorAll(".subtab").forEach((button) => {
  button.addEventListener("click", () => {
    document.querySelectorAll(".subtab").forEach((other) => other.classList.remove("active"));
    button.classList.add("active");
    state.resultTab = button.dataset.result;
    renderResults();
  });
});

$("scan-select").addEventListener("change", (event) => chooseScan(event.target.value));

$("overview-operation").addEventListener("click", async (event) => {
  const button = event.target.closest("[data-control]");
  if (!button || !state.scanId) return;
  try {
    await post(`/api/scans/${encodeURIComponent(state.scanId)}/control`, { action: button.dataset.control });
    await loadSnapshot();
  } catch (error) {
    $("live-text").textContent = `control failed: ${error.message}`;
  }
});

$("approvals-list").addEventListener("click", async (event) => {
  const approve = event.target.closest("[data-approve]");
  const reject = event.target.closest("[data-reject]");
  if (!approve && !reject) return;
  const id = (approve || reject).dataset.approve || (approve || reject).dataset.reject;
  try {
    await post(`/api/approvals/${encodeURIComponent(id)}`, { decision: approve ? "approve" : "reject" });
    await loadSnapshot();
  } catch (error) {
    $("live-text").textContent = `approval failed: ${error.message}`;
  }
});

$("history-list").addEventListener("click", (event) => {
  const button = event.target.closest("[data-open-scan]");
  if (button) chooseScan(button.dataset.openScan);
});

$("reports-list").addEventListener("click", async (event) => {
  const button = event.target.closest("[data-report]");
  if (!button) return;
  try {
    const data = await api(`/api/reports/${encodeURIComponent(state.scanId)}/${button.dataset.report}`);
    const win = window.open("", "_blank");
    if (win) {
      win.document.title = "RECONX report";
      win.document.body.style.cssText =
        "margin:0;background:#0d1117;color:#e3eaf2;font:12px ui-monospace,monospace;padding:18px;white-space:pre-wrap;";
      win.document.body.textContent = data.text;
    }
  } catch (error) {
    $("live-text").textContent = `report failed: ${error.message}`;
  }
});

$("pipeline-search").addEventListener("input", (event) => pipeline?.setSearch(event.target.value));
$("pipeline-fit").addEventListener("click", () => pipeline?.fit());
$("pipeline-reset").addEventListener("click", () => {
  $("pipeline-search").value = "";
  pipeline?.setSearch("");
  pipeline?.fit();
});
$("surface-search").addEventListener("input", (event) => {
  state.search = event.target.value.trim();
  state.surfaceFit = true;
  renderSurface();
});
$("filter-findings").addEventListener("change", (event) => {
  state.filters.findings = event.target.checked;
  state.surfaceFit = true;
  renderSurface();
});
$("filter-endpoints").addEventListener("change", (event) => {
  state.filters.endpoints = event.target.checked;
  state.surfaceFit = true;
  renderSurface();
});
$("surface-fit").addEventListener("click", () => {
  bindSurface();
  fitSurface();
});
$("surface-export").addEventListener("click", () => {
  const blob = new Blob([JSON.stringify(state.surface, null, 2)], { type: "application/json" });
  const link = document.createElement("a");
  link.href = URL.createObjectURL(blob);
  link.download = `reconx-surface-${state.scanId || "scan"}.json`;
  link.click();
  URL.revokeObjectURL(link.href);
});

setInterval(() => {
  $("clock").textContent = new Date().toISOString().slice(11, 19) + " UTC";
}, 1000);

document.addEventListener("visibilitychange", () => {
  if (!document.hidden) loadSnapshot();
});

window.addEventListener("resize", () => {
  if (state.view === "pipeline") pipeline?.resize();
  if (state.view === "surface") {
    state.surfaceFit = true;
    renderSurface();
  }
});

window.__reconx = { state, get pipeline() { return pipeline; } };

(async function boot() {
  document.body.dataset.scanStatus = "idle";
  try {
    const listing = await api("/api/scans");
    state.scans = listing.scans || [];
    const params = new URLSearchParams(location.search);
    state.scanId = params.get("scan") || listing.active || state.scans[0]?.id || null;
    renderScanSelect();
    if (!state.scanId) {
      renderOverview();
      setLive("waiting for the first scan", "");
      $("scan-target").textContent = "No scans yet — run reconx scan <target>";
      return;
    }
    await loadSnapshot();
    activateView(location.hash.slice(1) || "overview");
    connect();
  } catch (error) {
    setLive(`dashboard error: ${error.message}`, "err");
    $("live-text").textContent = `dashboard error: ${error.message}`;
  }
})();
