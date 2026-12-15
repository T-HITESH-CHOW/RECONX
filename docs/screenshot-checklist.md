# Screenshot checklist

Use this checklist before refreshing the screenshots in the README or documentation.

## Provenance of the current screenshots

The PNG files in `docs/screenshots/` come from the running dashboard and TUI using the
offline demo scan (`reconx demo`). The demo uses fixture tools, synthetic data and the
reserved documentation domain `example.com`; it sends no network traffic. The three finding
rows and one approval visible in the demo were inserted as clearly labelled demonstration
data, not scanner output. Do not crop out that context or present demo data as a live test
result.

| File | View | Size | README use |
| --- | --- | --- | --- |
| `docs/screenshots/overview.png` | Dashboard: Overview | 1600×1000 | Yes |
| `docs/screenshots/pipeline.png` | Dashboard: Pipeline | 1600×1000 | Yes |
| `docs/screenshots/attack-surface.png` | Dashboard: Attack Surface | 1600×1000 | Yes |
| `docs/screenshots/results.png` | Dashboard: Results | 1600×1000 | Yes |
| `docs/screenshots/approvals.png` | Dashboard: Approvals | 1600×1000 | Yes |
| `docs/screenshots/reports.png` | Dashboard: Reports | 1600×1000 | Yes |
| `docs/screenshots/activity.png` | Dashboard: Activity | 1600×1000 | Yes |
| `docs/screenshots/tui-pipeline.png` | TUI: Pipeline at 120×40 | 1600×1000 | Yes |

Not currently captured: Dashboard History and Settings, TUI Overview/Results/Approvals at
120×40, and narrow mobile layout. Add only real captures when those views change.

## Before capture

- [ ] Build or install the current revision in a clean virtual environment.
- [ ] Run `reconx demo --workspace <temp-dir>` or use a local lab only.
- [ ] Confirm no real target, API key, token, `.env` content, or local username appears on
      screen or in a tooltip, report path or browser tab.
- [ ] Confirm demo labels and the synthetic-data caveat remain visible where the view shows
      findings or approvals.
- [ ] Open the dashboard on `http://127.0.0.1:8765/` with the demo workspace and current
      scan. Do not use a remote host.
- [ ] Set a fixed browser viewport of 1600×1000 for dashboard captures.

## Dashboard checklist

- [ ] Overview: target, status, stored counts, stage progress and recent events match the
      database; AI state is shown without a key.
- [ ] Pipeline: input, processor and output nodes show stored edges; selecting a node shows
      real command arguments, timings and attempt output.
- [ ] Attack Surface: graph nodes and edges match stored assets, endpoints and findings;
      search, filters and Fit work.
- [ ] Results: assets, endpoints, findings and scan comparison show stored rows only.
- [ ] Approvals: proposed operation, reason, scope, impact and decision buttons are visible.
- [ ] Reports: Markdown, HTML and JSON links point to files generated for the current scan.
- [ ] Activity: event stream matches stored events, without duplicates.
- [ ] Check the browser console for errors; there must be none.

## TUI checklist

- [ ] Start `TERM=xterm-256color reconx --config <config>` in a real terminal; confirm the
      header shows the demo target, status and elapsed time.
- [ ] Press `2` and confirm the Pipeline table shows real stage states, times, result counts
      and attempt details.
- [ ] Press `3` and confirm the Surface tree shows stored assets, endpoints and findings.
- [ ] Press `7` and confirm the Activity view shows stored events newest first.
- [ ] Press `8` and confirm Reports lists the generated files for the current scan.
- [ ] Press `q` and confirm exit code 0 and the terminal restores normally.
- [ ] Capture at 120×40 with a readable font; keep tool names and statuses visible.

## Save and verify

- [ ] Save PNGs under `docs/screenshots/` using the existing filenames.
- [ ] Keep the viewport dimensions recorded above unless a layout change requires an update.
- [ ] Check the images contain no real secrets or third-party target data.
- [ ] Run `git status --short`; do not commit temporary browser profiles, screenshots outside
      `docs/screenshots/`, or demo databases.
- [ ] Run the checks listed in the README testing section.
