# Execution graph

The execution graph answers: **what is RECONX doing, in what order, and why?**

It is not a drawing of a plan. Each node is a row in `workflow_nodes` plus, when a tool
ran, an `executions` row and its `execution_attempts`.

## Node kinds

| Kind | Meaning |
| --- | --- |
| `tool` | a recon adapter stage |
| `ai` | the AI analysis stage |
| `approval` | an active tool waiting for, or driven by, an approval |

## Node statuses

`pending`, `running`, `completed`, `failed`, `skipped`, `cancelled`, `awaiting_approval`.

Glyphs in the CLI and TUI:

```
[ ] pending    [>] running    [x] completed    [!] failed
[-] skipped    [c] cancelled  [?] awaiting approval
```

## Shape

```
`- [x] subfinder 0.0s  new_assets=2
   |- [x] dnsx 0.0s  new_assets=2
   |- [x] httpx 0.1s  new_assets=5  new_endpoints=2
   |- [x] waymore 0.1s
   |- [x] katana 0.1s  new_endpoints=2
   |- [x] gowitness 0.1s
   |- [x] ai analysis
   `- [?] nuclei  awaiting approval
```

Edges come from `workflow_edges`; the tree is rendered by
`visualization/render.py:render_execution_graph`.

## What a node shows

- label, kind, status
- attempts count (more than one means a retry happened)
- summed duration from attempt timestamps
- metrics recorded from real parsed output: `new_assets`, `new_endpoints`, `findings`,
  `hosts`, `live`, `matches`, `duration_s`, `exit_code`, `truncated`
- error text for failed or cancelled nodes

## Inspector

Selecting a node in the TUI shows its execution id, attempts, duration, exit code, error,
metrics, every attempt with exit code and line count, and the artifact paths. The same
data is available from `reconx scans status <scan-id>`.

## Resume behaviour

`scan start` is idempotent. Nodes in `completed`, `failed`, `skipped` or `cancelled` are
not executed again. That is what makes this safe:

1. run a scan
2. approve a pending tool
3. run `scan start` again

Only the new work runs, and the graph keeps the earlier nodes and their attempts.

## Retry branches

A failed tool creates a retry approval. After approval, `reconx scans retry <scan>
<execution>` creates a new attempt on the same execution. The node keeps its place in the
graph; the attempt history shows the previous failure. Nothing is overwritten.

## Reconstruction

`build_execution_graph(database_url, scan_id)` reads only rows. Kill the TUI, restart the
machine, and the graph is identical. No state lives in memory between runs.

## Not a scheduler

The chain is fixed (subfinder → dnsx → httpx → waymore → katana → gowitness, then
assessment, then AI). RECONX does not build an arbitrary DAG at runtime. The graph is a
record of what happened and what waits for a decision.
