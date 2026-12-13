// RECONX local dashboard. All data comes from the local server; nothing is faked.

const TOKEN = document.body.dataset.token;
const $ = (id) => document.getElementById(id);

const state = {
  scanId: null,
  scan: null,
  surface: { nodes: [], edges: [] },
  execution: { nodes: [], edges: [] },
  events: [],
  selected: null,
  view: "overview",
  socket: null,
  filters: { findings: true, endpoints: true },
  search: "",
  viewport: { x: 0, y: 0, k: 1 },
  pendingFit: true,
};

const KIND_COLOR = {
  target: "#3b82f6",
  domain: "#3b82f6",
  subdomain: "#4299d1",
  ip: "#22a06b",
  service: "#d69e36",
  technology: "#9aa7b5",
  certificate: "#687586",
  endpoint: "#5b7fa6",
  finding: "#d9534f",
};

const SEVERITY_COLOR = {
  critical: "#d9534f",
  high: "#d9534f",
  medium: "#d69e36",
  low: "#4299d1",
  info: "#687586",
};

function color(node) {
  if (node.kind === "finding") return SEVERITY_COLOR[node.severity] || "#d9534f";
  return KIND_COLOR[node.kind] || "#687586";
}

function statusClass(status) {
  if (["running", "awaiting_approval"].includes(status)) return "run";
  if (status === "completed") return "ok";
  if (["failed", "cancelled"].includes(status)) return "err";
  if (status === "paused") return "warn";
  return "muted";
}

function esc(value) {
  return String(value ?? "").replace(/[&<>"']/g, (c) =>
    ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]),
  );
}

function short(text, limit = 80) {
  const value = String(text ?? "");
  return value.length > limit ? value.slice(0, limit - 1) + "…" : value;
}

function size(bytes) {
  const value = Number(bytes || 0);
  if (value < 1024) return `${value} B`;
  if (value < 1024 * 1024) return `${(value / 1024).toFixed(1)} KB`;
  return `${(value / (1024 * 1024)).toFixed(1)} MB`;
}

function baseName(path) {
  return String(path ?? "").split("/").pop();
}

function reportFormat(item) {
  const name = String(item.path || "").toLowerCase();
  if (name.endsWith(".json")) return "JSON";
  if (name.endsWith(".html")) return "HTML";
  if (name.endsWith(".md")) return "Markdown";
  return item.mime || "report";
}

// --------------------------------------------------------------------- render

function renderHeader() {
  const scan = state.scan;
  if (!scan) return;
  $("scan-id").textContent = scan.id;
  $("scan-target").textContent = scan.target;
  const chip = $("scan-status");
  chip.textContent = scan.status;
  chip.className = `chip ${statusClass(scan.status)}`;
  const tools = scan.tools || [];
  const ai = state.ai || {};
  const aiChip = $("ai-status");
  aiChip.textContent = ai.enabled ? (ai.configured ? `ai · ${ai.model || "ready"}` : "ai · needs key") : "ai · off";
  aiChip.className = `chip ${ai.enabled && ai.configured ? "ok" : "muted"}`;
  $("tool-summary").textContent = `${tools.length} tools · ${scan.progress.percent}%`;
  $("approval-count").textContent = String((scan.approvals || []).filter((a) => a.status === "pending").length);
}

function metric(label, value, cls = "") {
  return `<div class="metric"><div class="label">${esc(label)}</div><div class="value ${cls}">${esc(value)}</div></div>`;
}

