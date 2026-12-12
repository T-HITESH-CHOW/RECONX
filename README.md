# RECONX

**AI-assisted reconnaissance and web security assessment framework.**

RECONX helps an authorized security researcher map a target's attack surface from one
environment: discover subdomains, resolve DNS, probe live services, collect historical
URLs, crawl, take screenshots, correlate findings, and review AI-proposed next steps.
Every step is persisted, and every active operation needs explicit operator approval.

> RECONX is for **authorized testing only**. You must have written permission before
> you point it at a system. Read [SECURITY.md](SECURITY.md).

---

## Status

This is a working alpha. The core engine, database, scope engine, eight tool adapters,
CLI, TUI, graph views, reports, setup wizard, doctor and AI operator are implemented and
tested. See [docs/PROJECT_STATUS.md](docs/PROJECT_STATUS.md) for the exact state, and
[MASTER_FEATURE_CHECKLIST.md](MASTER_FEATURE_CHECKLIST.md) for every requirement and
whether it is tested.

Do not confuse "implemented" with "verified against a live third-party service". The
project status document is explicit about what was and was not exercised.

## Features

- **Scope and safety engine** — include/exclude rules for domains, URLs, IPs and CIDR
  ranges; exclusions always win; private, loopback and reserved destinations are refused
  unless the scope itself contains private ranges; DNS resolution checks.
- **Safe execution engine** — one subprocess choke point, never `shell=True`, per-tool
  timeouts, process-group termination, bounded output, raw evidence with SHA-256.
- **Persistent intelligence** — SQLite + SQLAlchemy + Alembic. Scans, assets, endpoints,
  relations, executions, attempts, events, workflow nodes and edges, approvals, findings
  and artifacts. A retry always creates a new attempt; nothing is overwritten.
- **Eight tool integrations** — subfinder, dnsx, httpx (ProjectDiscovery), waymore,
  katana, gowitness, ffuf, nuclei. Each has its own adapter, parser and tests.
- **Three visual systems** — execution graph, attack-surface graph and execution
  timeline, all built from database rows, in the TUI and on the CLI.
- **Human-controlled AI** — OpenRouter with your own key, LangGraph workflow, Pydantic
  validated proposals, strict tool allowlist, evidence-only prompting. AI is optional.
- **Operator control** — approve, reject, pause, resume, cancel, inspect evidence.
  FFUF and nuclei always require approval.
- **Reports** — Markdown and HTML from stored evidence only.
- **Setup and doctor** — guided first run, environment diagnostics, tool detection,
  install guidance, custom binary paths.

## Architecture

```
CLI (Typer)  ─┐
TUI (Textual)─┼─> Orchestrator ──> Scope engine ──> Runner ──> tool adapters
              │        │                                  │
              │        ├──> Event emitter ──> EventBus    └──> artifacts (sha256)
              │        ├──> Repositories ──> SQLite (Alembic)
              │        └──> AI workflow (LangGraph) ──> approvals
              └──> Visualizations (NetworkX) / Reports
```

Full detail: [docs/architecture.md](docs/architecture.md).

## Requirements

- Python 3.12 or newer (tested on 3.12, 3.13 and 3.14)
- Linux (Kali/Ubuntu recommended) or macOS; Windows is supported with documented limits
- Optional external tools. RECONX starts without them and reports what is missing.
- Optional: an OpenRouter API key for the AI operator. Core recon does not need it.

## Installation

```bash
git clone https://github.com/T-HITESH-CHOW/RECONX.git
cd RECONX

python3 -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install --upgrade pip
pip install -r requirements.txt

python run.py setup
python run.py doctor
python run.py
```

Optional AI support:

```bash
pip install -r requirements-ai.txt
```

Optional development tools:

```bash
pip install -r requirements-dev.txt
```

You can also install the package itself, which gives you the `reconx` command:

```bash
pip install -e .
reconx --help
```

## Try it first, offline

No tools, no API key and no network are needed for this:

```bash
python run.py doctor
python run.py demo
```

The demo runs the real orchestrator, database, graph and report code in a temporary
workspace. It writes six fixture tool scripts, so **no target is contacted and the
discovered data is synthetic**. Use it to check the installation, the three views and
the report output.

## First-time setup

`python run.py setup` asks whether you want AI, stores your key in `.env` (never shown
again, never written to the database), detects the eight supported tools, lets you set
custom binary paths, creates the workspace and runs database migrations. It does not
delete an existing database and does not overwrite `.env` without confirmation.

Defaults:

| Item | Location |
| --- | --- |
| Workspace (Linux) | `$XDG_DATA_HOME/reconx` or `~/.local/share/reconx` |
| Workspace (macOS) | `~/Library/Application Support/reconx` |
| Workspace (Windows) | `%APPDATA%\reconx` |
| Database | `<workspace>/reconx.db` |
| Evidence | `<workspace>/artifacts/<scan-id>/` |
| Screenshots | `<workspace>/screenshots/<scan-id>/` |
| Reports | `<workspace>/reports/` |
| Exports | `<workspace>/exports/` |
| Logs | `<workspace>/logs/` |

## OpenRouter configuration

RECONX uses OpenRouter with your own key. There is no RECONX account.

```bash
# .env (never commit this file)
AI_ENABLED=true
OPENROUTER_API_KEY=sk-or-v1-...
OPENROUTER_MODEL=vendor/model-name
AI_TIMEOUT=60
AI_MAX_TOKENS=4096
```

```bash
reconx ai test          # verifies the key and whether the model is listed
reconx ai disable       # core recon keeps working
reconx ai status        # shows configuration with the key masked
```

You choose the model. No model is hardcoded and no model is preferred.

## Security tools

