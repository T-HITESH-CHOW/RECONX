# Local dashboard

RECONX can show a scan in your browser while it runs. The dashboard is optional:
the CLI and the TUI work without it.

```bash
reconx dashboard                    # open the newest scan
reconx dashboard --scan <scan_id>   # open a specific scan
reconx dashboard --port 9000        # choose a port
reconx dashboard --no-browser       # print the URL only
reconx scan example.com --yes   # create, run, report and open the dashboard
```

`reconx scans start` also starts the dashboard, unless you pass `--no-browser`.
The server is a separate local process, so it stays open after the scan ends.

## What it reads

The dashboard reads the same SQLite database as the CLI. Every number and node
comes from stored rows: scans, assets, relations, endpoints, findings,
executions, workflow nodes, approvals, artifacts and events. Nothing is
simulated.

The header shows the real AI configuration: `ai · <model>` when enabled and
configured, `ai · off` otherwise. It never shows the key.

## Views

- **Overview** — counts, pipeline with durations, findings by severity, operator
  controls.
- **Attack Surface** — nodes for the target, subdomains, IPs, services,
  technologies, endpoints and findings; edges only from stored relations.
  Search, filter, pan, zoom, fit, minimap, legend, and export the visible graph
  as JSON. Click a node to see its stored fields.
- **Execution Graph** — workflow nodes, statuses and dependencies.
- **Live Activity** — the event stream, in order, without duplicates.
- **Findings**, **Assets**, **Evidence** — stored findings, host-like assets and
  every artifact with its size and SHA-256.
- **Approvals** — pending proposals can be approved or rejected from the page.
- **Reports** — the generated Markdown, HTML and JSON files; each opens in a new
  tab.
- **Settings** — read-only view of the scan, the AI state, the tool progress and
  the local address. It never shows the key.

The nav uses the URL hash (`#surface`, `#reports`, ...), so a view can be linked
or refreshed. A scan selector in the header switches between stored scans.

## Security

- Binds to `127.0.0.1` only. A foreign `Host` or `Origin` header is rejected.
- Every state change (pause, resume, cancel, approval) needs the per-process
  token that the server writes into the page. The token is not stored.
- The page never receives API keys or full file paths of artifacts.
- Report previews are limited to generated reports inside the workspace.
- Local only does not mean safe: any local user can reach the port. Close the
  process when you are done (`process` from a shell, or Ctrl+C in its terminal).

## API

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/api/health` | readiness and a stable database instance id |
| GET | `/api/scans` | scans and the active one |
| GET | `/api/scans/{id}` | summary, tools, approvals, reports |
| GET | `/api/scans/{id}/snapshot` | summary + both graphs + events |
| GET | `/api/scans/{id}/graph?findings=false` | attack surface |
| GET | `/api/scans/{id}/execution` | workflow graph |
| GET | `/api/scans/{id}/events?after=<seq>` | incremental events |
| POST | `/api/scans/{id}/control` | pause, resume, cancel |
| POST | `/api/approvals/{id}` | approve or reject |
| WS | `/ws/{scan_id}` | snapshot, then new events every second |

## Limits

- The live stream polls the database once a second. It is not a publish and
  subscribe bus.
- The graph is laid out by rings from the target. Very large scans can exceed
  the 1,500 node limit.
- Report preview shows the first 200,000 characters.
- The dashboard was checked in a headless browser on 13 Dec 2026 with a demo
  scan and with a real local-lab scan: every view, node selection, search, fit,
  reset, minimap, approval, report preview and the 900 px layout. Screenshots
  were temporary and are not committed.
- The tests cover the API, the websocket snapshot, the token guard, evidence
  listing, report indexing and the approval path.