function renderOverview() {
  const scan = state.scan;
  if (!scan) return;
  const c = scan.counts || {};
  $("metrics").innerHTML = [
    metric("Assets", c.assets ?? 0),
    metric("Endpoints", c.endpoints ?? 0),
    metric("Findings", c.findings ?? 0, c.findings ? "warn" : ""),
    metric("Executions", c.executions ?? 0),
    metric("Events", c.events ?? 0),
    metric("Duration", scan.duration != null ? `${scan.duration}s` : "—"),
  ].join("");

  const stages = (scan.tools || []).map((tool) => {
    const cls =
      tool.status === "completed" ? "done" : tool.status === "failed" || tool.status === "timed_out" ? "fail" : tool.status === "running" ? "run" : "";
    const mark = cls === "done" ? "✓" : cls === "fail" ? "✕" : cls === "run" ? "●" : "·";
    const meta = tool.duration != null ? `${tool.duration}s` : tool.status;
    return `<div class="stage ${cls}"><span class="mark">${mark}</span><span class="name">${esc(tool.adapter)}</span><span class="meta">${esc(meta)}</span></div>`;
  });
  $("pipeline").innerHTML = stages.length ? stages.join("") : '<div class="empty">no tool executions recorded</div>';
  $("pipeline-progress").textContent = `${scan.progress.tools_done}/${scan.progress.tools_total} done`;

  const sev = scan.findings_by_severity || {};
  const order = ["critical", "high", "medium", "low", "info"];
  $("severity").innerHTML = order
    .map((key) => `<div class="sev ${key}"><div class="n">${sev[key] || 0}</div><div class="k">${key}</div></div>`)
    .join("");

  document.querySelectorAll("[data-control]").forEach((button) => {
    button.disabled = !scan.counts || Boolean(scan.finished_at);
  });
}

function renderExecution() {
  const nodes = state.execution.nodes;
  if (!nodes.length) {
    $("execution-list").innerHTML = '<div class="empty">no workflow nodes recorded for this scan</div>';
    return;
  }
  $("execution-list").innerHTML = nodes
    .map((node) => {
      const deps = (node.depends_on || []).map((dep) => String(dep).split("@")[0]);
      const label = deps.length ? `${node.kind} · after ${deps.join(", ")}` : node.kind;
      return `<div class="exec"><span class="tool">${esc(node.label)}</span><span class="lab" title="${esc(label)}">${esc(short(label, 56))}</span><span class="st ${esc(node.status)}">${esc(node.status)}</span><span class="meta small muted">${esc(node.execution_id ? short(node.execution_id, 14) : "—")}</span></div>`;
    })
    .join("");
}

function renderEvents() {
  $("event-count").textContent = `${state.events.length} events`;
  $("event-list").innerHTML = state.events
    .slice(-400)
    .reverse()
    .map((event) => {
      const detail = Object.entries(event.payload || {})
        .slice(0, 4)
        .map(([key, value]) => `${key}=${typeof value === "object" ? JSON.stringify(value) : value}`)
        .join(" ");
      return `<div class="event"><span class="ts">${esc(event.ts || "")}</span><span class="type">${esc(event.type)}</span><span class="detail" title="${esc(detail)}">${esc(short(detail, 160))}</span></div>`;
    })
    .join("");
}

function renderFindings() {
  // Findings are reported as observations until an operator confirms them.
  const rows = state.surface.nodes.filter((node) => node.kind === "finding");
  $("findings-list").innerHTML = rows.length
    ? rows
        .map(
          (node) => `<div class="row"><span class="key">${esc(node.label)}</span><span class="sub">${esc(node.source || "—")}</span><span class="sub">${esc(node.status || "observed")}</span><span class="chip ${node.severity === "high" || node.severity === "critical" ? "err" : "muted"}">${esc(node.severity || "info")}</span></div>`,
        )
        .join("")
    : '<div class="empty">no findings recorded</div>';
}

function renderAssets() {
  const kinds = new Set(["target", "domain", "subdomain", "ip", "service", "technology", "certificate"]);
  const rows = state.surface.nodes.filter((node) => kinds.has(node.kind));
  $("asset-count").textContent = `${rows.length} assets`;
  $("assets-list").innerHTML = rows.length
    ? rows
        .map(
          (node) => `<div class="row"><span class="key">${esc(node.label)}</span><span class="sub">${esc(node.kind)}</span><span class="sub">${esc(node.source || "—")}</span><span class="sub">${esc(node.first_seen || "—")}</span></div>`,
        )
        .join("")
    : '<div class="empty">no assets recorded</div>';
}

