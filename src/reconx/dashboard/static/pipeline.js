// Lightweight 2D execution pipeline. SVG and persisted workflow rows only.

const NS = "http://www.w3.org/2000/svg";
const NODE_W = 220;
const NODE_H = 74;
const COL_GAP = 270;
const ROW_GAP = 88;

const SHORT = {
  subfinder: "SF",
  dnsx: "DX",
  httpx: "HX",
  waymore: "WM",
  katana: "KT",
  gowitness: "GW",
  ffuf: "FF",
  nuclei: "NU",
};

function esc(value) {
  return String(value ?? "").replace(/[&<>"']/g, (c) =>
    ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]),
  );
}

function short(value, limit) {
  const text = String(value ?? "").replace(/\s+/g, " ").trim();
  return text.length > limit ? text.slice(0, limit - 1) + "…" : text;
}

function svgEl(name, attrs = {}, text = null) {
  const node = document.createElementNS(NS, name);
  for (const [key, value] of Object.entries(attrs)) {
    if (value !== null && value !== undefined) node.setAttribute(key, String(value));
  }
  if (text !== null) node.textContent = String(text);
  return node;
}

function initials(label) {
  const known = SHORT[String(label).toLowerCase()];
  if (known) return known;
  return String(label || "?")
    .split(/[\s_-]+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((part) => part[0])
    .join("")
    .toUpperCase();
}

function statusClass(status) {
  return ["pending", "queued", "skipped", "initialized"].includes(status) ? "queued" : status;
}

export class Pipeline {
  constructor({ svg, minimap, detail, stats, legend, fetchDetail }) {
    this.svg = svg;
    this.minimap = minimap;
    this.detail = detail;
    this.stats = stats;
    this.legend = legend;
    this.fetchDetail = fetchDetail;
    this.data = { nodes: [], edges: [] };
    this.scan = null;
    this.layout = new Map();
    this.bounds = { x: 0, y: 0, w: 800, h: 400 };
    this.view = { x: 0, y: 0, k: 1 };
    this.selected = null;
    this.query = "";
    this.drag = null;
    this.autoFit = true;
    this.scanSignature = null;
    this.renderLegend();
    this.bind();
  }

  setData(execution, scan) {
    const changed = JSON.stringify(execution) !== JSON.stringify(this.data);
    const scanSignature = JSON.stringify({
      target: scan?.target,
      counts: scan?.counts,
      reports: (scan?.reports || []).length,
      scope: scan?.scope,
    });
    this.data = execution || { nodes: [], edges: [] };
    this.scan = scan || this.scan;
    if (changed || scanSignature !== this.scanSignature || this.autoFit) {
      this.scanSignature = scanSignature;
      this.computeLayout();
      this.render();
      if (this.autoFit) this.fit();
      this.autoFit = false;
    } else {
      this.updateStats();
    }
  }

  setScan(scan) {
    this.scan = scan;
  }

  activate() {
    this.resize();
  }

  resize() {
    this.fit();
  }

  renderLegend() {
    if (!this.legend) return;
    const items = [
      ["#35b37e", "completed"],
      ["#49a7e8", "running"],
      ["#d5a044", "approval"],
      ["#d95c55", "failed"],
      ["#6b7a8b", "queued"],
    ];
    this.legend.innerHTML = items
      .map(([tone, label]) => `<span><i style="background:${tone}"></i>${esc(label)}</span>`)
      .join("");
  }

  computeLayout() {
    const tools = this.data.nodes || [];
    const ids = new Set(tools.map((node) => node.id));
    const deps = new Map();
    const byLabel = new Map(tools.map((node) => [String(node.label).toLowerCase(), node.id]));
    const resolve = (dep) => {
      const raw = String(dep);
      if (ids.has(raw)) return raw;
      const plain = raw.split("@")[0];
      return byLabel.get(plain.toLowerCase()) || (ids.has(plain) ? plain : null);
    };
    for (const node of tools) {
      const list = (node.depends_on || [])
        .map(resolve)
        .filter((dep) => dep && dep !== node.id);
      deps.set(node.id, list);
    }

    const layer = new Map(tools.map((node) => [node.id, 0]));
    for (let pass = 0; pass < tools.length + 1; pass += 1) {
      let moved = false;
      for (const node of tools) {
        for (const dep of deps.get(node.id) || []) {
          const next = (layer.get(dep) || 0) + 1;
          if (next > (layer.get(node.id) || 0)) {
            layer.set(node.id, next);
            moved = true;
          }
        }
      }
      if (!moved) break;
    }

    const processorColumns = tools.length > 12 ? 2 : 1;
    const rows = Math.max(1, Math.ceil(tools.length / processorColumns));
    const centerY = 84 + ((rows - 1) * ROW_GAP) / 2;
    const positions = new Map();
    const children = new Map(tools.map((node) => [node.id, []]));
    for (const [nodeId, nodeDeps] of deps.entries()) {
      for (const dep of nodeDeps) children.get(dep)?.push(nodeId);
    }
    const ordered = [];
    const visited = new Set();
    const visit = (id) => {
      if (visited.has(id)) return;
      visited.add(id);
      ordered.push(tools.find((node) => node.id === id));
      for (const child of children.get(id) || []) visit(child);
    };
    const roots = tools
      .filter((node) => !(deps.get(node.id) || []).length)
      .sort((a, b) => (children.get(b.id)?.length || 0) - (children.get(a.id)?.length || 0));
    for (const root of roots) visit(root.id);
    for (const node of tools) visit(node.id);
    ordered.filter(Boolean).forEach((node, index) => {
      const column = index % processorColumns;
      const row = Math.floor(index / processorColumns);
      positions.set(node.id, {
        x: 360 + column * COL_GAP,
        y: 84 + row * ROW_GAP,
      });
    });

    const outputX = 360 + processorColumns * COL_GAP;
    const counts = this.scan?.counts || {};
    const reports = this.scan?.reports || [];
    const outputs = [
      ["output:assets", "Assets", counts.assets || 0],
      ["output:endpoints", "Endpoints", counts.endpoints || 0],
      ["output:findings", "Findings", counts.findings || 0],
      ["output:reports", "Reports", reports.length || 0],
    ];
    const outputY = centerY - ((outputs.length - 1) * ROW_GAP) / 2;
    outputs.forEach(([id, label, count], index) => {
      positions.set(id, { x: outputX, y: outputY + index * ROW_GAP, output: { label, count } });
    });
    positions.set("input:target", { x: 30, y: centerY, input: true });

    this.layout = positions;
    this.deps = deps;
    this.layer = layer;
    let minX = Infinity;
    let minY = Infinity;
    let maxX = -Infinity;
    let maxY = -Infinity;
    for (const point of positions.values()) {
      minX = Math.min(minX, point.x);
      minY = Math.min(minY, point.y);
      maxX = Math.max(maxX, point.x + NODE_W);
      maxY = Math.max(maxY, point.y + NODE_H);
    }
    this.bounds = {
      x: minX - 40,
      y: minY - 50,
      w: Math.max(maxX - minX + 80, 600),
      h: Math.max(maxY - minY + 90, 420),
    };
  }

  render() {
    const ids = new Set((this.data.nodes || []).map((node) => node.id));
    this.svg.innerHTML = "";
    const defs = svgEl("defs");
    const marker = svgEl("marker", {
      id: "pipeline-arrow",
      viewBox: "0 0 10 10",
      refX: "9",
      refY: "5",
      markerWidth: "6",
      markerHeight: "6",
      orient: "auto-start-reverse",
    });
    marker.appendChild(svgEl("path", { d: "M 0 0 L 10 5 L 0 10 z", fill: "#485d72" }));
    defs.appendChild(marker);
    this.svg.appendChild(defs);

    const viewport = svgEl("g", { id: "pipeline-viewport" });
    this.svg.appendChild(viewport);
    this.viewport = viewport;

    viewport.appendChild(
      svgEl("text", { x: 30, y: 52, class: "lane-label" }, "INPUT"),
    );
    viewport.appendChild(
      svgEl("text", { x: 360, y: 52, class: "lane-label" }, "PROCESSORS"),
    );
    const outputX = [...this.layout.values()].find((point) => point.output)?.x;
    if (outputX) viewport.appendChild(svgEl("text", { x: outputX, y: 52, class: "lane-label" }, "OUTPUTS"));

    const edgeLayer = svgEl("g", { id: "pipeline-edges" });
    viewport.appendChild(edgeLayer);
    const nodeLayer = svgEl("g", { id: "pipeline-nodes" });
    viewport.appendChild(nodeLayer);
    this.edgeLayer = edgeLayer;
    this.nodeLayer = nodeLayer;

    const edges = [];
    const seen = new Set();
    const add = (source, target, relation) => {
      if (!this.layout.has(source) || !this.layout.has(target)) return;
      const key = `${source}|${target}|${relation}`;
      if (seen.has(key) || source === target) return;
      seen.add(key);
      edges.push({ source, target, relation });
    };
    for (const node of this.data.nodes || []) {
      const nodeDeps = this.deps.get(node.id) || [];
      if (!nodeDeps.length) add("input:target", node.id, "starts");
      for (const dep of nodeDeps) add(dep, node.id, "depends_on");
    }
    for (const edge of this.data.edges || []) {
      const source = ids.has(String(edge.source)) ? String(edge.source) : String(edge.source).split("@")[0];
      const target = ids.has(String(edge.target)) ? String(edge.target) : String(edge.target).split("@")[0];
      add(source, target, "depends_on");
    }

    const outputFor = { assets: "output:assets", endpoints: "output:endpoints", findings: "output:findings" };
    for (const node of this.data.nodes || []) {
      const results = node.results || {};
      for (const [key, count] of Object.entries(results)) {
        if (Number(count) > 0 && outputFor[key]) add(node.id, outputFor[key], "produces");
      }
    }

    this.edgeEls = [];
    for (const edge of edges) {
      const a = this.layout.get(edge.source);
      const b = this.layout.get(edge.target);
      const startX = edge.source.startsWith("input:") ? a.x + NODE_W : a.x + NODE_W;
      const endX = b.x;
      const sameColumn = Math.abs(a.x - b.x) < 1;
      const path = svgEl("path", {
        d: sameColumn
          ? `M ${a.x + NODE_W / 2} ${a.y + NODE_H} C ${a.x + NODE_W / 2} ${a.y + NODE_H + 34}, ${b.x + NODE_W / 2} ${b.y - 34}, ${b.x + NODE_W / 2} ${b.y}`
          : `M ${startX} ${a.y + NODE_H / 2} C ${startX + Math.max((endX - startX) / 2, 28)} ${a.y + NODE_H / 2}, ${endX - Math.max((endX - startX) / 2, 28)} ${b.y + NODE_H / 2}, ${endX} ${b.y + NODE_H / 2}`,
        class: `edge ${edge.relation === "produces" ? "produces" : ""}`,
        "marker-end": "url(#pipeline-arrow)",
      });
      if (sameColumn) path.setAttribute("marker-end", "url(#pipeline-arrow)");
      elementState(path, edge, this.data, this.layout);
      edgeLayer.appendChild(path);
      this.edgeEls.push({ path, edge });
    }

    if (!this.data.nodes.length) {
      nodeLayer.appendChild(
        svgEl(
          "text",
          { x: 330, y: 150, class: "empty-label" },
          "No workflow stages are recorded for this scan.",
        ),
      );
    }

    this.inputEl = this.renderInput(this.layout.get("input:target"));
    nodeLayer.appendChild(this.inputEl);
    this.nodeEls = new Map();
    for (const node of this.data.nodes || []) {
      const group = this.renderTool(node, this.layout.get(node.id));
      nodeLayer.appendChild(group);
      this.nodeEls.set(node.id, group);
    }
    for (const [id, point] of this.layout.entries()) {
      if (!point.output) continue;
      const [kind, label] = id.split(":");
      const group = this.renderOutput(id, label, point.output.count);
      nodeLayer.appendChild(group);
      this.nodeEls.set(id, group);
    }

    this.applyView();
    this.updateStats();
  }

  renderInput(point) {
    const group = svgEl("g", {
      class: "pnode input-node",
      "data-id": "input:target",
      transform: `translate(${point.x},${point.y})`,
    });
    group.appendChild(svgEl("rect", { class: "card", width: NODE_W, height: NODE_H, rx: 4 }));
    group.appendChild(svgEl("rect", { class: "statusbar", width: NODE_W, height: 3 }));
    group.appendChild(svgEl("circle", { class: "icon", cx: 22, cy: 30, r: 11 }));
    group.appendChild(svgEl("text", { class: "initials", x: 22, y: 34, "text-anchor": "middle" }, "IN"));
    group.appendChild(svgEl("text", { class: "name", x: 42, y: 25 }, "TARGET"));
    group.appendChild(
      svgEl("text", { class: "meta", x: 42, y: 42 }, short(this.scan?.target || "no scan", 24)),
    );
    const scope = this.scan?.scope || {};
    group.appendChild(
      svgEl(
        "text",
        { class: "result", x: 42, y: 58 },
        `${(scope.includes || []).length} include · ${(scope.excludes || []).length} exclude`,
      ),
    );
    group.appendChild(svgEl("circle", { class: "port", cx: NODE_W, cy: NODE_H / 2, r: 3 }));
    this.bindNode(group, "input:target");
    return group;
  }

  renderTool(node, point) {
    if (!point) return svgEl("g");
    const status = String(node.status || "pending");
    const group = svgEl("g", {
      class: `pnode ${statusClass(status)}`,
      "data-id": node.id,
      "data-status": status,
      transform: `translate(${point.x},${point.y})`,
    });
    group.appendChild(svgEl("rect", { class: "card", width: NODE_W, height: NODE_H, rx: 4 }));
    group.appendChild(svgEl("rect", { class: "statusbar", width: NODE_W, height: 3 }));
    group.appendChild(svgEl("circle", { class: "icon", cx: 22, cy: 30, r: 11 }));
    group.appendChild(
      svgEl("text", { class: "initials", x: 22, y: 34, "text-anchor": "middle" }, initials(node.label)),
    );
    group.appendChild(svgEl("text", { class: "name", x: 42, y: 25 }, short(node.label || node.adapter, 22)));
    const duration = Number(node.duration || 0);
    const meta = `${status}${duration ? ` · ${duration.toFixed(1)}s` : ""}${node.attempts ? ` · try ${node.attempts}` : ""}`;
    group.appendChild(svgEl("text", { class: "meta", x: 42, y: 42 }, short(meta, 30)));
    const results = node.results || {};
    const total = Object.values(results).reduce((sum, value) => sum + Number(value || 0), 0);
    const explanation = node.error
      ? short(node.error, 34)
      : total
        ? `${total} stored result${total === 1 ? "" : "s"}`
        : node.status === "running"
          ? "in progress"
          : node.status === "awaiting_approval"
            ? "approval required"
            : node.status === "skipped"
              ? "skipped by configuration"
              : "no new rows";
    group.appendChild(svgEl("text", { class: "result", x: 42, y: 58 }, explanation));
    group.appendChild(svgEl("circle", { class: "port", cx: 0, cy: NODE_H / 2, r: 3 }));
    group.appendChild(svgEl("circle", { class: "port", cx: NODE_W, cy: NODE_H / 2, r: 3 }));
    this.bindNode(group, node.id);
    return group;
  }

  renderOutput(id, label, count) {
    const point = this.layout.get(id);
    const group = svgEl("g", {
      class: "pnode output-node",
      "data-id": id,
      transform: `translate(${point.x},${point.y})`,
    });
    group.appendChild(svgEl("rect", { class: "card", width: NODE_W, height: NODE_H, rx: 4 }));
    group.appendChild(svgEl("rect", { class: "statusbar", width: NODE_W, height: 3 }));
    group.appendChild(svgEl("circle", { class: "icon", cx: 22, cy: 30, r: 11 }));
    group.appendChild(
      svgEl("text", { class: "initials", x: 22, y: 34, "text-anchor": "middle" }, label.slice(0, 2).toUpperCase()),
    );
    group.appendChild(svgEl("text", { class: "name", x: 42, y: 25 }, label));
    group.appendChild(svgEl("text", { class: "meta", x: 42, y: 42 }, "stored records"));
    group.appendChild(svgEl("text", { class: "result", x: 42, y: 58 }, String(count)));
    group.appendChild(svgEl("circle", { class: "port", cx: 0, cy: NODE_H / 2, r: 3 }));
    this.bindNode(group, id);
    return group;
  }

  bindNode(group, id) {
    group.addEventListener("pointerdown", (event) => event.stopPropagation());
    group.addEventListener("click", (event) => {
      event.stopPropagation();
      this.select(id);
    });
  }

  select(id) {
    this.selected = id;
    this.nodeEls?.forEach((element, key) => element.classList.toggle("selected", key === id));
    this.renderDetail(id);
  }

  async renderDetail(id) {
    // Selection can race with a live snapshot; render the latest node record.
    if (!this.detail) return;
    if (id === "input:target") {
      const scope = this.scan?.scope || {};
      this.detail.innerHTML = `
        <h3>${esc(this.scan?.target || "target")}</h3>
        <dl>
          <dt>type</dt><dd>${esc(this.scan?.target_type || "—")}</dd>
          <dt>status</dt><dd>${esc(this.scan?.status || "—")}</dd>
          <dt>includes</dt><dd>${(scope.includes || []).map(esc).join("<br>") || "—"}</dd>
          <dt>excludes</dt><dd>${(scope.excludes || []).map(esc).join("<br>") || "none"}</dd>
          <dt>authorization</dt><dd>${esc(this.scan?.authorization || "—")}</dd>
        </dl>`;
      return;
    }
    if (id.startsWith("output:")) {
      const kind = id.split(":")[1];
      const point = this.layout.get(id);
      const rows =
        kind === "assets"
          ? (this.scan?.counts?.assets || 0)
          : kind === "endpoints"
            ? (this.scan?.counts?.endpoints || 0)
            : kind === "findings"
              ? (this.scan?.counts?.findings || 0)
              : (this.scan?.reports || []).length;
      this.detail.innerHTML = `
        <h3>${esc(point?.output?.label || kind)}</h3>
        <dl><dt>stored records</dt><dd>${rows}</dd>
        <dt>source</dt><dd>persisted scan rows and artifacts</dd></dl>
        <p class="small muted">Open Results or Reports for the underlying records.</p>`;
      return;
    }
    const node = (this.data.nodes || []).find((item) => item.id === id);
    if (!node) return;
    const dl = [
      ["state", node.status],
      ["stage", node.stage || node.kind],
      ["target", node.target || "—"],
      ["duration", node.duration != null ? `${node.duration}s` : "—"],
      ["exit code", node.exit_code != null ? node.exit_code : "—"],
      ["attempts", node.attempts || 0],
      ["version", "not stored in scan records"],
      ["started", node.started_at || "—"],
      ["finished", node.finished_at || "—"],
    ];
    const results = node.results || {};
    this.detail.innerHTML = `
      <h3>${esc(node.label)}</h3>
      <dl>${dl.map(([key, value]) => `<dt>${esc(key)}</dt><dd>${esc(value)}</dd>`).join("")}</dl>
      ${node.error ? `<div class="section-label">Failure</div><div class="excerpt"><pre>${esc(node.error)}</pre></div>` : ""}
      <div class="section-label">Results from this adapter</div>
      <dl>${Object.entries(results).map(([key, value]) => `<dt>${esc(key)}</dt><dd>${esc(value)}</dd>`).join("") || "<dt>rows</dt><dd>none</dd>"}</dl>
      <div class="section-label">Command</div>
      <div class="excerpt"><pre id="node-command">${esc((node.command || []).join(" ") || "not recorded")}</pre></div>
      <div id="node-output"><p class="small muted">loading attempt output…</p></div>`;
    if (!node.execution_id || !this.fetchDetail) {
      document.getElementById("node-output").innerHTML =
        '<p class="small muted">No execution row is linked to this stage.</p>';
      return;
    }
    try {
      const detail = await this.fetchDetail(this.scan?.id, node.execution_id);
      const output = document.getElementById("node-output");
      if (!output) return;
      const attempts = detail.attempts || [];
      output.innerHTML = attempts.length
        ? attempts
            .map(
              (attempt) => `
            <div class="section-label">Attempt #${attempt.attempt_no} · ${esc(attempt.status)} · exit ${attempt.exit_code ?? "—"}</div>
            <dl>
              <dt>started</dt><dd>${esc(attempt.started_at || "—")}</dd>
              <dt>finished</dt><dd>${esc(attempt.finished_at || "—")}</dd>
              <dt>lines</dt><dd>${attempt.output_lines}${attempt.truncated ? " (truncated)" : ""}</dd>
            </dl>
            <div class="excerpt"><pre>${esc(attempt.stdout || "No stored stdout excerpt.")}</pre></div>
            ${
              attempt.stderr
                ? `<div class="section-label">stderr</div><div class="excerpt"><pre>${esc(attempt.stderr)}</pre></div>`
                : ""
            }`,
            )
            .join("")
        : '<p class="small muted">No attempts recorded.</p>';
    } catch {
      const output = document.getElementById("node-output");
      if (output) output.innerHTML = '<p class="small muted">Could not read attempt output.</p>';
    }
  }

  bind() {
    this.svg.addEventListener("pointerdown", (event) => {
      if (event.button !== 0 || event.target.closest(".pnode")) return;
      this.drag = {
        x: event.clientX,
        y: event.clientY,
        vx: this.view.x,
        vy: this.view.y,
      };
      this.svg.classList.add("dragging");
      this.svg.setPointerCapture(event.pointerId);
    });
    this.svg.addEventListener("pointermove", (event) => {
      if (!this.drag) return;
      this.view.x = this.drag.vx + (event.clientX - this.drag.x);
      this.view.y = this.drag.vy + (event.clientY - this.drag.y);
      this.applyView();
    });
    const end = () => {
      this.drag = null;
      this.svg.classList.remove("dragging");
    };
    this.svg.addEventListener("pointerup", end);
    this.svg.addEventListener("pointercancel", end);
    this.svg.addEventListener(
      "wheel",
      (event) => {
        event.preventDefault();
        const rect = this.svg.getBoundingClientRect();
        const px = event.clientX - rect.left;
        const py = event.clientY - rect.top;
        const factor = event.deltaY < 0 ? 1.12 : 0.89;
        const next = Math.min(2.4, Math.max(0.25, this.view.k * factor));
        const wx = (px - this.view.x) / this.view.k;
        const wy = (py - this.view.y) / this.view.k;
        this.view.k = next;
        this.view.x = px - wx * next;
        this.view.y = py - wy * next;
        this.applyView();
      },
      { passive: false },
    );
  }

  applyView() {
    if (!this.viewport) return;
    this.viewport.setAttribute(
      "transform",
      `translate(${this.view.x},${this.view.y}) scale(${this.view.k})`,
    );
    this.renderMinimap();
  }

  fit() {
    if (!this.svg || !this.svg.clientWidth) return;
    const width = this.svg.clientWidth;
    const height = this.svg.clientHeight;
    const scale = Math.min(
      1.25,
      Math.max(0.22, Math.min((width - 40) / this.bounds.w, (height - 40) / this.bounds.h)),
    );
    this.view = {
      k: scale,
      x: (width - this.bounds.w * scale) / 2 - this.bounds.x * scale,
      y: (height - this.bounds.h * scale) / 2 - this.bounds.y * scale,
    };
    this.applyView();
  }

  setSearch(value) {
    this.query = String(value || "").toLowerCase().trim();
    this.nodeEls?.forEach((element, id) => {
      const node = (this.data.nodes || []).find((item) => item.id === id);
      const label = `${id} ${node?.label || ""} ${node?.adapter || ""}`.toLowerCase();
      element.classList.toggle("dim", Boolean(this.query) && !label.includes(this.query));
    });
    this.edgeEls?.forEach(({ path, edge }) => {
      if (!this.query) {
        path.classList.remove("dim");
        return;
      }
      const source = this.nodeEls?.get(edge.source);
      const target = this.nodeEls?.get(edge.target);
      const visible = source && !source.classList.contains("dim") && target && !target.classList.contains("dim");
      path.classList.toggle("dim", !visible);
    });
  }

  updateStats() {
    if (!this.stats) return;
    const total = (this.data.nodes || []).length;
    const running = (this.data.nodes || []).filter((node) => node.status === "running").length;
    const failed = (this.data.nodes || []).filter((node) =>
      ["failed", "timed_out", "cancelled"].includes(node.status),
    ).length;
    this.stats.textContent = `${total} stages · ${running} running · ${failed} failed`;
  }

  renderMinimap() {
    if (!this.minimap) return;
    const width = 170;
    const height = 96;
    this.minimap.setAttribute("viewBox", `0 0 ${width} ${height}`);
    if (!this.layout.size) return;
    const scale = Math.min(
      (width - 12) / this.bounds.w,
      (height - 12) / this.bounds.h,
    );
    const ox = (width - this.bounds.w * scale) / 2;
    const oy = (height - this.bounds.h * scale) / 2;
    const nodes = [...this.layout.entries()]
      .map(([id, point]) => {
        const x = ox + point.x * scale;
        const y = oy + point.y * scale;
        const tone = id.startsWith("input:")
          ? "#4c8dff"
          : id.startsWith("output:")
            ? "#768596"
            : "#49a7e8";
        const w = Math.max(NODE_W * scale, 3);
        const h = Math.max(NODE_H * scale, 2);
        return `<rect x="${x.toFixed(1)}" y="${y.toFixed(1)}" width="${w.toFixed(1)}" height="${h.toFixed(1)}" fill="${tone}" opacity="0.7"></rect>`;
      })
      .join("");
    const viewport = `<rect x="${(-this.view.x / this.view.k * scale + ox).toFixed(1)}" y="${(-this.view.y / this.view.k * scale + oy).toFixed(1)}" width="${(width / this.view.k).toFixed(1)}" height="${(height / this.view.k).toFixed(1)}" fill="none" stroke="#e3eaf2" stroke-width="1"></rect>`;
    this.minimap.innerHTML = nodes + viewport;
  }
}

function elementState(path, edge, data, layout) {
  const source = (data.nodes || []).find((node) => node.id === edge.source);
  const target = (data.nodes || []).find((node) => node.id === edge.target);
  const active =
    source?.status === "running" ||
    target?.status === "running" ||
    target?.status === "awaiting_approval";
  if (active) path.classList.add("active");
  if (!layout.has(edge.source) || !layout.has(edge.target)) path.remove();
}
