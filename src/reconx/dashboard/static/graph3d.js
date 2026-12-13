// RECONX orbital graph engine.
// Renders real nodes and edges from the dashboard snapshot. No demo data.
// Three.js is vendored at ./three.module.min.js (MIT).

import * as THREE from "./three.module.min.js";

const MAX_LABELS = 70;
const MAX_PULSES = 180;
const MAX_ORBITERS = 90;
const PHYSICS_TICKS = 420;

const SEVERITY_COLOR = {
  critical: 0xd24a3f,
  high: 0xcf6a3a,
  medium: 0xc7943c,
  low: 0x4f8cae,
  info: 0x6a7a86,
};

const SURFACE_STYLE = {
  target: { key: "target", radius: 2.45, color: 0x4b9cc4, rough: 0.26, metal: 0.5, tex: "core", emissive: 0x0b2b3a, glow: 0.8 },
  domain: { key: "domain", radius: 1.5, color: 0x3f86ad, rough: 0.3, metal: 0.45, tex: "core", emissive: 0x08222f, glow: 0.4 },
  subdomain: { key: "subdomain", radius: 1.08, color: 0x5b9dbf, rough: 0.34, metal: 0.4, tex: "metal", emissive: 0x061a24, glow: 0.3 },
  ip: { key: "ip", radius: 1.0, color: 0x4f8ac4, rough: 0.3, metal: 0.42, tex: "metal", emissive: 0x071524, glow: 0.3 },
  service: { key: "service", radius: 0.68, color: 0x86a6b8, rough: 0.42, metal: 0.35, tex: "grid", emissive: 0x000000, glow: 0 },
  technology: { key: "technology", radius: 0.7, color: 0xa5b4be, rough: 0.46, metal: 0.3, tex: "grid", emissive: 0x000000, glow: 0 },
  certificate: { key: "certificate", radius: 0.56, color: 0x76899a, rough: 0.5, metal: 0.3, tex: "metal", emissive: 0x000000, glow: 0 },
  endpoint: { key: "endpoint", radius: 0.46, color: 0x7593a8, rough: 0.46, metal: 0.32, tex: "speck", emissive: 0x000000, glow: 0 },
  evidence: { key: "evidence", radius: 0.4, color: 0x647482, rough: 0.54, metal: 0.28, tex: "speck", emissive: 0x000000, glow: 0 },
};

const EXEC_STYLE = {
  completed: { key: "done", radius: 1.05, color: 0x339c85, rough: 0.34, metal: 0.38, tex: "grid", emissive: 0x0a3128, glow: 0.5 },
  running: { key: "run", radius: 1.2, color: 0x45b5d6, rough: 0.26, metal: 0.42, tex: "core", emissive: 0x0d3d4e, glow: 1.2 },
  awaiting_approval: { key: "wait", radius: 1.15, color: 0xd0a04b, rough: 0.32, metal: 0.36, tex: "grid", emissive: 0x4a3208, glow: 1 },
  pending: { key: "pending", radius: 0.92, color: 0x677984, rough: 0.5, metal: 0.3, tex: "metal", emissive: 0x000000, glow: 0 },
  skipped: { key: "skipped", radius: 0.8, color: 0x4f5e68, rough: 0.58, metal: 0.25, tex: "speck", emissive: 0x000000, glow: 0 },
  failed: { key: "failed", radius: 1.18, color: 0xd0544a, rough: 0.36, metal: 0.34, tex: "crack", emissive: 0x4a100c, glow: 1.3 },
  timed_out: { key: "failed", radius: 1.12, color: 0xc76544, rough: 0.38, metal: 0.34, tex: "crack", emissive: 0x451408, glow: 1.1 },
  cancelled: { key: "failed", radius: 1.0, color: 0x9c655c, rough: 0.46, metal: 0.3, tex: "crack", emissive: 0x2a0d09, glow: 0.7 },
};

const EDGE_COLOR = {
  contains: 0x2c5368,
  has_endpoint: 0x31495b,
  has_finding: 0x8a4a2b,
  depends_on: 0x2d4f5c,
};

function findStyle(node, mode) {
  if (mode === "execution") return EXEC_STYLE[node.status] || EXEC_STYLE.pending;
  if (node.kind === "finding") {
    return {
      key: `finding-${node.severity || "info"}`,
      radius: 0.9,
      color: SEVERITY_COLOR[node.severity] || SEVERITY_COLOR.info,
      rough: 0.34,
      metal: 0.35,
      tex: "crack",
      emissive: SEVERITY_COLOR[node.severity] || SEVERITY_COLOR.info,
      glow: 1.25,
    };
  }
  return SURFACE_STYLE[node.kind] || SURFACE_STYLE.evidence;
}

export function webglAvailable() {
  try {
    const canvas = document.createElement("canvas");
    const gl = canvas.getContext("webgl2") || canvas.getContext("webgl");
    return Boolean(gl && !gl.isContextLost());
  } catch {
    return false;
  }
}

