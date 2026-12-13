// RECONX local dashboard. All data comes from the local server; nothing is faked.

import { OrbitalGraph, webglAvailable } from "./graph3d.js";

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
  graphMode: localStorage.getItem("reconx-graph-mode") === "2d" ? "2d" : "3d",
  reducedMotion:
    localStorage.getItem("reconx-motion") === "reduced" ||
    (!localStorage.getItem("reconx-motion") && window.matchMedia("(prefers-reduced-motion: reduce)").matches),
};

const WEBGL = webglAvailable();
if (!WEBGL) state.graphMode = "2d";

let surface3D = null;
let execution3D = null;
let activity3D = null;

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

function approvalFor(proposal) {
  const rows = state.scan?.approvals || [];
  return rows.find((row) => {
    const item = row.proposal || {};
    return item.tool === proposal.tool && item.target === proposal.target;
  });
}

function renderAI() {
  const ai = state.ai || {};
  const analysis = ai.analysis;
  $("ai-model").textContent = ai.model ? ai.model : ai.enabled ? "enabled" : "off";
  if (!ai.enabled) {
    $("ai-body").innerHTML = '<div class="empty">AI operator is disabled. Run: reconx ai enable</div>';
    return;
  }
  if (!analysis) {
    $("ai-body").innerHTML = '<div class="empty">No AI analysis is recorded for this scan.</div>';
    return;
  }
  if (analysis.available === false) {
    $("ai-body").innerHTML = `<div class="empty">AI artifact ${esc(analysis.file || "")} is not readable.</div>`;
    return;
  }
  const list = (title, items) =>
    items && items.length
      ? `<div class="ai-block"><div class="ai-title">${esc(title)}</div><ul>${items.map((item) => `<li>${esc(item)}</li>`).join("")}</ul></div>`
      : "";
  const proposals = (analysis.proposals || []).length
    ? `<div class="ai-block"><div class="ai-title">Proposed operations</div>${analysis.proposals
        .map((proposal) => {
          const approval = approvalFor(proposal);
          const status = approval ? approval.status : "not created";
          const cls = status === "approved" ? "ok" : status === "pending" ? "warn" : "muted";
          return `<div class="ai-proposal"><span class="mono">${esc(proposal.tool)}</span><span>${esc(proposal.target)}</span><span class="chip ${cls}">${esc(status)}</span><span class="sub">${esc(proposal.risk)}</span><span class="sub">${esc(short(proposal.reason || "", 90))}</span></div>`;
        })
        .join("")}</div>`
    : '<div class="ai-block"><div class="ai-title">Proposed operations</div><div class="empty">none</div></div>';
  const meta = [analysis.model || ai.model, analysis.followup ? "follow-up" : "first pass"]
    .filter(Boolean)
    .join(" · ");
  $("ai-body").innerHTML = `
    <p class="ai-summary">${esc(analysis.summary || "(no summary)")}</p>
    <div class="ai-meta small muted">${esc(meta)} · evidence ${esc(analysis.evidence?.sha256?.slice(0, 12) || "—")}</div>
    ${list("Observations", analysis.observations)}
    ${list("Gaps", analysis.gaps)}
    ${list("Tool failures", analysis.tool_failures)}
    ${list("Next steps", analysis.next_steps)}
    ${proposals}`;
}

