# Orbital graph

The dashboard has three graph surfaces: Attack Surface, Execution Graph and Live
Activity. All three use the same engine and the same database projections.

## Rendering

- **Three.js 0.160.0**, vendored at `src/reconx/dashboard/static/three.module.min.js`
  (MIT). No CDN, no build step and no network request at runtime.
- One `WebGLRenderer` per view, created when the view first has data.
- Spheres are `InstancedMesh` groups, one group per material/texture. A 474-node scan
  uses 16 draw calls. Geometry detail drops with node count: 26×18 segments below 120
  nodes, 18×12 below 320, 14×10 above.
- Materials are `MeshStandardMaterial` with canvas-generated textures (core bands,
  brushed metal, grid, speckle, cracks), an equirectangular environment map and
  directional/rim lights. Findings use emissive orange and red.
- Labels are HTML elements, not WebGL text. They are projected each frame, capped at 26
  labels above 300 nodes, 42 above 100, and are skipped when they would overlap.
- Edges are one `LineSegments` buffer. Pulses are one `Points` cloud that moves along
  real edges. Orbital particles are one `Points` cloud around the root, findings and
  active workflow stages.

## Physics

`graph3d.js` runs a fixed-step 3D force simulation:

- grid-hashed node repulsion (27 neighbour cells, no O(n²) pass)
- spring attraction along every real edge, with a rest length based on node radius
- collision push when two spheres overlap
- weak pull toward the BFS parent, so related assets stay near their host
- centre gravity and a hard bounding radius
- velocity damping and a speed cap
- 260 ticks for a small graph, 420 above 500 nodes, then idle

When the simulation settles, the camera fits once to the final layout. Idle motion is a
small per-node drift. It is disabled in reduced-motion mode.

## Interactions

- drag a node: move it on the camera-facing plane, connected nodes follow through springs
- drag empty space: orbit; right-drag or shift-drag: pan; wheel: zoom
- click a node or its label: select and show the detail panel
- double-click: focus the node and its direct neighbours, dim the rest
- Fit, Reset, search highlight, 3D/2D switch and Motion switch in the toolbar

## Data

All node and edge data comes from `surface_graph()` and `execution_graph()` in
`dashboard/state.py`. Nothing is generated in the browser. Filters only hide nodes that
the operator unchecked. Search highlights, it does not invent nodes.

Live updates: a WebSocket event or a changed count schedules one throttled refresh of
`/api/scans/{id}`, `/graph` and `/execution`. New nodes scale in; removed nodes disappear
on the next snapshot. No event is fabricated.

## Execution states

| Status | Treatment |
| --- | --- |
| completed | restrained teal metal |
| running | bright cyan core, faster edge pulses |
| awaiting_approval | amber |
| failed / timed_out | red cracked surface |
| pending | dim grey |

Pulses travel along real `depends_on` edges.

## Fallback and limits

- If WebGL is unavailable, the original SVG renderer is used and the 3D control is
  disabled.
- The 3D control switches to the SVG renderer at any time.
- Reduced motion stops pulses, orbiters and idle drift; camera changes are instant.
- `dispose()` releases geometries, materials, textures, the renderer and the event
  listeners; `beforeunload` calls it for every live view.
- Server limits the surface graph to 1,500 nodes (`MAX_GRAPH_NODES`).

Measured with Chromium and ANGLE on an AMD Radeon 740M integrated GPU at 1600×1000:
474 nodes and 628 edges render at 60 fps with 16 draw calls and 119,452 triangles.
The in-page counter shows the same value. Software-only rendering (SwiftShader) is much
slower and is not representative.