function mulberry(seed) {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

function makeTexture(pattern) {
  const size = 128;
  const canvas = document.createElement("canvas");
  canvas.width = size;
  canvas.height = size;
  const ctx = canvas.getContext("2d");
  const rand = mulberry(pattern.length * 7919 + pattern.charCodeAt(0));
  ctx.fillStyle = "#8a8f93";
  ctx.fillRect(0, 0, size, size);

  if (pattern === "core") {
    const grad = ctx.createRadialGradient(64, 58, 4, 64, 64, 78);
    grad.addColorStop(0, "#d8dde0");
    grad.addColorStop(0.55, "#9aa1a5");
    grad.addColorStop(1, "#5e666b");
    ctx.fillStyle = grad;
    ctx.fillRect(0, 0, size, size);
    ctx.strokeStyle = "rgba(40, 150, 190, 0.25)";
    ctx.lineWidth = 1;
    for (let y = 8; y < size; y += 13) {
      ctx.beginPath();
      ctx.moveTo(0, y);
      ctx.bezierCurveTo(40, y + 3, 80, y - 3, size, y);
      ctx.stroke();
    }
    for (let i = 0; i < 240; i += 1) {
      ctx.fillStyle = `rgba(255,255,255,${0.05 + rand() * 0.12})`;
      ctx.fillRect(rand() * size, rand() * size, 1, 1);
    }
  } else if (pattern === "metal") {
    for (let y = 0; y < size; y += 1) {
      const shade = 96 + Math.floor(rand() * 42);
      ctx.fillStyle = `rgb(${shade},${shade + 3},${shade + 6})`;
      ctx.fillRect(0, y, size, 1);
    }
    for (let i = 0; i < 420; i += 1) {
      ctx.fillStyle = `rgba(255,255,255,${rand() * 0.1})`;
      ctx.fillRect(rand() * size, rand() * size, 1 + rand() * 2, 1);
    }
  } else if (pattern === "grid") {
    ctx.strokeStyle = "rgba(190, 205, 215, 0.22)";
    ctx.lineWidth = 1;
    for (let p = 0; p <= size; p += 16) {
      ctx.beginPath();
      ctx.moveTo(p, 0);
      ctx.lineTo(p, size);
      ctx.moveTo(0, p);
      ctx.lineTo(size, p);
      ctx.stroke();
    }
    for (let i = 0; i < 70; i += 1) {
      ctx.fillStyle = `rgba(255,255,255,${0.08 + rand() * 0.16})`;
      ctx.beginPath();
      ctx.arc(rand() * size, rand() * size, 1.6, 0, Math.PI * 2);
      ctx.fill();
    }
  } else if (pattern === "crack") {
    ctx.fillStyle = "#7c6f68";
    ctx.fillRect(0, 0, size, size);
    ctx.strokeStyle = "rgba(30, 18, 14, 0.6)";
    ctx.lineWidth = 1.4;
    for (let i = 0; i < 14; i += 1) {
      let x = rand() * size;
      let y = rand() * size;
      ctx.beginPath();
      ctx.moveTo(x, y);
      for (let step = 0; step < 4; step += 1) {
        x += (rand() - 0.5) * 26;
        y += (rand() - 0.5) * 26;
        ctx.lineTo(x, y);
      }
      ctx.stroke();
    }
    for (let i = 0; i < 200; i += 1) {
      ctx.fillStyle = `rgba(255,220,190,${rand() * 0.16})`;
      ctx.fillRect(rand() * size, rand() * size, 1, 1);
    }
  } else {
    for (let i = 0; i < 700; i += 1) {
      const v = 110 + Math.floor(rand() * 90);
      ctx.fillStyle = `rgba(${v},${v + 4},${v + 8},${0.18 + rand() * 0.4})`;
      ctx.fillRect(rand() * size, rand() * size, 1, 1);
    }
  }

  const texture = new THREE.CanvasTexture(canvas);
  texture.colorSpace = THREE.SRGBColorSpace;
  texture.wrapS = THREE.RepeatWrapping;
  texture.wrapT = THREE.RepeatWrapping;
  texture.anisotropy = 2;
  return texture;
}

function radialSprite(inner, outer) {
  const canvas = document.createElement("canvas");
  canvas.width = 64;
  canvas.height = 64;
  const ctx = canvas.getContext("2d");
  const grad = ctx.createRadialGradient(32, 32, 0, 32, 32, 32);
  grad.addColorStop(0, inner);
  grad.addColorStop(0.35, inner);
  grad.addColorStop(1, outer);
  ctx.fillStyle = grad;
  ctx.fillRect(0, 0, 64, 64);
  const texture = new THREE.CanvasTexture(canvas);
  texture.colorSpace = THREE.SRGBColorSpace;
  return texture;
}

export class OrbitalGraph {
  constructor(host, options = {}) {
    this.host = host;
    this.mode = options.mode || "surface";
    this.onSelect = options.onSelect || (() => {});
    this.reducedMotion = Boolean(options.reducedMotion);
    this.active = true;
    this.nodes = [];
    this.edges = [];
    this.indexById = new Map();
    this.adjacency = new Map();
    this.parent = null;
    this.known = new Set();
    this.scales = null;
    this.scaleStart = null;
    this.selection = null;
    this.focusId = null;
    this.focusSet = null;
    this.search = "";
    this.pinned = -1;
    this.physicsTicks = 0;
    this.settled = false;
    this.clock = new THREE.Clock();
    this.time = 0;
    this.frameCount = 0;
    this.lastFpsAt = performance.now();
    this.fps = 0;
    this.lastSignature = null;
    this.activityBoost = 0;
    this.drag = null;
    this.pointer = new THREE.Vector2(-10, -10);
    this.pointerInside = false;
    this.cameraGoal = { theta: 0.72, phi: 1.12, radius: 30, target: new THREE.Vector3() };
    this.cameraNow = { theta: 0.72, phi: 1.12, radius: 30, target: new THREE.Vector3() };

    this.scene = new THREE.Scene();
    this.scene.fog = new THREE.FogExp2(0x070b10, 0.0085);

    this.camera = new THREE.PerspectiveCamera(48, 1, 0.1, 400);
    this.renderer = new THREE.WebGLRenderer({
      antialias: true,
      alpha: true,
      powerPreference: "high-performance",
      preserveDrawingBuffer: false,
    });
    this.renderer.setClearColor(0x070b10, 0);
    this.renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 1.75));
    this.renderer.outputColorSpace = THREE.SRGBColorSpace;
    this.renderer.toneMapping = THREE.ACESFilmicToneMapping;
    this.renderer.toneMappingExposure = 1.08;
    this.renderer.domElement.className = "graph3d-canvas";
    this.renderer.domElement.setAttribute("role", "img");
    this.renderer.domElement.setAttribute(
      "aria-label",
      this.mode === "execution" ? "Execution graph, 3D" : "Attack surface graph, 3D",
    );
    this.renderer.domElement.tabIndex = 0;
    host.appendChild(this.renderer.domElement);

    this.labels = document.createElement("div");
    this.labels.className = "graph3d-labels";
    host.appendChild(this.labels);

    this.scene.add(new THREE.HemisphereLight(0x8fb9d4, 0x090d12, 0.85));
    const key = new THREE.DirectionalLight(0xd8ecff, 1.9);
    key.position.set(9, 14, 11);
    this.scene.add(key);
    const rim = new THREE.DirectionalLight(0x2f9dc4, 1.1);
    rim.position.set(-12, -5, -9);
    this.scene.add(rim);
    const fill = new THREE.PointLight(0x2b6f8c, 90, 90, 2);
    fill.position.set(-8, 6, -6);
    this.scene.add(fill);

    this.sphereGeo = new THREE.SphereGeometry(1, 26, 18);
    this.textures = new Map();
    this.materials = new Map();
    this.nodeGroups = [];
    this.edgeLines = null;
    this.edgeColors = null;
    this.pulses = null;
    this.pulseData = [];
    this.orbiters = null;
    this.orbiterData = [];
    this.ring = new THREE.Mesh(
      new THREE.TorusGeometry(1, 0.018, 8, 64),
      new THREE.MeshBasicMaterial({ color: 0x7fc8de, transparent: true, opacity: 0.6 }),
    );
    this.ring.visible = false;
    this.scene.add(this.ring);

    this.addAtmosphere();
    this.addEnvironment();
    this.addCoreGlow();
    this.bindEvents();
    this.resize();
    this.loop = this.loop.bind(this);
    this.raf = requestAnimationFrame(this.loop);
  }

  addEnvironment() {
    const canvas = document.createElement("canvas");
    canvas.width = 256;
    canvas.height = 128;
    const ctx = canvas.getContext("2d");
    const grad = ctx.createLinearGradient(0, 0, 0, 128);
    grad.addColorStop(0, "#0a1118");
    grad.addColorStop(0.48, "#2d5568");
    grad.addColorStop(0.58, "#17323f");
    grad.addColorStop(1, "#05080b");
    ctx.fillStyle = grad;
    ctx.fillRect(0, 0, 256, 128);
    const glow = ctx.createRadialGradient(70, 46, 2, 70, 46, 46);
    glow.addColorStop(0, "rgba(190,235,255,0.85)");
    glow.addColorStop(1, "rgba(40,90,110,0)");
    ctx.fillStyle = glow;
    ctx.fillRect(0, 0, 256, 128);
    const rim = ctx.createRadialGradient(205, 62, 2, 205, 62, 40);
    rim.addColorStop(0, "rgba(90,180,215,0.55)");
    rim.addColorStop(1, "rgba(20,50,65,0)");
    ctx.fillStyle = rim;
    ctx.fillRect(0, 0, 256, 128);
    const texture = new THREE.CanvasTexture(canvas);
    texture.mapping = THREE.EquirectangularReflectionMapping;
    texture.colorSpace = THREE.SRGBColorSpace;
    this.envTexture = texture;
    this.scene.environment = texture;
    this.scene.environmentIntensity = 0.8;
  }

  addCoreGlow() {
    this.coreGlow = new THREE.Sprite(
      new THREE.SpriteMaterial({
        map: radialSprite("rgba(120,220,250,0.5)", "rgba(30,100,130,0)"),
        color: 0x2f88a8,
        transparent: true,
        opacity: 0.42,
        depthWrite: false,
        blending: THREE.AdditiveBlending,
      }),
    );
    this.coreGlow.scale.set(10, 10, 1);
    this.coreGlow.visible = false;
    this.scene.add(this.coreGlow);
  }

  addAtmosphere() {
    const rand = mulberry(7351);
    const count = 700;
    const positions = new Float32Array(count * 3);
    for (let i = 0; i < count; i += 1) {
      const r = 42 + rand() * 70;
      const theta = rand() * Math.PI * 2;
      const phi = Math.acos(2 * rand() - 1);
      positions[i * 3] = r * Math.sin(phi) * Math.cos(theta);
      positions[i * 3 + 1] = r * Math.cos(phi) * 0.7;
      positions[i * 3 + 2] = r * Math.sin(phi) * Math.sin(theta);
    }
    const geometry = new THREE.BufferGeometry();
    geometry.setAttribute("position", new THREE.BufferAttribute(positions, 3));
    this.stars = new THREE.Points(
      geometry,
      new THREE.PointsMaterial({
        color: 0x6f93a8,
        size: 0.18,
        sizeAttenuation: true,
        transparent: true,
        opacity: 0.5,
        depthWrite: false,
      }),
    );
    this.scene.add(this.stars);

    const halo = new THREE.Sprite(
      new THREE.SpriteMaterial({
        map: radialSprite("rgba(46,112,140,0.55)", "rgba(8,14,20,0)"),
        color: 0x1b526b,
        transparent: true,
        opacity: 0.5,
        depthWrite: false,
      }),
    );
    halo.scale.set(70, 70, 1);
    halo.position.set(0, 0, -20);
    this.scene.add(halo);
  }

  // ------------------------------------------------------------------ events

  bindEvents() {
    const canvas = this.renderer.domElement;
    this.onPointerDown = (event) => this.pointerDown(event);
    this.onPointerMove = (event) => this.pointerMove(event);
    this.onPointerUp = (event) => this.pointerUp(event);
    this.onWheel = (event) => this.wheel(event);
    this.onDouble = (event) => this.doubleClick(event);
    this.onLeave = () => {
      this.pointerInside = false;
      canvas.style.cursor = "";
    };
    canvas.addEventListener("pointerdown", this.onPointerDown);
    canvas.addEventListener("pointermove", this.onPointerMove);
    window.addEventListener("pointerup", this.onPointerUp);
    canvas.addEventListener("wheel", this.onWheel, { passive: false });
    canvas.addEventListener("dblclick", this.onDouble);
    canvas.addEventListener("pointerleave", this.onLeave);
    canvas.addEventListener("contextmenu", (event) => event.preventDefault());
    this.onLabelClick = (event) => {
      const label = event.target.closest(".graph3d-label");
      if (!label?.dataset.id) return;
      this.select(label.dataset.id);
      this.onSelect(label.dataset.id);
    };
    this.labels.addEventListener("click", this.onLabelClick);
  }

  resize() {
    const width = Math.max(this.host.clientWidth, 10);
    const height = Math.max(this.host.clientHeight, 10);
    this.renderer.setSize(width, height, false);
    const previous = this.camera.aspect;
    this.camera.aspect = width / height;
    this.camera.updateProjectionMatrix();
    if (this.positions && this.settled && Math.abs(previous - this.camera.aspect) > 0.2) {
      this.fit();
    }
  }

  setActive(active) {
    this.active = active;
    if (active) this.resize();
  }

  setReducedMotion(value) {
    this.reducedMotion = Boolean(value);
    if (this.pulses) this.pulses.visible = !this.reducedMotion;
    if (this.orbiters) this.orbiters.visible = !this.reducedMotion;
  }

  // ------------------------------------------------------------------- data

  setData(payload, { animate = true } = {}) {
    const nodes = Array.isArray(payload?.nodes) ? payload.nodes : [];
    const edges = Array.isArray(payload?.edges) ? payload.edges : [];
    const signature = `${nodes
      .map((node) => `${node.id}:${node.kind}:${node.status || ""}:${node.severity || ""}:${node.label}`)
      .join("|")}#${edges.map((edge) => `${edge.source}>${edge.target}`).join("|")}`;
    if (signature === this.lastSignature && this.nodeGroups.length) {
      this.nodes = nodes;
      this.edges = edges;
      this.refreshColors();
      return false;
    }
    this.lastSignature = signature;
    const previous = this.indexById;
    const previousPositions = this.positions;
    this.nodes = nodes;
    this.edges = edges;
    this.indexById = new Map(nodes.map((node, index) => [node.id, index]));
    this.adjacency = new Map(nodes.map((node) => [node.id, []]));
    this.parent = new Int32Array(nodes.length).fill(-1);

    for (const edge of edges) {
      if (this.adjacency.has(edge.source) && this.adjacency.has(edge.target)) {
        this.adjacency.get(edge.source).push(edge.target);
        this.adjacency.get(edge.target).push(edge.source);
      }
    }

    const count = nodes.length;
    this.positions = new Float32Array(count * 3);
    this.velocities = new Float32Array(count * 3);
    this.radii = new Float32Array(count);
    const scaleFrom = new Float32Array(count).fill(1);
    this.known.forEach((id) => {
      if (!this.indexById.has(id)) this.known.delete(id);
    });
    nodes.forEach((node, index) => {
      this.radii[index] = findStyle(node, this.mode).radius;
      const oldIndex = previous.get(node.id);
      if (oldIndex != null && previousPositions) {
        this.positions[index * 3] = previousPositions[oldIndex * 3];
        this.positions[index * 3 + 1] = previousPositions[oldIndex * 3 + 1];
        this.positions[index * 3 + 2] = previousPositions[oldIndex * 3 + 2];
      }
      if (!this.known.has(node.id)) {
        this.known.add(node.id);
        scaleFrom[index] = animate && !this.reducedMotion ? 0.02 : 1;
      }
    });
    this.scales = scaleFrom;
    this.scaleStart = performance.now();
    this.seedMissing();
    this.buildNodes();
    this.buildEdges();
    this.buildPulses();
    this.buildOrbiters();
    this.reheat();
    if (this.nodes.length && !previousPositions) {
      this.fit();
      this.fitAfterSettle = true;
    }
    return true;
  }

  seedMissing() {
    const missing = [];
    this.nodes.forEach((node, index) => {
      if (this.positions[index * 3] === 0 && this.positions[index * 3 + 1] === 0 && this.positions[index * 3 + 2] === 0) {
        missing.push(index);
      }
    });
    if (!missing.length) return;
    const rootIndex = this.nodes.findIndex((node) => node.kind === "target");
    if (!this.nodes.length) return;
    const depths = new Int32Array(this.nodes.length).fill(-1);
    const start = rootIndex >= 0 ? rootIndex : 0;
    depths[start] = 0;
    this.parent[start] = -1;
    const queue = [start];
    while (queue.length) {
      const current = queue.shift();
      for (const nextId of this.adjacency.get(this.nodes[current].id) || []) {
        const next = this.indexById.get(nextId);
        if (next != null && depths[next] === -1) {
          depths[next] = depths[current] + 1;
          this.parent[next] = current;
          queue.push(next);
        }
      }
    }
    const byDepth = new Map();
    this.nodes.forEach((node, index) => {
      const depth = depths[index] >= 0 ? depths[index] : 12;
      if (!byDepth.has(depth)) byDepth.set(depth, []);
      byDepth.get(depth).push(index);
    });
    const rand = mulberry(this.mode.length * 17 + this.nodes.length);
    for (const [depth, group] of byDepth) {
      group.forEach((index, position) => {
        if (depth === 0) {
          this.positions[index * 3] = 0;
          return;
        }
        const radius = (depth < 12 ? 4.5 + depth * 3.1 : 24) + Math.sqrt(group.length) * 0.9;
        const golden = Math.PI * (3 - Math.sqrt(5));
        const y = 1 - (position / Math.max(group.length, 1)) * 2;
        const ring = Math.sqrt(Math.max(0, 1 - y * y));
        const angle = golden * position + depth * 0.7;
        this.positions[index * 3] = Math.cos(angle) * ring * radius + (rand() - 0.5) * 1.2;
        this.positions[index * 3 + 1] = y * radius * 0.78 + (rand() - 0.5) * 1.2;
        this.positions[index * 3 + 2] = Math.sin(angle) * ring * radius + (rand() - 0.5) * 1.2;
      });
    }
  }

  material(style, texture) {
    const key = `${style.key}:${texture}`;
    if (this.materials.has(key)) return this.materials.get(key);
    let map = this.textures.get(texture);
    if (!map) {
      map = makeTexture(texture);
      this.textures.set(texture, map);
    }
    const material = new THREE.MeshStandardMaterial({
      color: 0xffffff,
      map,
      roughness: style.rough,
      metalness: style.metal,
      envMapIntensity: 0.65,
      emissive: new THREE.Color(style.emissive || 0x000000),
      emissiveIntensity: style.emissive ? 0.6 : 0,
    });
    this.materials.set(key, material);
    return material;
  }

  buildNodes() {
    this.nodeGroups.forEach((group) => {
      this.scene.remove(group.mesh);
      group.mesh.dispose();
    });
    this.nodeGroups = [];
    const detail = this.nodes.length > 320 ? [14, 10] : this.nodes.length > 120 ? [18, 12] : [26, 18];
    const key = detail.join(":");
    if (this.geometryDetail !== key) {
      this.sphereGeo.dispose();
      this.sphereGeo = new THREE.SphereGeometry(1, detail[0], detail[1]);
      this.geometryDetail = key;
    }
    const buckets = new Map();
    this.nodes.forEach((node, index) => {
      const style = findStyle(node, this.mode);
      const key = `${style.key}:${style.tex}`;
      if (!buckets.has(key)) buckets.set(key, { style, ids: [], indices: [] });
      buckets.get(key).ids.push(node.id);
      buckets.get(key).indices.push(index);
    });

    const dummy = new THREE.Object3D();
    for (const bucket of buckets.values()) {
      const { style, ids, indices } = bucket;
      const material = this.material(style, style.tex);
      const mesh = new THREE.InstancedMesh(this.sphereGeo, material, Math.max(ids.length, 1));
      mesh.instanceMatrix.setUsage(THREE.DynamicDrawUsage);
      mesh.frustumCulled = true;
      mesh.userData.ids = ids;
      mesh.userData.style = style;
      const color = new THREE.Color();
      indices.forEach((nodeIndex, position) => {
        const node = this.nodes[nodeIndex];
        if (node.kind === "finding" && this.mode !== "execution") {
          color.setHex(SEVERITY_COLOR[node.severity] || style.color);
        } else {
          color.setHex(style.color);
        }
        mesh.setColorAt(position, color);
        dummy.position.set(0, 0, 0);
        dummy.scale.setScalar(0.001);
        dummy.updateMatrix();
        mesh.setMatrixAt(position, dummy.matrix);
      });
      mesh.instanceColor.needsUpdate = true;
      this.scene.add(mesh);
      this.nodeGroups.push({ mesh, ids, indices, style });
    }
    this.refreshColors();
    this.buildLabelPool();
  }

  refreshColors() {
    const color = new THREE.Color();
    const needle = this.search.toLowerCase();
    const focused = this.focusId != null;
    for (const group of this.nodeGroups) {
      group.indices.forEach((nodeIndex, position) => {
        const node = this.nodes[nodeIndex];
        const style = findStyle(node, this.mode);
        let hex = node.kind === "finding" && this.mode !== "execution"
          ? SEVERITY_COLOR[node.severity] || style.color
          : style.color;
        color.setHex(hex);
        const match = needle
          ? String(node.label).toLowerCase().includes(needle) || String(node.kind).toLowerCase().includes(needle)
          : false;
        if (needle && !match) color.multiplyScalar(0.22);
        if (focused && this.focusSet && !this.focusSet.has(node.id)) color.multiplyScalar(0.2);
        if (match) color.lerp(new THREE.Color(0xbfe9f7), 0.55);
        group.mesh.setColorAt(position, color);
      });
      group.mesh.instanceColor.needsUpdate = true;
    }
  }

  buildLabelPool() {
    this.labels.textContent = "";
    this.labelEls = new Map();
    const density = this.nodes.length > 300 ? 26 : this.nodes.length > 100 ? 42 : MAX_LABELS;
    const cap = Math.min(density, this.nodes.length);
    for (let i = 0; i < cap; i += 1) {
      const el = document.createElement("div");
      el.className = "graph3d-label";
      el.style.display = "none";
      this.labels.appendChild(el);
    }
    this.labelSlots = Array.from(this.labels.children);
  }

  buildEdges() {
    if (this.edgeLines) {
      this.scene.remove(this.edgeLines);
      this.edgeLines.geometry.dispose();
      this.edgeLines.material.dispose();
    }
    const segments = this.edges.length;
    const positions = new Float32Array(segments * 6);
    const colors = new Float32Array(segments * 6);
    const color = new THREE.Color();
    this.edges.forEach((edge, index) => {
      color.setHex(EDGE_COLOR[edge.relation] || 0x2a4759);
      for (let v = 0; v < 2; v += 1) {
        colors[(index * 2 + v) * 3] = color.r;
        colors[(index * 2 + v) * 3 + 1] = color.g;
        colors[(index * 2 + v) * 3 + 2] = color.b;
      }
    });
    const geometry = new THREE.BufferGeometry();
    geometry.setAttribute("position", new THREE.BufferAttribute(positions, 3).setUsage(THREE.DynamicDrawUsage));
    geometry.setAttribute("color", new THREE.BufferAttribute(colors, 3).setUsage(THREE.DynamicDrawUsage));
    this.edgeColors = colors;
    this.edgeLines = new THREE.LineSegments(
      geometry,
      new THREE.LineBasicMaterial({
        vertexColors: true,
        transparent: true,
        opacity: 0.64,
        depthWrite: false,
      }),
    );
    this.edgeLines.frustumCulled = false;
    this.scene.add(this.edgeLines);
  }

  buildPulses() {
    this.pulseData = [];
    if (this.pulses) {
      this.scene.remove(this.pulses);
      this.pulses.geometry.dispose();
      this.pulses.material.dispose();
      this.pulses = null;
    }
    const edges = this.edges.slice(0, MAX_PULSES);
    if (!edges.length) return;
    const positions = new Float32Array(edges.length * 3);
    const colors = new Float32Array(edges.length * 3);
    const rand = mulberry(9187 + edges.length);
    edges.forEach((edge, index) => {
      this.pulseData.push({
        source: this.indexById.get(edge.source),
        target: this.indexById.get(edge.target),
        phase: rand(),
        speed: 0.12 + rand() * 0.18,
        finding: edge.relation === "has_finding",
      });
      colors[index * 3] = 0.42;
      colors[index * 3 + 1] = 0.78;
      colors[index * 3 + 2] = 0.92;
    });
    const geometry = new THREE.BufferGeometry();
    geometry.setAttribute("position", new THREE.BufferAttribute(positions, 3).setUsage(THREE.DynamicDrawUsage));
    geometry.setAttribute("color", new THREE.BufferAttribute(colors, 3));
    const material = new THREE.PointsMaterial({
      size: this.mode === "execution" ? 0.5 : 0.42,
      map: radialSprite("rgba(180,240,255,1)", "rgba(80,190,230,0)"),
      transparent: true,
      opacity: 0.9,
      depthWrite: false,
      blending: THREE.AdditiveBlending,
      vertexColors: true,
      sizeAttenuation: true,
    });
    this.pulses = new THREE.Points(geometry, material);
    this.pulses.frustumCulled = false;
    this.pulses.visible = !this.reducedMotion;
    this.scene.add(this.pulses);
  }

  buildOrbiters() {
    this.orbiterData = [];
    if (this.orbiters) {
      this.scene.remove(this.orbiters);
      this.orbiters.geometry.dispose();
      this.orbiters.material.dispose();
      this.orbiters = null;
    }
    const important = [];
    this.nodes.forEach((node, index) => {
      const style = findStyle(node, this.mode);
      if (node.kind === "target" || node.kind === "finding" || style.glow >= 0.9) {
        important.push(index);
      }
    });
    const rand = mulberry(4471 + important.length);
    important.slice(0, MAX_ORBITERS / 3).forEach((index) => {
      const count = this.reducedMotion ? 0 : 3;
      for (let i = 0; i < count; i += 1) {
        this.orbiterData.push({
          node: index,
          radius: this.radii[index] * (1.7 + rand() * 0.7),
          speed: 0.5 + rand() * 0.7,
          phase: rand() * Math.PI * 2,
          tilt: rand() * Math.PI,
          tone: this.mode === "execution" ? 0x74cfe4 : 0x7fd8ee,
        });
      }
    });
    if (!this.orbiterData.length) return;
    const geometry = new THREE.BufferGeometry();
    geometry.setAttribute(
      "position",
      new THREE.BufferAttribute(new Float32Array(this.orbiterData.length * 3), 3).setUsage(THREE.DynamicDrawUsage),
    );
    const colors = new Float32Array(this.orbiterData.length * 3);
    const color = new THREE.Color();
    this.orbiterData.forEach((item, index) => {
      color.setHex(item.tone);
      colors[index * 3] = color.r;
      colors[index * 3 + 1] = color.g;
      colors[index * 3 + 2] = color.b;
    });
    geometry.setAttribute("color", new THREE.BufferAttribute(colors, 3));
    const material = new THREE.PointsMaterial({
      size: 0.22,
      map: radialSprite("rgba(190,245,255,1)", "rgba(90,200,235,0)"),
      transparent: true,
      opacity: 0.85,
      depthWrite: false,
      blending: THREE.AdditiveBlending,
      vertexColors: true,
    });
    this.orbiters = new THREE.Points(geometry, material);
    this.orbiters.frustumCulled = false;
    this.orbiters.visible = !this.reducedMotion;
    this.scene.add(this.orbiters);
  }

  reheat() {
    this.physicsTicks = 0;
    this.settled = false;
    if (!this.velocities) return;
    this.velocities.fill(0);
  }

  // ----------------------------------------------------------------- physics

  step() {
    const count = this.nodes.length;
    if (!count || !this.positions) return;
    const pos = this.positions;
    const vel = this.velocities;
    const radii = this.radii;
    const cell = 4.2;
    const reach = 7.5;
    const grid = new Map();
    for (let i = 0; i < count; i += 1) {
      const cx = Math.floor(pos[i * 3] / cell);
      const cy = Math.floor(pos[i * 3 + 1] / cell);
      const cz = Math.floor(pos[i * 3 + 2] / cell);
      const key = `${cx},${cy},${cz}`;
      if (!grid.has(key)) grid.set(key, []);
      grid.get(key).push(i);
    }

    const fx = new Float32Array(count);
    const fy = new Float32Array(count);
    const fz = new Float32Array(count);
    const seen = new Set();
    for (let i = 0; i < count; i += 1) {
      const cx = Math.floor(pos[i * 3] / cell);
      const cy = Math.floor(pos[i * 3 + 1] / cell);
      const cz = Math.floor(pos[i * 3 + 2] / cell);
      for (let dx = -1; dx <= 1; dx += 1) {
        for (let dy = -1; dy <= 1; dy += 1) {
          for (let dz = -1; dz <= 1; dz += 1) {
            const bucket = grid.get(`${cx + dx},${cy + dy},${cz + dz}`);
            if (!bucket) continue;
            for (const j of bucket) {
              if (j === i) continue;
              const pair = i < j ? i * count + j : j * count + i;
              if (seen.has(pair)) continue;
              seen.add(pair);
              let ax = pos[j * 3] - pos[i * 3];
              let ay = pos[j * 3 + 1] - pos[i * 3 + 1];
              let az = pos[j * 3 + 2] - pos[i * 3 + 2];
              let dist = Math.sqrt(ax * ax + ay * ay + az * az);
              if (dist > reach) continue;
              if (dist < 0.001) {
                ax = (i - j) * 0.01 + 0.01;
                ay = 0.01;
                az = 0.005;
                dist = 0.02;
              }
              const minDist = radii[i] + radii[j] + 0.16;
              const push = dist < minDist ? (minDist - dist) * 0.55 : 0;
              const force = 2.9 / Math.max(dist * dist, 0.35) + push;
              const scale = force / dist;
              fx[i] -= ax * scale;
              fy[i] -= ay * scale;
              fz[i] -= az * scale;
              fx[j] += ax * scale * 0.8;
              fy[j] += ay * scale * 0.8;
              fz[j] += az * scale * 0.8;
            }
          }
        }
      }
    }

    const springs = this.mode === "execution" ? 0.05 : 0.028;
    for (const edge of this.edges) {
      const a = this.indexById.get(edge.source);
      const b = this.indexById.get(edge.target);
      if (a == null || b == null) continue;
      const ax = pos[b * 3] - pos[a * 3];
      const ay = pos[b * 3 + 1] - pos[a * 3 + 1];
      const az = pos[b * 3 + 2] - pos[a * 3 + 2];
      const dist = Math.sqrt(ax * ax + ay * ay + az * az) || 0.001;
      const rest = this.mode === "execution" ? 4.4 : 3.4 + radii[a] + radii[b];
      const stretch = (dist - rest) * springs;
      const ux = ax / dist;
      const uy = ay / dist;
      const uz = az / dist;
      fx[a] += ux * stretch;
      fy[a] += uy * stretch;
      fz[a] += uz * stretch;
      fx[b] -= ux * stretch * 0.85;
      fy[b] -= uy * stretch * 0.85;
      fz[b] -= uz * stretch * 0.85;
    }

    for (let i = 0; i < count; i += 1) {
      const parent = this.parent[i];
      if (parent >= 0) {
        const px = pos[parent * 3] - pos[i * 3];
        const py = pos[parent * 3 + 1] - pos[i * 3 + 1];
        const pz = pos[parent * 3 + 2] - pos[i * 3 + 2];
        const dist = Math.sqrt(px * px + py * py + pz * pz) || 0.001;
        if (dist > 7) {
          const pull = 0.012 * (dist - 7);
          fx[i] += (px / dist) * pull;
          fy[i] += (py / dist) * pull;
          fz[i] += (pz / dist) * pull;
        }
      }
      fx[i] -= pos[i * 3] * 0.0022;
      fy[i] -= pos[i * 3 + 1] * 0.0022;
      fz[i] -= pos[i * 3 + 2] * 0.0022;
      if (i === this.pinned) continue;
      let vx = (vel[i * 3] + fx[i] * 0.016) * 0.88;
      let vy = (vel[i * 3 + 1] + fy[i] * 0.016) * 0.88;
      let vz = (vel[i * 3 + 2] + fz[i] * 0.016) * 0.88;
      const speed = Math.sqrt(vx * vx + vy * vy + vz * vz);
      if (speed > 0.9) {
        vx = (vx / speed) * 0.9;
        vy = (vy / speed) * 0.9;
        vz = (vz / speed) * 0.9;
      }
      vel[i * 3] = vx;
      vel[i * 3 + 1] = vy;
      vel[i * 3 + 2] = vz;
      pos[i * 3] += vx;
      pos[i * 3 + 1] += vy;
      pos[i * 3 + 2] += vz;
      const length = Math.sqrt(pos[i * 3] ** 2 + pos[i * 3 + 1] ** 2 + pos[i * 3 + 2] ** 2);
      if (length > 46) {
        const factor = 46 / length;
        pos[i * 3] *= factor;
        pos[i * 3 + 1] *= factor;
        pos[i * 3 + 2] *= factor;
      }
    }
    this.physicsTicks += 1;
    const limit = count > 500 ? PHYSICS_TICKS : 260;
    if (this.physicsTicks >= limit) this.settled = true;
  }

  renderPosition(index, out) {
    const pos = this.positions;
    out.set(pos[index * 3], pos[index * 3 + 1], pos[index * 3 + 2]);
    if (this.settled && !this.reducedMotion) {
      const phase = index * 1.7;
      out.x += Math.sin(this.time * 0.32 + phase) * 0.035;
      out.y += Math.cos(this.time * 0.27 + phase * 1.3) * 0.03;
      out.z += Math.sin(this.time * 0.23 + phase * 0.7) * 0.035;
    }
    return out;
  }

  updateNodes() {
    const now = performance.now();
    const age = Math.min(1, (now - this.scaleStart) / 520);
    const eased = 1 - Math.pow(1 - age, 3);
    const dummy = new THREE.Object3D();
    const temp = new THREE.Vector3();
    for (const group of this.nodeGroups) {
      group.indices.forEach((nodeIndex, position) => {
        const target = this.scales[nodeIndex] < 1 ? this.scales[nodeIndex] + (1 - this.scales[nodeIndex]) * eased : 1;
        this.scales[nodeIndex] = Math.max(this.scales[nodeIndex], target);
        const size = this.radii[nodeIndex] * this.scales[nodeIndex];
        this.renderPosition(nodeIndex, temp);
        dummy.position.copy(temp);
        dummy.scale.setScalar(size);
        dummy.updateMatrix();
        group.mesh.setMatrixAt(position, dummy.matrix);
      });
      group.mesh.instanceMatrix.needsUpdate = true;
    }
  }

  updateEdges() {
    if (!this.edgeLines) return;
    const attribute = this.edgeLines.geometry.getAttribute("position");
    const array = attribute.array;
    const tempA = new THREE.Vector3();
    const tempB = new THREE.Vector3();
    this.edges.forEach((edge, index) => {
      const a = this.indexById.get(edge.source);
      const b = this.indexById.get(edge.target);
      if (a == null || b == null) return;
      this.renderPosition(a, tempA);
      this.renderPosition(b, tempB);
      array[index * 6] = tempA.x;
      array[index * 6 + 1] = tempA.y;
      array[index * 6 + 2] = tempA.z;
      array[index * 6 + 3] = tempB.x;
      array[index * 6 + 4] = tempB.y;
      array[index * 6 + 5] = tempB.z;
    });
    attribute.needsUpdate = true;
  }

  updatePulses(dt) {
    if (!this.pulses || this.reducedMotion) return;
    const attribute = this.pulses.geometry.getAttribute("position");
    attribute.array.fill(0);
    const tempA = new THREE.Vector3();
    const tempB = new THREE.Vector3();
    this.pulseData.forEach((pulse, index) => {
      if (pulse.source == null || pulse.target == null) return;
      const boost = performance.now() < this.activityBoost ? 2.2 : 1;
      pulse.phase = (pulse.phase + pulse.speed * dt * boost) % 1;
      this.renderPosition(pulse.source, tempA);
      this.renderPosition(pulse.target, tempB);
      attribute.array[index * 3] = tempA.x + (tempB.x - tempA.x) * pulse.phase;
      attribute.array[index * 3 + 1] = tempA.y + (tempB.y - tempA.y) * pulse.phase;
      attribute.array[index * 3 + 2] = tempA.z + (tempB.z - tempA.z) * pulse.phase;
    });
    attribute.needsUpdate = true;
  }

  updateOrbiters() {
    if (!this.orbiters || this.reducedMotion) return;
    const attribute = this.orbiters.geometry.getAttribute("position");
    const temp = new THREE.Vector3();
    this.orbiterData.forEach((item, index) => {
      this.renderPosition(item.node, temp);
      const angle = this.time * item.speed + item.phase;
      const radius = item.radius;
      attribute.array[index * 3] = temp.x + Math.cos(angle) * radius;
      attribute.array[index * 3 + 1] = temp.y + Math.sin(angle) * Math.sin(item.tilt) * radius;
      attribute.array[index * 3 + 2] = temp.z + Math.sin(angle) * Math.cos(item.tilt) * radius;
    });
    attribute.needsUpdate = true;
  }

  updateLabels() {
    const camPos = this.camera.position;
    const selected = this.selection;
    const focus = this.focusSet;
    const needle = this.search.toLowerCase();
    const candidates = [];
    for (let i = 0; i < this.nodes.length; i += 1) {
      const node = this.nodes[i];
      const style = findStyle(node, this.mode);
      const match = needle ? String(node.label).toLowerCase().includes(needle) : false;
      const near = this.adjacency.get(node.id)?.length || 0;
      const px = this.positions[i * 3];
      const py = this.positions[i * 3 + 1];
      const pz = this.positions[i * 3 + 2];
      const dist = Math.hypot(px - camPos.x, py - camPos.y, pz - camPos.z);
      const priority =
        (node.id === selected ? 1000 : 0) +
        (match ? 700 : 0) +
        (node.kind === "target" ? 500 : 0) +
        (this.mode === "execution" ? 350 : 0) +
        (node.kind === "finding" ? 240 : 0) +
        near * 4 -
        dist * 2 +
        (focus?.has(node.id) ? 100 : 0);
      if (!match && !selected && node.id !== this.focusId && style.radius < 0.55 && this.nodes.length > 120) continue;
      candidates.push({ node, dist, priority });
    }
    candidates.sort((a, b) => b.priority - a.priority);
    this.labelSlots.forEach((el) => {
      el.style.display = "none";
      el.classList.remove("match", "selected", "kind-finding", "kind-target");
    });
    const placed = [];
    const temp = new THREE.Vector3();
    let slot = 0;
    for (const item of candidates) {
      if (slot >= this.labelSlots.length) break;
      const index = this.indexById.get(item.node.id);
      if (index == null) continue;
      this.renderPosition(index, temp);
      temp.project(this.camera);
      if (temp.z > 1) continue;
      const x = (temp.x * 0.5 + 0.5) * this.host.clientWidth;
      const y = (-temp.y * 0.5 + 0.5) * this.host.clientHeight;
      const width = Math.min(190, String(item.node.label).length * 6.2 + 12);
      const left = x - width / 2;
      const top = y + 12;
      const required = item.node.id === selected || item.node.id === this.focusId || item.node.kind === "target";
      const overlaps = placed.some(
        (box) => left < box.left + box.width + 4 && left + width + 4 > box.left && top < box.top + box.height + 3 && top + 17 + 3 > box.top,
      );
      if (overlaps && !required) continue;
      placed.push({ left, top, width, height: 17 });
      const el = this.labelSlots[slot];
      slot += 1;
      el.textContent = item.node.label;
      el.dataset.id = item.node.id;
      el.style.display = "block";
      el.style.transform = `translate(-50%, 0) translate(${x.toFixed(1)}px, ${top.toFixed(1)}px)`;
      el.classList.toggle("selected", item.node.id === selected);
      el.classList.toggle("match", needle && String(item.node.label).toLowerCase().includes(needle));
      el.classList.toggle("kind-finding", item.node.kind === "finding");
      el.classList.toggle("kind-target", item.node.kind === "target");
      el.style.zIndex = required ? "3" : "1";
    }
  }

  updateCoreGlow() {
    if (!this.coreGlow) return;
    const index = this.nodes.findIndex((node) => node.kind === "target");
    if (index < 0) {
      this.coreGlow.visible = false;
      return;
    }
    const temp = new THREE.Vector3();
    this.renderPosition(index, temp);
    this.coreGlow.visible = true;
    this.coreGlow.position.copy(temp);
    const scale = this.radii[index] * (4.2 + Math.sin(this.time * 0.8) * 0.2);
    this.coreGlow.scale.set(scale, scale, 1);
  }

  updateRing() {
    if (this.selection == null) {
      this.ring.visible = false;
      return;
    }
    const index = this.indexById.get(this.selection);
    if (index == null) {
      this.ring.visible = false;
      return;
    }
    const temp = new THREE.Vector3();
    this.renderPosition(index, temp);
    this.ring.visible = true;
    this.ring.position.copy(temp);
    this.ring.quaternion.copy(this.camera.quaternion);
    this.ring.scale.setScalar(this.radii[index] * 1.22);
    this.ring.rotation.z = this.time * 0.4;
  }

  updateCamera(dt) {
    const goal = this.cameraGoal;
    const now = this.cameraNow;
    const rate = this.reducedMotion ? 1 : 1 - Math.pow(0.001, dt);
    now.theta += (goal.theta - now.theta) * rate;
    now.phi += (goal.phi - now.phi) * rate;
    now.radius += (goal.radius - now.radius) * rate;
    now.target.lerp(goal.target, rate);
    const sin = Math.sin(now.phi);
    this.camera.position.set(
      now.target.x + now.radius * sin * Math.sin(now.theta),
      now.target.y + now.radius * Math.cos(now.phi),
      now.target.z + now.radius * sin * Math.cos(now.theta),
    );
    this.camera.lookAt(now.target);
  }

  loop() {
    this.raf = requestAnimationFrame(this.loop);
    if (!this.active) return;
    const dt = Math.min(this.clock.getDelta(), 0.05);
    if (!this.reducedMotion) this.time += dt;

    if (!this.settled) {
      const steps = this.nodes.length > 700 ? 1 : 2;
      for (let i = 0; i < steps; i += 1) this.step();
    }
    if (this.settled && this.fitAfterSettle) {
      this.fitAfterSettle = false;
      this.fit();
    }
    this.updateCamera(dt);
    this.updateNodes();
    this.updateCoreGlow();
    this.updateEdges();
    this.updatePulses(dt);
    this.updateOrbiters();
    this.updateRing();
    this.renderer.render(this.scene, this.camera);
    this.updateLabels();

    this.frameCount += 1;
    const now = performance.now();
    if (now - this.lastFpsAt >= 1000) {
      this.fps = Math.round((this.frameCount * 1000) / (now - this.lastFpsAt));
      this.frameCount = 0;
      this.lastFpsAt = now;
    }
  }

  // -------------------------------------------------------------- selection

  select(id) {
    this.selection = id;
    this.updateRing();
    if (id) this.focusSet = null;
  }

  focus(id) {
    const index = this.indexById.get(id);
    if (index == null) return;
    const temp = new THREE.Vector3();
    this.renderPosition(index, temp);
    this.cameraGoal.target.copy(temp);
    this.cameraGoal.radius = Math.max(7, this.radii[index] * 11);
    this.focusId = id;
    this.focusSet = new Set([id, ...(this.adjacency.get(id) || [])]);
    this.selection = id;
    this.refreshColors();
    this.onSelect(id);
  }

  clearFocus() {
    this.focusId = null;
    this.focusSet = null;
    this.refreshColors();
  }

  fit() {
    if (!this.nodes.length || !this.positions) return;
    const xs = [];
    const ys = [];
    const zs = [];
    for (let i = 0; i < this.nodes.length; i += 1) {
      xs.push(this.positions[i * 3]);
      ys.push(this.positions[i * 3 + 1]);
      zs.push(this.positions[i * 3 + 2]);
    }
    const median = (values) => {
      const sorted = values.slice().sort((a, b) => a - b);
      return sorted[Math.floor(sorted.length / 2)];
    };
    const center = new THREE.Vector3(median(xs), median(ys), median(zs));
    const distances = [];
    for (let i = 0; i < this.nodes.length; i += 1) {
      distances.push(
        Math.hypot(
          this.positions[i * 3] - center.x,
          this.positions[i * 3 + 1] - center.y,
          this.positions[i * 3 + 2] - center.z,
        ) + this.radii[i],
      );
    }
    distances.sort((a, b) => a - b);
    const percentile = this.nodes.length < 40 ? 0.82 : this.nodes.length < 150 ? 0.92 : 0.97;
    const index = Math.min(distances.length - 1, Math.floor(distances.length * percentile));
    const span = Math.max(distances[index], 4);
    const fov = (this.camera.fov * Math.PI) / 180;
    const vertical = span / Math.sin(fov / 2);
    const horizontal = vertical / Math.min(1, this.camera.aspect);
    this.cameraGoal.target.copy(center);
    const minimum = this.nodes.length <= 2 ? 22 : 9;
    this.cameraGoal.radius = Math.max(minimum, Math.max(vertical, horizontal) * 1.04);
    this.clearFocus();
  }

  resetLayout() {
    if (!this.positions) return;
    this.positions.fill(0);
    this.velocities.fill(0);
    this.scales.fill(1);
    this.seedMissing();
    this.cameraGoal.target.set(0, 0, 0);
    this.cameraGoal.theta = 0.72;
    this.cameraGoal.phi = 1.12;
    this.cameraGoal.radius = 30;
    this.cameraNow.target.set(0, 0, 0);
    this.cameraNow.theta = 0.72;
    this.cameraNow.phi = 1.12;
    this.cameraNow.radius = 30;
    this.selection = null;
    this.clearFocus();
    this.reheat();
  }

  setSearch(text) {
    this.search = String(text || "").trim();
    this.refreshColors();
  }

  notifyActivity() {
    this.activityBoost = performance.now() + 2500;
  }

  stats() {
    return {
      fps: this.fps,
      nodes: this.nodes.length,
      edges: this.edges.length,
      drawCalls: this.renderer.info.render.calls,
      triangles: this.renderer.info.render.triangles,
      labels: this.labelSlots?.length || 0,
    };
  }

  // ------------------------------------------------------------------ camera

  pointerDown(event) {
    if (event.button !== 0 && event.button !== 1 && event.button !== 2) return;
    this.renderer.domElement.setPointerCapture?.(event.pointerId);
    const hit = this.hitTest(event);
    if (hit && event.button === 0) {
      this.drag = {
        node: hit.index,
        moved: false,
        startX: event.clientX,
        startY: event.clientY,
        plane: new THREE.Plane(),
        point: new THREE.Vector3(),
      };
      const position = new THREE.Vector3(
        this.positions[hit.index * 3],
        this.positions[hit.index * 3 + 1],
        this.positions[hit.index * 3 + 2],
      );
      this.camera.getWorldDirection(this.drag.plane.normal);
      this.drag.plane.setFromNormalAndCoplanarPoint(this.drag.plane.normal, position);
      this.pinned = hit.index;
      this.renderer.domElement.style.cursor = "grabbing";
      return;
    }
    this.drag = {
      rotate: event.button === 0,
      pan: event.button === 2 || event.button === 1 || event.shiftKey,
      x: event.clientX,
      y: event.clientY,
      moved: false,
    };
    this.renderer.domElement.style.cursor = "grabbing";
  }

  pointerMove(event) {
    this.pointerInside = true;
    this.pointer.set(event.clientX, event.clientY);
    if (!this.drag) {
      const hit = this.hitTest(event);
      this.renderer.domElement.style.cursor = hit ? "pointer" : "grab";
      return;
    }
    const dx = event.clientX - this.drag.x;
    const dy = event.clientY - this.drag.y;
    if (Math.abs(dx) + Math.abs(dy) > 3) this.drag.moved = true;

    if (this.drag.node != null) {
      const index = this.drag.node;
      const ndc = new THREE.Vector2(
        (event.clientX / this.host.clientWidth) * 2 - 1,
        -(event.clientY / this.host.clientHeight) * 2 + 1,
      );
      this.raycaster = this.raycaster || new THREE.Raycaster();
      this.raycaster.setFromCamera(ndc, this.camera);
      if (this.raycaster.ray.intersectPlane(this.drag.plane, this.drag.point)) {
        this.positions[index * 3] = this.drag.point.x;
        this.positions[index * 3 + 1] = this.drag.point.y;
        this.positions[index * 3 + 2] = this.drag.point.z;
        this.velocities[index * 3] = 0;
        this.velocities[index * 3 + 1] = 0;
        this.velocities[index * 3 + 2] = 0;
      }
      return;
    }
    if (this.drag.pan) {
      const scale = this.cameraGoal.radius * 0.0016;
      const right = new THREE.Vector3().setFromMatrixColumn(this.camera.matrix, 0);
      const up = new THREE.Vector3().setFromMatrixColumn(this.camera.matrix, 1);
      this.cameraGoal.target.addScaledVector(right, -dx * scale).addScaledVector(up, dy * scale);
    } else if (this.drag.rotate) {
      this.cameraGoal.theta -= dx * 0.006;
      this.cameraGoal.phi = Math.min(Math.PI - 0.12, Math.max(0.12, this.cameraGoal.phi - dy * 0.005));
    }
    this.drag.x = event.clientX;
    this.drag.y = event.clientY;
  }

  pointerUp(event) {
    if (!this.drag) return;
    const drag = this.drag;
    this.drag = null;
    this.renderer.domElement.style.cursor = "grab";
    if (drag.node != null) {
      this.pinned = -1;
      this.reheat();
      this.physicsTicks = Math.max(0, PHYSICS_TICKS - 160);
      if (!drag.moved) {
        const index = drag.node;
        this.select(this.nodes[index].id);
        this.onSelect(this.nodes[index].id);
      }
      return;
    }
    if (!drag.moved) {
      this.select(null);
      this.clearFocus();
      this.onSelect(null);
    }
    this.renderer.domElement.releasePointerCapture?.(event.pointerId);
  }

  wheel(event) {
    event.preventDefault();
    const factor = Math.exp(event.deltaY * 0.0012);
    this.cameraGoal.radius = Math.min(110, Math.max(4.5, this.cameraGoal.radius * factor));
  }

  doubleClick(event) {
    const hit = this.hitTest(event);
    if (!hit) return;
    const node = this.nodes[hit.index];
    if (this.focusId === node.id) {
      this.clearFocus();
      this.fit();
      return;
    }
    this.focus(node.id);
  }

  hitTest(event) {
    const rect = this.renderer.domElement.getBoundingClientRect();
    const ndc = new THREE.Vector2(
      ((event.clientX - rect.left) / rect.width) * 2 - 1,
      -((event.clientY - rect.top) / rect.height) * 2 + 1,
    );
    this.raycaster = this.raycaster || new THREE.Raycaster();
    this.raycaster.setFromCamera(ndc, this.camera);
    const meshes = this.nodeGroups.map((group) => group.mesh);
    const hits = this.raycaster.intersectObjects(meshes, false);
    if (!hits.length) return null;
    const hit = hits[0];
    const ids = hit.object.userData.ids;
    if (!ids || hit.instanceId == null) return null;
    const index = this.indexById.get(ids[hit.instanceId]);
    return index == null ? null : { index, node: this.nodes[index] };
  }

  dispose() {
    cancelAnimationFrame(this.raf);
    const canvas = this.renderer.domElement;
    canvas.removeEventListener("pointerdown", this.onPointerDown);
    canvas.removeEventListener("pointermove", this.onPointerMove);
    window.removeEventListener("pointerup", this.onPointerUp);
    canvas.removeEventListener("wheel", this.onWheel);
    canvas.removeEventListener("dblclick", this.onDouble);
    canvas.removeEventListener("pointerleave", this.onLeave);
    this.labels.removeEventListener("click", this.onLabelClick);
    this.nodeGroups.forEach((group) => {
      group.mesh.dispose();
      this.scene.remove(group.mesh);
    });
    this.nodeGroups = [];
    this.textures.forEach((texture) => texture.dispose());
    this.materials.forEach((material) => material.dispose());
    this.sphereGeo.dispose();
    this.ring.geometry.dispose();
    this.ring.material.dispose();
    if (this.edgeLines) {
      this.scene.remove(this.edgeLines);
      this.edgeLines.geometry.dispose();
      this.edgeLines.material.dispose();
    }
    if (this.pulses) {
      this.scene.remove(this.pulses);
      this.pulses.geometry.dispose();
      this.pulses.material.map?.dispose();
      this.pulses.material.dispose();
    }
    if (this.orbiters) {
      this.scene.remove(this.orbiters);
      this.orbiters.geometry.dispose();
      this.orbiters.material.map?.dispose();
      this.orbiters.material.dispose();
    }
    this.stars.geometry.dispose();
    this.stars.material.dispose();
    if (this.coreGlow) {
      this.scene.remove(this.coreGlow);
      this.coreGlow.material.map?.dispose();
      this.coreGlow.material.dispose();
    }
    this.envTexture?.dispose();
    this.renderer.dispose();
    this.renderer.domElement.remove();
    this.labels.remove();
  }
}
