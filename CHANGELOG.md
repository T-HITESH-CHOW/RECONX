# Changelog

All notable changes are recorded here. Format follows Keep a Changelog. The project is
pre-1.0, so minor versions may change behaviour.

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
