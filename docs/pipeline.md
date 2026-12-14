# Execution pipeline

The Pipeline view is a 2D SVG graph. It shows what ran, in what order, and which stored
rows each stage produced. It does not use Three.js, WebGL or a physics simulation.

## Data

| Element | Source |
| --- | --- |
| Input node | scan target, scope include/exclude counts, authorization note |
| Processor nodes | `workflow_nodes` for the scan |
| Edges | `workflow_edges` plus each node's persisted `depends_on` list |
| Input edge | added only when a stage has no recorded dependency |
| Result count | assets, endpoints and findings whose `source` equals the adapter |
| Output nodes | stored counts for assets, endpoints, findings and reports |
| Detail panel | `executions`, `execution_attempts`, bounded stdout/stderr |

No progress percentage is invented. A stage shows pending, queued, running, completed,
failed, timed out, skipped or awaiting approval exactly as stored.

## Layout

- Inputs are on the left, processors in the middle column, outputs on the right.
- Processors are ordered by dependency: a root and its dependants stay adjacent.
- More than twelve processors use two columns.
- Branches and merge points are the stored dependency edges, not a fixed chain.
- Edges are SVG cubic paths. Dashed edges are result edges derived from row sources.
- Running and approval edges use a CSS dash animation. Reduced motion stops it.

## Interaction

- Drag the canvas to pan and use the wheel to zoom around the pointer.
- Fit frames the whole graph. The minimap shows nodes and the current viewport.
- Search dims stages that do not match.
- Click a node to inspect real command arguments, start/end timestamps, exit code,
  attempt count, retry history, error text and stdout/stderr excerpts.
- Output nodes link back to Results and Reports.

## Performance

The graph is local SVG over one snapshot. It keeps no animation loop and no GPU context.
The stage list and minimap are redrawn only when the snapshot changes. Edge animation is
CSS and pauses when the browser tab is hidden.

No frame-rate benchmark is claimed. The prior WebGL renderer and its measurement were
removed with this interface.