function renderExecution() {
  const nodes = state.execution.nodes;
  renderExecutionGraph();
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

function renderExecutionGraph() {
  const legend = $("execution-legend");
  if (legend && !legend.dataset.ready) {
    const items = [
      ["#2f8f7a", "completed"],
      ["#3fa9c9", "running"],
      ["#c4923f", "awaiting approval"],
      ["#c24a42", "failed"],
      ["#596a76", "pending"],
    ];
    legend.innerHTML = items
      .map(([tone, label]) => `<span class="legend-item"><i style="background:${tone}"></i>${esc(label)}</span>`)
      .join("");
    legend.dataset.ready = "1";
  }
  const host = $("execution-graph");
  if (!host) return;
  if (!WEBGL) {
    host.innerHTML = '<div class="graph3d-fallback">WebGL is not available. The stage list below shows the same workflow.</div>';
    $("execution-stats").textContent = "2D fallback";
    return;
  }
  const graph = ensureExecution3D();
  graph.setReducedMotion(state.reducedMotion);
  graph.setActive(state.view === "execution");
  graph.resize();
  graph.setData(state.execution);
  const stats = graph.stats();
  $("execution-stats").textContent = `${state.execution.nodes.length} stages · ${state.execution.edges.length} links · ${stats.fps} fps`;
}

let liveRefreshTimer = null;

function scheduleLiveRefresh() {
  if (!state.scanId || document.hidden || liveRefreshTimer) return;
  liveRefreshTimer = setTimeout(async () => {
    liveRefreshTimer = null;
    try {
      const base = `/api/scans/${encodeURIComponent(state.scanId)}`;
      const [scan, surface, execution] = await Promise.all([
        fetch(base).then((response) => (response.ok ? response.json() : null)),
        fetch(`${base}/graph`).then((response) => (response.ok ? response.json() : null)),
        fetch(`${base}/execution`).then((response) => (response.ok ? response.json() : null)),
      ]);
      if (scan) state.scan = scan;
      if (surface) state.surface = surface;
      if (execution) state.execution = execution;
      renderHeader();
      renderOverview();
      renderFindings();
      renderAssets();
      renderApprovals();
      renderExecution();
      renderActivityGraph();
      drawGraph();
    } catch {
      // A later event retries with the next snapshot.
    }
  }, 900);
}

function renderActivityGraph() {
  const host = $("activity-graph");
  if (!host) return;
  const last = state.events[state.events.length - 1];
  $("activity-note").textContent = last
    ? `last event ${last.ts || ""} · ${state.surface.nodes.length} nodes`
    : "no events in this snapshot";
  if (!WEBGL) {
    host.innerHTML = '<div class="graph3d-fallback">WebGL is not available. The event list below shows live activity.</div>';
    return;
  }
  const graph = ensureActivity3D();
  graph.setReducedMotion(state.reducedMotion);
  graph.setActive(state.view === "activity");
  graph.resize();
  graph.setData(graphData(false));
  if (state.selected) graph.select(state.selected);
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
  renderAI();
  renderExecution();
  renderActivityGraph();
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

function visibleNodes(applySearch = true) {
  return state.surface.nodes.filter((node) => {
    if (node.kind === "finding" && !state.filters.findings) return false;
    if (node.kind === "endpoint" && !state.filters.endpoints) return false;
    if (applySearch && state.search) {
      const needle = state.search.toLowerCase();
      return node.label.toLowerCase().includes(needle) || node.kind.includes(needle);
    }
    return true;
  });
}

function graphData(applySearch = false) {
  const nodes = visibleNodes(applySearch);
  const allowed = new Set(nodes.map((node) => node.id));
  return {
    nodes,
    edges: state.surface.edges.filter((edge) => allowed.has(edge.source) && allowed.has(edge.target)),
  };
}

function make3D(hostId, mode, onSelect) {
  if (!WEBGL) return null;
  return new OrbitalGraph($(hostId), { mode, onSelect, reducedMotion: state.reducedMotion });
}

function selectFromGraph(id) {
  if (id == null) clearSelection();
  else selectNode(id, { fromGraph: true });
}

function ensureSurface3D() {
  if (!surface3D && WEBGL) surface3D = make3D("graph3d", "surface", selectFromGraph);
  return surface3D;
}

function ensureExecution3D() {
  if (!execution3D && WEBGL) execution3D = make3D("execution-graph", "execution", () => {});
  return execution3D;
}

function ensureActivity3D() {
  if (!activity3D && WEBGL) activity3D = make3D("activity-graph", "surface", selectFromGraph);
  return activity3D;
}

function updateGraphStats() {
  if (!surface3D) return;
  const stats = surface3D.stats();
  const el = $("graph3d-stats");
  if (el) el.textContent = `${stats.fps} fps · ${stats.drawCalls} calls · ${stats.triangles.toLocaleString()} tris`;
}

function graphModeLabel() {
  const button = $("graph-mode");
  button.textContent = state.graphMode === "3d" ? "3D" : "2D";
  button.setAttribute("aria-pressed", state.graphMode === "3d" ? "true" : "false");
  button.disabled = !WEBGL;
  button.title = WEBGL ? "Switch between 3D and 2D" : "WebGL is not available; using 2D";
  const motion = $("graph-motion");
  motion.textContent = state.reducedMotion ? "Motion: reduced" : "Motion: full";
  motion.setAttribute("aria-pressed", state.reducedMotion ? "true" : "false");
  document.body.classList.toggle("reduced-motion", state.reducedMotion);
  if (!WEBGL) {
    $("graph3d-fallback").hidden = false;
    $("graph3d-fallback").textContent = "WebGL is not available. Showing the 2D graph.";
  }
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
  graphModeLabel();
  const host = $("graph3d");
  if (WEBGL && state.graphMode === "3d") {
    host.hidden = false;
    svg.setAttribute("hidden", "");
    $("minimap").setAttribute("hidden", "");
    const graph = ensureSurface3D();
    graph.setActive(true);
    graph.resize();
    graph.setReducedMotion(state.reducedMotion);
    const data = graphData(false);
    graph.setData(data);
    graph.setSearch(state.search);
    if (state.selected) graph.select(state.selected);
    $("graph-count").textContent = `${data.nodes.length} nodes · ${data.edges.length} edges`;
    updateGraphStats();
    return;
  }
  host.hidden = true;
  svg.removeAttribute("hidden");
  $("minimap").removeAttribute("hidden");
  surface3D?.setActive(false);
  drawGraphSvg();
}

function drawGraphSvg() {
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

function clearSelection() {
  state.selected = null;
  surface3D?.select(null);
  const detail = $("detail");
  if (detail) detail.innerHTML = '<p class="muted small">Select a node to inspect it.</p>';
}

function selectNode(id, opts = {}) {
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
  if (opts.fromGraph) return;
  surface3D?.select(id);
  activity3D?.select(id);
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
    if (payload.type === "events") {
      payload.events.forEach(applyEvent);
      activity3D?.notifyActivity();
      scheduleLiveRefresh();
    }
    if (payload.type === "summary") {
      if (state.scan && payload.counts) {
        state.scan.counts = payload.counts;
        state.scan.status = payload.status;
        renderHeader();
        renderOverview();
      }
      scheduleLiveRefresh();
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
  surface3D?.setActive(view === "surface");
  execution3D?.setActive(view === "execution");
  activity3D?.setActive(view === "activity");
  if (view === "surface") drawGraph();
  if (view === "execution") renderExecutionGraph();
  if (view === "activity") renderActivityGraph();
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
  surface3D?.setSearch(state.search);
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
$("graph-mode").addEventListener("click", () => {
  if (!WEBGL) return;
  state.graphMode = state.graphMode === "3d" ? "2d" : "3d";
  localStorage.setItem("reconx-graph-mode", state.graphMode);
  drawGraph();
});
$("graph-motion").addEventListener("click", () => {
  state.reducedMotion = !state.reducedMotion;
  localStorage.setItem("reconx-motion", state.reducedMotion ? "reduced" : "full");
  surface3D?.setReducedMotion(state.reducedMotion);
  execution3D?.setReducedMotion(state.reducedMotion);
  activity3D?.setReducedMotion(state.reducedMotion);
  graphModeLabel();
});
$("graph-reset").addEventListener("click", () => {
  state.viewport = { x: 0, y: 0, k: 1 };
  state.search = "";
  state.selected = null;
  $("graph-search").value = "";
  surface3D?.resetLayout();
  surface3D?.setSearch("");
  drawGraph();
});
$("graph-fit").addEventListener("click", () => {
  if (surface3D && state.graphMode === "3d" && WEBGL) {
    surface3D.fit();
    return;
  }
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

window.__reconx = {
  state,
  get surface3D() { return surface3D; },
  get execution3D() { return execution3D; },
  get activity3D() { return activity3D; },
  webgl: WEBGL,
};

window.addEventListener("resize", () => {
  surface3D?.resize();
  execution3D?.resize();
  activity3D?.resize();
});

window.addEventListener("beforeunload", () => {
  surface3D?.dispose();
  execution3D?.dispose();
  activity3D?.dispose();
});

setInterval(() => {
  if (state.view === "surface") updateGraphStats();
  if (state.view === "execution" && execution3D) {
    const stats = execution3D.stats();
    $("execution-stats").textContent = `${state.execution.nodes.length} stages · ${state.execution.edges.length} links · ${stats.fps} fps`;
  }
}, 2000);

(async function boot() {
  graphModeLabel();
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
