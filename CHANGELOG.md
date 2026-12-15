# Changelog

All notable changes are recorded here. Format follows Keep a Changelog. The project is
pre-1.0, so minor versions may change behaviour.

## [Unreleased]

Interface redesign, OpenRouter hardening and version-aware tool compatibility. No release
is tagged until a live AI analysis and the browser verification pass.

### Tool compatibility

- Added a central compatibility registry with latest stable, minimum supported, latest
  verified, tested versions, capabilities, flags and output format for all eight tools.
- `reconx doctor` and `reconx tools check` now show installed and latest stable versions,
  compatibility status and upgrade guidance. Unsupported versions are not executed.
- Added statuses for compatible, compatible with warning, outdated, unsupported, missing
  and version detection failed.
- Verified the latest stable tools against a local lab, captured real JSON/JSONL fixtures
  and fixed gowitness 3.2.2 `file_name` parsing. waymore 8.9 version detection and live
  archive execution remain unverified.

### First-run and free model selection

- Added a first-run wizard on `reconx`: welcome, enable/skip AI, masked OpenRouter key,
  free-model selection, tool detection, workspace and database. `AI_SETUP_COMPLETED`
  suppresses it on later launches; an existing valid configuration or database is not
  overwritten.
- Added live free-model discovery from `GET https://openrouter.ai/api/v1/models`. A model
  needs zero prompt and completion prices, text input/output and structured JSON support;
  embedding, reranking, image, audio, music, video and router entries are excluded. The
  `:free` suffix is not trusted.
- Added transparent ranking and automatic, manual or `openrouter/free` router selection,
  with model details, a test before saving and zero-price revalidation.
- Automatic mode validates up to three ranked free models. Before each scan analysis and
  before a switch, pricing is checked again. A free replacement can be saved with a
  warning; a request is never moved mid-flight and there is no paid fallback.
- Added `reconx ai setup|models|refresh|select|mode|test|status` controls. Keys use an OS
  keyring when available and otherwise `.env` mode `0600`.

### AI operator

- Evidence now carries stable `asset:`, `endpoint:`, `finding:`, `execution:` and
  `scan:` references plus stored relations, technologies and evidence excerpts.
- Proposals require evidence references, a concrete expected outcome and an approval
  flag. The approval row preserves all fields.
- Added evidence grounding: uncited observations and proposals are removed and recorded
  as warnings before any approval is created.
- `reconx ai test` now checks the free price and sends one small real completion, so it
  detects a rejected key instead of treating the public model list as proof.
- Added free-model alternatives for a missing model, without changing the configured
  model.
- Added diagnostics for rejected keys, missing models, rate limits, timeouts, network
  errors, malformed JSON, schema failures, context overflow and unsupported JSON mode.
- The dashboard now shows the analysis even when AI is currently disabled, plus
  observations, tool failures, grounding warnings, evidence references and expected
  outcomes.

### Changed

- Replaced the 3D orbital renderer with a 2D SVG execution pipeline and a separate 2D
  attack-surface graph. Removed Three.js and all WebGL assets.
- Rebuilt the Textual interface around nine compact sections with fixed tool-name
  columns, responsive layout and opaque backgrounds. Tested at 80x24 to 160x50.
- Normal scan commands no longer need an internal id: `reconx report`, `reconx stop`,
  `reconx dashboard` and the TUI restore the current scan.
- `reconx history` shows target, status and dates; `--ids` keeps the old view.
- Approvals list defaults to the current scan.

### Added

- Pipeline node details from real execution rows: command, timestamps, exit code,
  attempts, errors and bounded stdout/stderr.
- Scan comparison against the previous completed scan of the same target.
- History view, responsive navigation and live status in the dashboard.

### Removed

- `graph3d.js`, the vendored Three.js build, the orbital physics and the WebGL fallback.
- `docs/graph-3d.md`; replaced by `docs/pipeline.md`.

### Documentation

- Added user manuals: `docs/ai-operator.md`, `docs/scanner-tools.md`, `docs/tui-guide.md`
  and `docs/scope-and-safety.md`.
- Updated README, command reference, architecture, configuration, compatibility and project
  status to match the current CLI, TUI, first-run wizard and free-model system.
- Added `docs/diagrams.md` with architecture, reconnaissance pipeline and AI approval
  workflow diagrams; added `docs/screenshot-checklist.md` and
  `examples/sanitized-report.md` for public presentation.
- Corrected the licence file to the standard MIT text so GitHub detects the declared MIT
  licence, and refreshed GitHub topics.

### Fixed

- `reconx doctor` no longer fails on an optional external tool whose version cannot be
  read. Tool problems are warnings; only required component failures exit non-zero.
- The setup wizard now tells the user when OpenRouter rejects the API key, offers one retry
  with a different key, and otherwise continues without AI instead of looping in setup.