function renderEvidence() {
  const rows = state.scan?.artifacts || [];
  $("evidence-list").innerHTML = rows.length
    ? rows
        .map(
          (item) => `<div class="row"><span class="key">${esc(baseName(item.path))}</span><span class="sub">${esc(item.kind)}</span><span class="sub" title="${esc(item.path)}">${esc(size(item.bytes))} · sha256 ${esc(short(item.sha256 || "—", 12))}</span><span class="sub mono">${esc(short(item.path, 30))}</span></div>`,
        )
        .join("")
    : '<div class="empty">no evidence written</div>';
}

function renderSettings() {
  const scan = state.scan;
  if (!scan) return;
  const ai = state.ai || {};
  const tools = scan.tools || [];
  const rows = [
    ["dashboard", `${location.host} (local only)`],
    ["scan id", scan.id],
    ["target", scan.target],
    ["authorization", scan.authorization || "—"],
    ["AI operator", ai.enabled ? (ai.configured ? `enabled · ${ai.model || "ready"}` : "enabled · key missing") : "disabled"],
    ["tools recorded", String(tools.length)],
    ["tools complete", `${scan.progress.tools_done}/${scan.progress.tools_total}`],
    ["pending approvals", String((scan.approvals || []).filter((row) => row.status === "pending").length)],
  ];
  $("settings-list").innerHTML = rows
    .map(([key, value]) => `<div class="row"><span class="key">${esc(key)}</span><span class="sub">${esc(value)}</span></div>`)
    .join("");
}

function describeProposal(proposal) {
  if (!proposal || !Object.keys(proposal).length) return "no details";
  const parts = [];
  if (proposal.tool) parts.push(`tool ${proposal.tool}`);
  if (proposal.target) parts.push(`target ${proposal.target}`);
  if (proposal.risk) parts.push(`risk ${proposal.risk}`);
  if (proposal.reason) parts.push(proposal.reason);
  if (proposal.error) parts.push(`error: ${proposal.error}`);
  return parts.length ? parts.join(" · ") : JSON.stringify(proposal);
}

function renderApprovals() {
  const rows = state.scan?.approvals || [];
  if (!rows.length) {
    $("approvals-list").innerHTML = '<div class="empty">no approvals requested</div>';
    return;
  }
  $("approvals-list").innerHTML = rows
    .map((approval) => {
      const pending = approval.status === "pending";
      const buttons = pending
        ? `<span><button class="btn" data-approve="${esc(approval.id)}">Approve</button> <button class="btn danger" data-reject="${esc(approval.id)}">Reject</button></span>`
        : `<span class="chip ${approval.status === "approved" ? "ok" : "muted"}">${esc(approval.status)}</span>`;
      return `<div class="row"><span class="key">${esc(approval.title)}</span><span class="sub" title="${esc(describeProposal(approval.proposal))}">${esc(short(describeProposal(approval.proposal), 70))}</span><span class="sub">${esc(approval.requested_at || "")}</span>${buttons}</div>`;
    })
    .join("");
}

function renderReports() {
  const rows = state.scan?.reports || [];
  if (!rows.length) {
    $("reports-list").innerHTML = '<div class="empty">no reports written yet</div>';
    return;
  }
  $("reports-list").innerHTML = rows
    .map(
      (report, index) => `<div class="row"><span class="key">${esc(reportFormat(report))}</span><span class="sub" title="${esc(report.path)}">${esc(baseName(report.path))}</span><span class="sub">${esc(size(report.bytes))}</span><span><a class="btn ghost" href="#" data-report="${index}">View</a></span></div>`,
    )
    .join("");
}

function renderAll() {
  renderHeader();
  renderOverview();
  renderExecution();
  renderEvents();
  renderFindings();
  renderAssets();
  renderEvidence();
  renderApprovals();
  renderReports();
  renderSettings();
  drawGraph();
}

// ---------------------------------------------------------------------- graph