| Tool | Purpose | Approval |
| --- | --- | --- |
| subfinder | passive subdomain enumeration | no |
| dnsx | DNS records and resolution | no |
| httpx | live hosts and HTTP services | no |
| waymore | historical URLs | no |
| katana | crawling | no |
| gowitness | screenshots | no |
| ffuf | content discovery | **yes** |
| nuclei | template checks | **yes** |

```bash
reconx tools list       # enabled state, version, path
reconx tools check      # availability plus install guidance
```

Kali renames ProjectDiscovery `httpx` to `httpx-toolkit` because the Python library owns
the `httpx` name. RECONX detects both and identifies tools by their version banner, not
by file name. See [docs/tool-installation.md](docs/tool-installation.md).

## Doctor

```bash
python run.py doctor
```

Checks Python version, virtual environment, required packages, configuration, workspace
permissions, database connection and migration state, every external tool, AI settings
and TUI availability. Results are `PASS`, `WARNING`, `FAIL` or `OPTIONAL`. A missing
optional tool is a warning, never a fatal error. The command exits non-zero only on
`FAIL`.

## Usage

```bash
reconx scan init example.com --note "PROGRAM-1234"
reconx scan init example.org --scope-file examples/scope.txt --note "PROGRAM-1234"
reconx scan start scan_20261212_120000_ab12cd
reconx scan status scan_20261212_120000_ab12cd
reconx scan pause  <scan-id>
reconx scan resume <scan-id>
reconx scan cancel <scan-id>
reconx scan retry  <scan-id> <execution-id>
reconx scan list

reconx approvals list    <scan-id>
reconx approvals approve <approval-id>
reconx approvals reject  <approval-id>

reconx graph show <scan-id>              # execution graph
reconx graph show <scan-id> --surface    # attack-surface graph
reconx graph show <scan-id> --timeline   # event timeline

reconx report generate <scan-id> [--format md|html|both]
reconx integrations status
reconx integrations export <scan-id>
reconx db init | db status
reconx config show | config path
reconx tui
```

`python run.py` with no arguments opens the terminal interface when a TTY is attached.
The scan is never started automatically.

### Active tools and retries

`ffuf` and `nuclei` are disabled by default in `config/tools.yaml`. When enabled, the scan
stops with a pending approval. Approve it, then run `reconx scan start <scan-id>` again:
completed stages are skipped and the approved tool runs once.

A failed tool creates a pending `retry` approval. After approval, `reconx scan retry`
creates a **new attempt** for that execution. Previous attempts stay in the database.

## Terminal interface

Monochrome, keyboard driven, five tabs: Scans, Execution, Surface, Timeline, Approvals.

| Key | Action |
| --- | --- |
| `r` | refresh |
| `s` | start selected scan |
| `p` / `u` / `x` | pause / resume / cancel |
| `a` / `d` | approve / reject selected approval |
| `Enter` | select row (scan or node) |
| `q` | quit |

Every number in the TUI comes from the database. There is no simulated progress.

## Friend testing

A step-by-step guide for someone installing RECONX for the first time is in
[docs/friend-testing.md](docs/friend-testing.md). It covers the offline demo, optional
AI setup, tool installation, scope files, a first scan, approvals and what to report if
something fails.

Example files live in [examples/](examples/):

- `examples/scope.txt` — scope file syntax, with exclusions
- `examples/tools.example.yaml` — tool config with comments

## Configuration

- `config/default.yaml` — workspace, database, timeouts, concurrency, output limits,
  rate limit, retention.
- `config/tools.yaml` — per-tool `enabled`, `binary`, `timeout`, `options`.
- `config/models.yaml` — notes for model selection.
- `.env` — secrets and AI settings. `RECONX_*` environment variables override YAML.

See [docs/configuration.md](docs/configuration.md).

## Troubleshooting

| Symptom | Action |
| --- | --- |
| `doctor` reports database FAIL | `reconx db init` |
| A tool is missing | `reconx tools check` for the exact install commands |
| httpx not detected on Kali | Install `httpx-toolkit`, or set `binary: /usr/bin/httpx-toolkit` |
| gowitness screenshots are empty | Install Chrome/Chromium; gowitness v3 needs it |
| `database is locked` | Only run one writer process; WAL and busy timeout are set |
| AI enabled but skipped | `reconx ai status`; check key, model and `requirements-ai.txt` |
| Want to test without a target | `python run.py demo` (fixture tools, synthetic data) |
| TUI does not start | Run in a real terminal; `doctor` reports TUI availability |

## Security and authorization

- Scope is checked before every tool run, on every parsed asset, and on redirect-like
  results. Private and reserved addresses are refused unless the scope is private.
- Targets and tool output are untrusted data. They never become instructions.
- No exploitation, evasion, credential attacks or unrestricted command execution.
- FFUF and nuclei require approval. AI proposals require approval and are limited to
  eight known tools with a fixed option set.
- Secrets live in `.env` with mode 600, are redacted from logs, and are never stored in
  the database.

Read [docs/security-model.md](docs/security-model.md) and [SECURITY.md](SECURITY.md).

## Roadmap

- PostgreSQL verification (schema is SQLAlchemy, migrations tested on SQLite).
- Live verification of the Burp Suite REST and Caido GraphQL clients.
- Richer attack-surface filtering in the TUI for very large scans.
- Optional FastAPI + React dashboard (not part of this release).
- Per-host concurrency and resumable tool runs.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). Run `ruff check .`, `ruff format --check .` and
`pytest` before you send a change.

## License

MIT — see [LICENSE](LICENSE). GoWitness is GPL-3.0; RECONX only invokes it as an external
program and does not link or redistribute its code.