- `reconx ai mode manual` warns when the saved model is still `openrouter/free`.
- CLI scan creation now requires `--allow-private` for private and reserved targets; the
  previous `allow_private or None` default let auto-detection accept them.
- Scope target parsing no longer crashes on malformed bracketed URLs; invalid URLs return a
  clear scope error instead of a traceback.
- `reconx scans init --no-dns-check` now skips only the DNS lookup and still validates the
  target syntax and scope.
- Approved AI proposals and retries now use the selected binary override consistently, and
  detached dashboards inherit `RECONX_DATABASE_URL` from the launching process.

## [0.3.0] — 2026-12-13

AI operator validation pass and orbital graph redesign.

### Orbital graph

- Attack Surface, Execution Graph and Live Activity now have a 3D view. Nodes are
  instanced spheres with procedural metal textures, lighting and an environment map.
- The layout is a real force simulation: grid-hashed repulsion, edge springs, collision
  push, parent cluster pull, damping and settling. The camera fits the settled graph.
- Interaction: drag nodes, orbit, pan, zoom, click to select, double-click to focus a
  neighbourhood, fit, reset, search highlight and label collision avoidance.
- Real graph edges carry moving signals. Orbit particles mark the root, findings and
  active stages. Execution status uses its own colours from persisted workflow nodes.
- Live WebSocket events trigger a throttled refresh of the real graph data. New nodes
  scale in. No demo nodes or fake activity exist.
- A 3D/2D switch and a reduced-motion switch are in the toolbar. Without WebGL the
  dashboard uses the existing SVG renderer.
- Three.js 0.160.0 is vendored locally (MIT). No CDN and no build step.

### Added

- One bounded AI follow-up pass after approved operations run, so the model sees the
  new evidence. It runs once per scan and adds an `ai:followup` workflow node.
- `reconx ai analyze <scan-id>` runs a real analysis from stored evidence without
  starting a scan or creating approvals.
- `reconx ai test` now fails when the key works but the configured model is not listed.
- Each AI artifact stores an evidence reference: scan id, totals, counts and the SHA-256
  of the evidence packet that was sent.
- The dashboard Overview has an AI operator panel: model, summary, observations, gaps,
  next steps and proposals with their approval state.
- Retryable AI failures wait with bounded exponential backoff.

### Fixed

- **Scope bypass in AI proposals.** `options.targets` from the model replaced the
  approved target list, so a tool could be sent to another host. The options are now
  filtered against the scope, the approved target is always first, and `wordlist` and
  `url` from the model are ignored.
- A dependency or scope error in an approved proposal could fail the whole scan. The
  stage is now skipped or failed and recorded, and the scan continues.
- A missing or outdated tool in an approved proposal is skipped with its reason.
- Existing AI nodes kept the scan from using new evidence; the follow-up node fixes it.

## [0.2.0] — 2026-12-13

Product completion pass. No working feature was removed.

### Added

- `reconx scan <target>` runs a complete assessment in one command: scope check,
  scan creation, dashboard (started or reused), every enabled stage, live events,
  AI analysis, automatic Markdown/HTML/JSON reports and a final summary.
- The everyday commands are now `reconx`, `reconx scan <target>`, `reconx history`,
  `reconx report [scan-id]` and `reconx stop [scan-id]`. Advanced management is
  under `reconx scans ...`, `reconx reports ...`, `reconx graph ...` and
  `reconx approvals ...`.
- JSON reports, plus a coverage section that names every stage that did not
  complete. Reports are registered as evidence.
- Dashboard sections: Assets, Evidence and Settings. A scan selector switches
  between stored scans, the URL hash keeps the current view, and the attack-surface
  graph gained readable labels, a legend, a minimap and correct pointer targets.
- The TUI has Findings and Reports tabs.
- AI requests retry a bounded number of times, repair safe JSON defects, validate
  the schema and keep a failure artifact. Authentication errors are not retried.
- The dashboard launcher reuses a server only when it serves the same database.

### Fixed

- Nuclei v3 was detected as version 1.17 because the version probe read a Go
  compiler range from the banner. The probe now prefers a labelled version.
- A URL target lost its scheme and port, so later stages probed port 443 without
  the operator's path. The input target is stored with the scan and reused.
- gowitness reported a confusing exit code when Chrome was missing. It now skips
  the stage with a clear dependency message before the run.
- dnsx used `-d` and ignored the discovered subdomains. It now uses `-l` with an
  input file and never guesses a wordlist.
- Attack-surface labels were drawn at double their position and fell outside the
  canvas.
- Execution rows, event details and report rows no longer overflow the panel.
- An IP target no longer spends a minute in subfinder; the stage is skipped with a
  reason.

### Verified