function visibleNodes() {
  return state.surface.nodes.filter((node) => {
    if (node.kind === "finding" && !state.filters.findings) return false;
    if (node.kind === "endpoint" && !state.filters.endpoints) return false;
    if (state.search) {
      const needle = state.search.toLowerCase();
      return node.label.toLowerCase().includes(needle) || node.kind.includes(needle);
    }
    return true;
  });
}

function layout(nodes) {
  const byId = new Map(nodes.map((node) => [node.id, node]));
  const adj = new Map(nodes.map((node) => [node.id, []]));
  state.surface.edges.forEach((edge) => {
    if (adj.has(edge.source) && adj.has(edge.target)) {
      adj.get(edge.source).push(edge.target);
      adj.get(edge.target).push(edge.source);
    }
  });
  const root = nodes.find((node) => node.kind === "target") || nodes[0];
  const depth = new Map();
  if (root) depth.set(root.id, 0);
  const queue = root ? [root.id] : [];
  while (queue.length) {
    const current = queue.shift();
    for (const next of adj.get(current) || []) {
      if (!depth.has(next)) {
        depth.set(next, depth.get(current) + 1);
        queue.push(next);
      }
    }
  }
  let maxDepth = 1;
  depth.forEach((value) => (maxDepth = Math.max(maxDepth, value)));
  const rings = new Map();
  nodes.forEach((node) => {
    if (!depth.has(node.id)) depth.set(node.id, maxDepth + 1);
    const d = depth.get(node.id);
    if (!rings.has(d)) rings.set(d, []);
    rings.get(d).push(node);
  });
  const positions = new Map();
  const width = 1600;
  const height = 900;
  const cx = width / 2;
  const cy = height / 2;
  for (const [d, group] of [...rings.entries()].sort((a, b) => a[0] - b[0])) {
    if (d === 0) {
      group.forEach((node) => positions.set(node.id, { x: cx, y: cy }));
      continue;
    }
    const radius = Math.min(120 + d * 150, Math.min(width, height) / 2 - 40);
    group
      .slice()
      .sort((a, b) => String(a.label).localeCompare(String(b.label)))
      .forEach((node, index) => {
        const angle = (2 * Math.PI * index) / group.length + d * 0.35;
        const jitter = ((index % 3) - 1) * 22;
        positions.set(node.id, {
          x: cx + Math.cos(angle) * (radius + jitter),
          y: cy + Math.sin(angle) * (radius + jitter) * 0.72,
        });
      });
  }
  return { positions, byId };
}

function drawGraph() {
  const svg = $("graph");
  if (!svg) return;
  const nodes = visibleNodes();
  const allowed = new Set(nodes.map((node) => node.id));
  const edges = state.surface.edges.filter((edge) => allowed.has(edge.source) && allowed.has(edge.target));
  const { positions } = layout(nodes);
  const { x, y, k } = state.viewport;

  const parts = [`<g id="viewport" transform="translate(${x},${y}) scale(${k})">`];
  for (const edge of edges) {
    const a = positions.get(edge.source);
    const b = positions.get(edge.target);
    if (!a || !b) continue;
    parts.push(`<line class="edge" x1="${a.x}" y1="${a.y}" x2="${b.x}" y2="${b.y}"></line>`);
  }
  const showLabels = nodes.length <= 60 || k > 0.35;
  for (const node of nodes) {
    const point = positions.get(node.id);
    if (!point) continue;
    const radius = node.kind === "target" ? 12 : node.kind === "subdomain" ? 7 : 5;
    const selected = state.selected === node.id ? " selected" : "";
    // The group is already translated to the node position, so the label uses
    // local coordinates. Adding point.x/y here would place it off-canvas.
    const label = showLabels || node.kind === "target" || selected
      ? `<text x="${radius + 4}" y="3">${esc(short(node.label, 32))}</text>`
      : "";
    parts.push(
      `<g class="node${selected}" data-id="${esc(node.id)}" transform="translate(${point.x},${point.y})"><circle r="${radius}" fill="${color(node)}" stroke="#0b0f14"></circle>${label}</g>`,
    );
  }
  parts.push("</g>");
  svg.setAttribute("viewBox", "0 0 1600 900");
  svg.innerHTML = parts.join("");
  $("graph-count").textContent = `${nodes.length} nodes · ${edges.length} edges`;

  drawMinimap(nodes, positions);

  if (state.pendingFit && nodes.length) {
    let minX = Infinity, minY = Infinity, maxX = -Infinity, maxY = -Infinity;
    positions.forEach((point) => {
      minX = Math.min(minX, point.x); minY = Math.min(minY, point.y);
      maxX = Math.max(maxX, point.x); maxY = Math.max(maxY, point.y);
    });
    const boxW = Math.max(maxX - minX, 80);
    const boxH = Math.max(maxY - minY, 80);
    const scale = Math.min(1.5, Math.min(1500 / boxW, 820 / boxH));
    state.viewport = {
      k: scale,
      x: 800 - ((minX + maxX) / 2) * scale,
      y: 450 - ((minY + maxY) / 2) * scale,
    };
    state.pendingFit = false;
    const group = svg.querySelector("#viewport");
    if (group) group.setAttribute("transform", `translate(${state.viewport.x},${state.viewport.y}) scale(${state.viewport.k})`);
  }

  svg.querySelectorAll(".node").forEach((element) => {
    element.addEventListener("click", (event) => {
      event.stopPropagation();
      selectNode(element.dataset.id);
    });
  });
}

