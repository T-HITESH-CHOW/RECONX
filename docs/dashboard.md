# Local dashboard

RECONX can show a scan in your browser while it runs. The dashboard is optional: the
CLI and TUI work without it.

```bash
reconx dashboard                    # current scan, or the newest scan
reconx dashboard --port 9000        # choose a port
reconx dashboard --no-browser       # print the URL only
reconx dashboard --scan <scan_id>   # advanced: a specific internal id
reconx scan example.com --yes       # create, run, report and open the dashboard
```

`reconx scans start` also starts the dashboard unless you pass `--no-browser`.

## What it reads

The dashboard reads the same SQLite database as the CLI and TUI. Every number, node,
edge, event and report path comes from stored rows: scans, assets, relations, endpoints,
findings, executions, workflow nodes, approvals, artifacts and events. Nothing is
simulated.

The header shows the real AI configuration: `AI · <model>` when enabled and configured,
`AI needs key` when enabled without a key, and `AI off` otherwise. It never shows the key.

## Views

- **Overview** — stored counts, target, status, active operation, stage progress, recent
  events and a compact AI panel. Progress is finished stages divided by recorded stages;
  it is not a time estimate.
- **Pipeline** — 2D input → processor → output graph. Nodes come from `workflow_nodes`;
  edges come from `workflow_edges` and recorded `depends_on` values. Input edges exist
  only for stages with no recorded dependency. Drag to pan, wheel to zoom, use Fit and
  the minimap. Search dims non-matching nodes. Select a node to read its real command,
  start/end time, exit code, attempts, error and bounded stdout/stderr excerpts.
- **Attack Surface** — a separate 2D graph built from assets, relations, endpoints and
  findings. It does not show execution dependencies. Search, hide findings or endpoints,
  fit the view and export the graph as JSON. Click a node for its stored fields.
- **Results** — findings, assets, evidence and changes since the previous completed scan
  of the same target. A difference is not a vulnerability claim.
- **History** — scans by target and date. Select one to open it.
- **Approvals** — proposed operation, reason, target, scope, expected impact and the
  approve/reject actions.
- **Activity** — the stored event stream, newest first, without duplicates.
- **Reports** — generated Markdown, HTML and JSON files. Each opens in a new tab.
- **Settings** — read-only scan state, AI state and internal identifiers.

The URL hash keeps the current view (`#pipeline`, `#surface`, ...), so a view can be
linked or refreshed. The header selector switches scans by target and date.

## Rendering

The frontend is plain ES modules, SVG and CSS. There is no bundler, no Three.js, no
WebGL and no GPU particle system. Status colours are green for completed, blue for
running, amber for approval or paused, red for failed and grey for queued or skipped.
Edge animation is CSS only; it stops when the tab is hidden or when the operating system
requests reduced motion.

## Security

- Binds to `127.0.0.1` only. A foreign `Host` or `Origin` header is rejected.
- Every state change (pause, resume, cancel, approval) needs the per-process token that
  the server writes into the page. The token is not stored.
- The page never receives API keys.
- Report previews and tool output excerpts are read only when the file stays inside the
  dashboard workspace. Output excerpts are capped at 20,000 characters.
- Local only does not mean safe: any local user can reach the port. Close the process
  when you are done.

## API

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/api/health` | readiness and a stable database instance id |
| GET | `/api/scans` | scans and the active one |
| GET | `/api/scans/{id}` | summary, tools, approvals, reports |
| GET | `/api/scans/{id}/snapshot` | summary + surface + execution + events |
| GET | `/api/scans/{id}/graph?findings=false` | attack surface |
| GET | `/api/scans/{id}/execution` | workflow nodes with command, timing, results |
| GET | `/api/scans/{id}/executions/{execution_id}` | attempts and bounded output |
| GET | `/api/scans/{id}/comparison` | changes since the previous completed scan |
| GET | `/api/scans/{id}/events?after=<seq>` | incremental events |
| POST | `/api/scans/{id}/control` | pause, resume, cancel |
| POST | `/api/approvals/{id}` | approve or reject |
| WS | `/ws/{scan_id}` | snapshot, then new events every second |

## Limits

- The live stream polls the database once a second. It is not a publish/subscribe bus.
- The surface graph is capped at 1,500 nodes by the server.
- Tool versions are not stored in execution rows, so the node detail panel says when a
  version is not available.
- Scan comparison needs an earlier completed scan of the same target.
- Report preview shows the first 200,000 characters; tool output excerpts show 20,000.
- Screenshots in `docs/screenshots/` use the offline demo scan. Three finding rows and
  one approval were inserted as clearly labelled demonstration data.