- 198 automated tests pass; lint, format and the repository security guard pass.
- Real binaries on Kali: subfinder 2.17.0, dnsx 1.3.1, httpx 1.13.1, katana 1.9.0,
  gowitness 3.2.2, ffuf 2.3.0, nuclei 3.11.1. dnsx, httpx, katana and ffuf were
  executed against a local lab server; gowitness was probed but could not run
  because no Chrome/Chromium is installed.
- A full `reconx scan` against `http://127.0.0.1:9100` completed with 3 assets,
  2 endpoints and all three reports, and the dashboard rendered the same rows.

## [0.1.1] — 2026-12-12

Release-readiness fixes. No feature was removed.

### Fixed

- Doctor is now read-only. It no longer creates the SQLite file when it is missing, so a
  fresh install reports `WARNING` without side effects. A corrupted file, an inaccessible
  file or a directory in place of the file reports `FAIL`. A schema revision that is
  behind the migration head reports `WARNING`.
- The committed-secret check in CI could never fail: it ended with `|| true`. It is now
  `tools/ci_security.py`, which fails the job on a match, prints only path, line and rule
  name, and never prints the value. A tracked `.env` also fails the job.
- Duplicate Python classifiers in `pyproject.toml` were removed, and Ruff now targets
  Python 3.12.
- Setup refuses to overwrite a corrupted database file and reports the failure instead.

### Added

- Local browser dashboard (`reconx dashboard`): overview, attack-surface graph,
  execution graph, live events, findings, approvals and reports, all read from
  the existing database. It binds to 127.0.0.1 and needs a per-process token for
  every state change. See `docs/dashboard.md`.
- `reconx scan run <target>` creates and runs a scan in one step, and `scan start`
  starts the dashboard unless `--no-browser` is passed. The dashboard runs as its
  own local process, so it stays open after the scan ends.

### Changed

- CI actions upgraded to `actions/checkout@v6` and `actions/setup-python@v6`, which run on
  Node 24 instead of the retired Node 20. The workflow grants `contents: read` only.
- CI adds a package smoke test: the installed `reconx` command and `python -m reconx`.
- 157 automated tests pass, including new database-lifecycle and security-guard tests.

### Known limits

- Unchanged from 0.1.0: six adapters still lack a live run, OpenRouter has no live
  completion, Burp and Caido remain mocked, and Windows and macOS were not executed.

## [0.1.0] — 2026-12-12

First working alpha.

### Added

- Scope engine: include/exclude for hosts, wildcards, label globs, IPs and CIDR;
  exclusions win; private and reserved destinations refused by default; DNS resolution
  checks.
- Safe runner: single exec path, argv only, timeouts, process-group termination, byte and
  line caps, artifact writing.
- SQLite persistence with SQLAlchemy 2.0 and Alembic: 12 tables covering scans, assets,
  endpoints, relations, executions, attempts, events, workflow graph, approvals, findings
  and artifacts.
- Event system: persisted first, then published; monotonic per-scan sequence.
- Eight adapters: subfinder, dnsx, httpx (including Kali `httpx-toolkit`), waymore,
  katana, gowitness, ffuf, nuclei. Active tools are approval gated.
- Orchestrator: staged chain, resume that skips completed nodes, pause/resume/cancel via
  database status, retry with a new attempt.
- AI operator: OpenRouter client, LangGraph workflow, Pydantic proposal schemas, tool and
  option allowlists, evidence-only prompting, proposals stored as approvals.
- Terminal UI: Scans, Execution, Surface, Timeline and Approvals tabs with live refresh
  and a node inspector.
- CLI: setup, doctor, config, db, tools, ai, scan, approvals, graph, report, integrations,
  tui.
- Execution graph and attack-surface graph via NetworkX, ASCII renderers, timeline.
- Markdown and HTML reports built only from stored rows.
- Burp Suite REST and Caido GraphQL clients plus URL/scope export for both.
- Setup wizard with tool detection and custom binary paths; doctor with
  PASS/WARNING/FAIL/OPTIONAL.
- Offline demo (`reconx demo`): runs the real pipeline with fixture tools in a
  temporary workspace, no network traffic, synthetic data clearly labelled.
- Scope files (`reconx scan init --scope-file`), with `examples/scope.txt`.
- `examples/` directory and `docs/friend-testing.md` guide.
- 134 automated tests pass with no network and no paid API; `ruff check` and
  `ruff format --check` are clean.

### Known limits

- Six of the eight tools were not installed during development; their adapters are tested
  with fake binaries and vendor-shaped fixtures, not live binaries.
- Burp and Caido clients are mocked in tests; no live instance was available.
- No live OpenRouter completion was made (no key).
- SQLite only in practice. Windows and macOS are implemented but not executed.
- Pause takes effect at the next stage; a running tool is not frozen.