function drawMinimap(nodes, positions) {
  const mini = $("minimap");
  if (!mini) return;
  const W = 180;
  const H = 110;
  const pad = 10;
  if (!nodes.length) {
    mini.innerHTML = "";
    return;
  }
  let minX = Infinity, minY = Infinity, maxX = -Infinity, maxY = -Infinity;
  positions.forEach((point) => {
    minX = Math.min(minX, point.x); minY = Math.min(minY, point.y);
    maxX = Math.max(maxX, point.x); maxY = Math.max(maxY, point.y);
  });
  const spanX = Math.max(maxX - minX, 1);
  const spanY = Math.max(maxY - minY, 1);
  const scale = Math.min((W - pad * 2) / spanX, (H - pad * 2) / spanY);
  const ox = (W - spanX * scale) / 2;
  const oy = (H - spanY * scale) / 2;
  const parts = nodes
    .map((node) => {
      const point = positions.get(node.id);
      if (!point) return "";
      const x = ox + (point.x - minX) * scale;
      const y = oy + (point.y - minY) * scale;
      return `<circle cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="${node.kind === "target" ? 2.6 : 1.6}" fill="${color(node)}"></circle>`;
    })
    .join("");
  mini.setAttribute("viewBox", `0 0 ${W} ${H}`);
  mini.innerHTML = parts;
}

function renderLegend() {
  const legend = $("graph-legend");
  if (!legend || legend.dataset.ready) return;
  const items = [
    ["target", "target"],
    ["subdomain", "subdomain"],
    ["ip", "ip"],
    ["service", "service"],
    ["technology", "tech"],
    ["endpoint", "endpoint"],
    ["finding", "finding"],
  ];
  legend.innerHTML = items
    .map(([kind, label]) => `<span class="legend-item"><i style="background:${KIND_COLOR[kind]}"></i>${esc(label)}</span>`)
    .join("");
  legend.dataset.ready = "1";
}

function selectNode(id) {
  const node = state.surface.nodes.find((item) => item.id === id);
  if (!node) return;
  state.selected = id;
  const rows = [
    ["type", node.kind],
    ["value", node.label],
    ["source", node.source || "—"],
    ["first seen", node.first_seen || "—"],
    ...(node.status_code != null ? [["http status", node.status_code]] : []),
    ...(node.severity ? [["severity", node.severity]] : []),
    ...(node.status ? [["status", node.status]] : []),
    ...Object.entries(node.data || {})
      .filter(([key]) => !["url", "raw"].includes(key))
      .slice(0, 8)
      .map(([key, value]) => [key, typeof value === "object" ? JSON.stringify(value) : value]),
  ];
  $("detail").innerHTML = `<h3>Selected node</h3><dl>${rows
    .map(([key, value]) => `<dt>${esc(key)}</dt><dd>${esc(short(value, 120))}</dd>`)
    .join("")}</dl>`;
  drawGraph();
}

