# RECONX master feature checklist

Legend: **D** = implemented, **T** = tested by the automated suite, **L** = limited or
not verified against a live service.

## Core framework

- [x] Modular src-based Python package (D, T)
- [x] Typer CLI + Rich output (D, T)
- [x] Textual TUI, monochrome, keyboard driven (D, T)
- [x] Configuration: YAML + env + `.env` (D, T)
- [x] Tool registry with per-tool settings (D, T)
- [x] Scope engine with includes/excludes (D, T)
- [x] Safe execution engine (D, T)
- [x] Event system with persistent ordering (D, T)
- [x] SQLAlchemy + Alembic + SQLite (D, T)
- [x] Structured logging with redaction (D, T)
- [x] Artifacts with SHA-256 and metadata (D, T)

## Reconnaissance adapters

- [x] subfinder (D, T with fake binary)
- [x] dnsx (D, T with fake binary; L real binary)
- [x] ProjectDiscovery httpx, including Kali `httpx-toolkit` (D, T; L real binary)
- [x] waymore, file-based output (D, T; L real binary)
- [x] katana (D, T; L real binary)
- [x] gowitness v3, JSONL sidecar + screenshots (D, T; L real binary)
- [x] ffuf, approval gated (D, T; L real binary)
- [x] nuclei, approval gated (D, T; L real binary)

## Proxy integrations

- [x] Burp Suite REST client (health, start scan, status) (L: mocked only)
- [x] Burp scope export (D, T)
- [x] Caido GraphQL client (health, project query) (L: mocked only)
- [x] Caido URL/sitemap export (D, T)

## AI operator

- [x] OpenRouter, bring your own key (D, T with fake client)
- [x] User-selectable model (D)
- [x] Connection test (D, T)
- [x] Structured proposals validated by Pydantic (D, T)
- [x] Tool allowlist and option allowlist (D, T)
- [x] LangGraph stateful workflow (D; T with fake client)
- [x] Evidence-only prompting and injection fencing (D, T)
- [x] Secret redaction (D, T)
- [x] Core recon works without AI (D, T)

## Human control

- [x] Approve / reject with audit rows (D, T)
- [x] Pause / resume / cancel via database status (D, T)
- [x] Retry requires approval and creates a new attempt (D, T)
- [x] Node inspector with attempts, metrics, errors, artifact paths (D, T)
- [x] AI proposals executable only after approval (D, T)

## Persistence

- [x] scans, assets, endpoints, asset_relations, executions, execution_attempts,
      execution_events, workflow_nodes, workflow_edges, approvals, findings, artifacts
      (D, T)
- [x] Execution graph reconstructable after restart (D, T)
- [x] Failed attempts kept (D, T)

## Visualization

- [x] Execution graph (D, T)
- [x] Attack-surface graph (D, T)
- [x] Execution timeline (D, T)
- [x] All three from database rows only (D, T)

## Reporting

- [x] Markdown report (D, T)
- [x] HTML report, escaped (D, T)
- [x] Evidence hashes and execution history in the report (D, T)
- [x] Findings default to `observed`; confirmation is manual (D, T)

## Installation and distribution

- [x] requirements.txt / requirements-ai.txt / requirements-dev.txt (D)
- [x] pyproject.toml with entry point (D, T by editable install)
- [x] run.py thin launcher (D, T)
- [x] .env.example, .gitignore, LICENSE (D, T)
- [x] Setup wizard (D, T)
- [x] Doctor with PASS/WARNING/FAIL/OPTIONAL (D, T)
- [x] Tool detection and install guidance (D, T)
- [x] Custom executable paths (D, T)
- [x] No Docker requirement (D)
- [x] Local browser dashboard, localhost only (D, T, checked in a headless browser)
- [x] `scan <target>` one-step validate, run, report and dashboard (D, T)
- [x] `history`, `report`, `stop` (D, T)
- [x] JSON, Markdown and HTML reports written automatically (D, T)

## Delivery

- [x] Automated test suite, no network, no paid API (D, T)
- [x] CI workflow (D)
- [x] Documentation set (D)
- [x] Published to GitHub (D, T by CI and a fresh clone)