// ------------------------------------------------------------------ transport

async function post(path, body) {
  const response = await fetch(path, {
    method: "POST",
    headers: { "content-type": "application/json", "x-reconx-token": TOKEN },
    body: JSON.stringify(body),
  });
  if (!response.ok) throw new Error(`HTTP ${response.status}`);
  return response.json();
}

function applySnapshot(payload) {
  state.scan = payload.scan;
  state.ai = payload.ai || {};
  state.pendingFit = true;
  state.surface = payload.surface;
  state.execution = payload.execution;
  state.events = payload.events || [];
  renderAll();
}

function applyEvent(event) {
  if (state.events.some((item) => item.seq === event.seq)) return;
  state.events.push(event);
  if (state.events.length > 800) state.events = state.events.slice(-800);
  const active = document.querySelector(".view.active")?.id;
  if (active === "view-activity") renderEvents();
  $("live-text").textContent = `${event.type} · ${event.ts || ""}`;
}

function connect() {
  if (!state.scanId) {
    setTimeout(connect, 2000);
    return;
  }
  const scheme = location.protocol === "https:" ? "wss" : "ws";
  const socket = new WebSocket(`${scheme}://${location.host}/ws/${encodeURIComponent(state.scanId)}`);
  state.socket = socket;
  socket.addEventListener("open", () => {
    $("live-dot").className = "live-dot on";
    $("live-status").textContent = "live";
    $("live-text").textContent = "connected to the local server";
  });
  socket.addEventListener("message", (message) => {
    const payload = JSON.parse(message.data);
    if (payload.type === "snapshot") applySnapshot(payload);
    if (payload.type === "events") payload.events.forEach(applyEvent);
    if (payload.type === "summary") {
      if (state.scan && payload.counts) {
        state.scan.counts = payload.counts;
        state.scan.status = payload.status;
        renderHeader();
        renderOverview();
      }
    }
  });
  socket.addEventListener("close", () => {
    $("live-dot").className = "live-dot off";
    $("live-status").textContent = "offline";
    setTimeout(connect, 2500);
  });
}

// ---------------------------------------------------------------------- wiring

function activateView(view) {
  const item = document.querySelector(`.nav-item[data-view="${view}"]`);
  if (!item) return;
  document.querySelectorAll(".nav-item").forEach((other) => other.classList.remove("active"));
  item.classList.add("active");
  document.querySelectorAll(".view").forEach((element) => element.classList.remove("active"));
  $(`view-${view}`).classList.add("active");
  state.view = view;
  if (view === "surface") drawGraph();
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

$("graph-search").addEventListener("input", (event) => {
  state.search = event.target.value.trim();
  drawGraph();
});
$("filter-findings").addEventListener("change", (event) => {
  state.filters.findings = event.target.checked;
  drawGraph();
});
$("filter-endpoints").addEventListener("change", (event) => {
  state.filters.endpoints = event.target.checked;
  drawGraph();
});
$("graph-reset").addEventListener("click", () => {
  state.viewport = { x: 0, y: 0, k: 1 };
  state.search = "";
  $("graph-search").value = "";
  drawGraph();
});
$("graph-fit").addEventListener("click", () => {
  state.pendingFit = true;
  drawGraph();
});
$("graph-export").addEventListener("click", () => {
  const blob = new Blob([JSON.stringify({ nodes: visibleNodes(), edges: state.surface.edges }, null, 2)], {
    type: "application/json",
  });
  const link = document.createElement("a");
  link.href = URL.createObjectURL(blob);
  link.download = `reconx-graph-${state.scanId}.json`;
  link.click();
  URL.revokeObjectURL(link.href);
});

document.querySelectorAll("[data-control]").forEach((button) => {
  button.addEventListener("click", async () => {
    try {
      await post(`/api/scans/${encodeURIComponent(state.scanId)}/control`, { action: button.dataset.control });
    } catch (error) {
      $("live-text").textContent = `control failed: ${error.message}`;
    }
  });
});

$("approvals-list").addEventListener("click", async (event) => {
  const approve = event.target.closest("[data-approve]");
  const reject = event.target.closest("[data-reject]");
  if (!approve && !reject) return;
  const id = (approve || reject).dataset.approve || (approve || reject).dataset.reject;
  try {
    await post(`/api/approvals/${encodeURIComponent(id)}`, { decision: approve ? "approve" : "reject" });
    state.scan = await (await fetch(`/api/scans/${encodeURIComponent(state.scanId)}`)).json();
    renderAll();
  } catch (error) {
    $("live-text").textContent = `approval failed: ${error.message}`;
  }
});

$("reports-list").addEventListener("click", async (event) => {
  const link = event.target.closest("[data-report]");
  if (!link) return;
  event.preventDefault();
  try {
    const data = await (await fetch(`/api/reports/${encodeURIComponent(state.scanId)}/${link.dataset.report}`)).json();
    const win = window.open("", "_blank");
    if (win) {
      win.document.title = "RECONX report";
      win.document.body.style.cssText = "margin:0;background:#0b0f14;color:#e6edf3;font:12px ui-monospace,monospace;padding:18px;white-space:pre-wrap;";
      win.document.body.textContent = data.text;
    }
  } catch (error) {
    $("live-text").textContent = `report failed: ${error.message}`;
  }
});

// pan and zoom
(() => {
  const svg = $("graph");
  let dragging = false;
  let origin = { x: 0, y: 0 };
  svg.addEventListener("mousedown", (event) => {
    dragging = true;
    svg.classList.add("dragging");
    origin = { x: event.clientX - state.viewport.x, y: event.clientY - state.viewport.y };
  });
  window.addEventListener("mousemove", (event) => {
    if (!dragging) return;
    state.viewport.x = event.clientX - origin.x;
    state.viewport.y = event.clientY - origin.y;
    const group = svg.querySelector("#viewport");
    if (group) group.setAttribute("transform", `translate(${state.viewport.x},${state.viewport.y}) scale(${state.viewport.k})`);
  });
  window.addEventListener("mouseup", () => {
    dragging = false;
    svg.classList.remove("dragging");
  });
  svg.addEventListener(
    "wheel",
    (event) => {
      event.preventDefault();
      const factor = event.deltaY < 0 ? 1.12 : 0.89;
      state.viewport.k = Math.min(4, Math.max(0.35, state.viewport.k * factor));
      const group = svg.querySelector("#viewport");
      if (group) group.setAttribute("transform", `translate(${state.viewport.x},${state.viewport.y}) scale(${state.viewport.k})`);
    },
    { passive: false },
  );
})();

setInterval(() => {
  $("clock").textContent = new Date().toISOString().slice(11, 19) + " UTC";
}, 1000);

(async function boot() {
  const params = new URLSearchParams(location.search);
  const scans = await (await fetch("/api/scans")).json();
  state.scanId = params.get("scan") || scans.active || scans.scans[0]?.id || null;
  const select = $("scan-select");
  if (select) {
    select.innerHTML = scans.scans
      .map((item) => `<option value="${esc(item.id)}">${esc(item.target)} · ${esc(item.status)}</option>`)
      .join("");
    if (state.scanId) select.value = state.scanId;
    select.addEventListener("change", () => {
      const url = new URL(location.href);
      url.searchParams.set("scan", select.value);
      location.href = url.toString();
    });
  }
  if (!scans.scans.length) {
    $("scan-target").textContent = "no scans yet — run reconx scan <target>";
    $("live-text").textContent = "waiting for the first scan";
    $("scan-status").textContent = "empty";
    return;
  }
  activateView(location.hash.slice(1) || "overview");
  renderLegend();
  connect();
})();
