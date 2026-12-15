# RECONX

[![CI](https://github.com/T-HITESH-CHOW/RECONX/actions/workflows/ci.yml/badge.svg)](https://github.com/T-HITESH-CHOW/RECONX/actions/workflows/ci.yml)
![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-3776AB)
![License MIT](https://img.shields.io/badge/license-MIT-2f6f9f)
![Version 0.3.0](https://img.shields.io/badge/version-0.3.0-4b8bad)
[![Security policy](https://img.shields.io/badge/security-policy-2f6f9f)](SECURITY.md)

RECONX is a local, scope-checked reconnaissance and web-security assessment framework for
authorized testing. One command runs the enabled stages, stores every result and evidence
file, writes Markdown, HTML and JSON reports, and shows the execution pipeline and attack
surface in a terminal interface and a local dashboard.

> **Authorized use only.** Use RECONX only on systems you own or have written permission
> to test. The tools send real traffic. You are responsible for your targets, your scope
> and the law. RECONX has no exploitation, credential attacks, evasion or scope bypass.

**Release status:** v0.3.0 (alpha). The core workflow, CLI, TUI, dashboard, reports and
AI safety boundary are implemented and tested. Live OpenRouter analysis with a valid key
is **not verified**: no key was available in the validation environment. See
[Testing and verification](#testing-and-verification).

## Documentation map

| Document | What it covers |
| --- | --- |
| [docs/architecture.md](docs/architecture.md) | Module layout, dependency direction and execution flow |
| [docs/diagrams.md](docs/diagrams.md) | Architecture, reconnaissance pipeline and AI approval diagrams |
| [docs/ai-operator.md](docs/ai-operator.md) | AI operator user guide and free-model selection |
| [docs/ai-workflow.md](docs/ai-workflow.md) | Prompt, schema, grounding and approval internals |
| [docs/scope-and-safety.md](docs/scope-and-safety.md) | Scope rules, approvals and operator safety model |
| [docs/security-model.md](docs/security-model.md) | Technical controls and residual risk |
| [docs/command-reference.md](docs/command-reference.md) | Complete CLI reference |
| [docs/scanner-tools.md](docs/scanner-tools.md) | Tool adapters and configuration |
| [docs/compatibility.md](docs/compatibility.md) | Tested tool versions and compatibility policy |
| [docs/tui-guide.md](docs/tui-guide.md) | TUI sections and keys |
| [docs/dashboard.md](docs/dashboard.md) | Dashboard views, API and limits |
| [docs/pipeline.md](docs/pipeline.md) | Execution pipeline view |
| [docs/screenshot-checklist.md](docs/screenshot-checklist.md) | Screenshot inventory and capture checklist |
| [examples/sanitized-report.md](examples/sanitized-report.md) | Sanitized example report from the offline demo |
| [docs/PROJECT_STATUS.md](docs/PROJECT_STATUS.md) | Implemented, verified and unverified items |
| [CHANGELOG.md](CHANGELOG.md) | Release history |

## Purpose

Most reconnaissance setups are a folder of scripts, a loose target list and a spreadsheet.
RECONX puts the same pipeline behind one scope model, one database and one event history:

- **Scope is enforced in code** before a tool runs, before a result is stored and before
  an approved AI proposal executes.
- **Every action is recorded**: scans, executions, attempts, assets, relations, endpoints,
  findings, approvals, events and evidence with SHA-256 hashes.
- **Active tools never run silently.** `ffuf`, `nuclei`, retries and AI proposals need an
  approval row. Pause, resume and cancel work across processes.
- **Reports and graphs read stored rows only.** No simulated progress or demo nodes appear
  in live views.

## Key capabilities

| Area | What exists |
| --- | --- |
| Recon pipeline | subfinder, dnsx, httpx, waymore, katana, gowitness, ffuf and nuclei behind one registry |
| Scope engine | exact hosts, wildcards, label globs, IPs, CIDR ranges, exclusions and DNS safety checks |
| Persistence | SQLite with SQLAlchemy and Alembic; full scan, execution, attempt and event history |
| Human control | approvals, pause, resume, cancel and retry in the CLI, TUI and dashboard |
| Reports | Markdown, HTML and JSON from stored rows, with coverage limits and evidence hashes |
| Dashboard | local FastAPI app with token-guarded actions and a WebSocket stream that polls the database |
| Execution pipeline | input → processor → output graph from stored dependencies, with node details |
| TUI | compact Textual sections for overview, pipeline, surface, results, history, approvals, activity, reports and settings |
| AI operator | optional OpenRouter analysis, schema-validated proposals, evidence grounding, free models only and human approval |
| Integrations | URL/scope export for Burp Suite and Caido; both clients are mock-tested only |

## Architecture

```mermaid
flowchart LR
    CLI["Typer CLI"] --> ORCH["Orchestrator"]
    TUI["Textual TUI"] --> DB[("SQLite")]
    DASH["Local dashboard<br/>FastAPI + WebSocket"] --> DB
    ORCH --> SCOPE["Scope engine"]
    ORCH --> RUN["Runner<br/>argv only, no shell"]
    RUN --> TOOLS["Tool adapters<br/>8 external tools"]
    TOOLS --> PARSE["Parsers and normalizers"]
    PARSE --> DB
    ORCH --> DB
    ORCH --> EVENTS["Persistent event log"]
    AI["Optional AI operator<br/>LangGraph + OpenRouter"] --> ORCH
    REPORTS["Report generator<br/>Markdown, HTML, JSON"] --> DB
```

- `core/runner.py` is the only place that starts a process. It uses an argv list, a new
  process group, a timeout, byte and line caps, and redacted command artifacts.
- Tool adapters never import the orchestrator. They build argv and parse output.
- Every database write goes through `database/repositories.py`.
- The execution pipeline is a projection of `workflow_nodes`, `workflow_edges`,
  `executions` and `execution_attempts`. A restart shows the same graph.
- The AI operator is a separate module with a validated boundary into the orchestrator.
  The model receives evidence, not a shell.

More detail: [docs/architecture.md](docs/architecture.md) and
[docs/diagrams.md](docs/diagrams.md).

### Technology stack

| Layer | Actual components |
| --- | --- |
| Runtime | Python 3.12+ (verified on Python 3.14.10), asyncio, subprocess argv execution |
| CLI and TUI | Typer, Rich, Textual |
| Configuration and models | Pydantic, pydantic-settings, PyYAML, python-dotenv |
| Storage | SQLite, SQLAlchemy 2.x, Alembic migrations |
| Graphs and reports | NetworkX, SVG/HTML/Markdown/JSON report writers |
| Dashboard | FastAPI, Uvicorn, WebSocket endpoint, plain ES modules, SVG and CSS (no bundler, no WebGL) |
| AI operator (optional) | LangGraph, LangChain Core, OpenAI Python SDK, OpenRouter API, Pydantic schemas |
| External scanning tools | ProjectDiscovery subfinder, dnsx, httpx, katana and nuclei; waymore; gowitness; ffuf |
| Testing and CI | pytest, pytest-asyncio, respx, Ruff, custom repository security guard, GitHub Actions on Python 3.12, 3.13 and 3.14 |

## Installation

### Requirements

- Linux (Kali or Debian/Ubuntu recommended). macOS instructions exist but were not executed
  on this host. Native Windows is untested; WSL2 is the safer option.
- Python 3.12 or newer. The verified runtime is Python 3.14.10.
- External tools are optional. RECONX starts without them and records what is missing.
- Run `reconx doctor` after installation to see installed, latest stable and compatibility
  status for every tool.

### Linux (Kali)

```bash
sudo apt update
sudo apt install -y python3 python3-venv python3-pip git ffuf chromium
git clone https://github.com/T-HITESH-CHOW/RECONX.git
cd RECONX
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.txt
pip install -e .
```

Kali ships most ProjectDiscovery tools in `apt`. Install them and `waymore`:

```bash
sudo apt install -y subfinder dnsx httpx-toolkit katana nuclei gowitness
pip install waymore
```

Kali names ProjectDiscovery httpx `httpx-toolkit`. RECONX detects both names. If detection
fails, set `tools.httpx.binary` in `config/tools.yaml`. Debian, Ubuntu, macOS and Windows
steps are in [docs/installation.md](docs/installation.md) and
[docs/tool-installation.md](docs/tool-installation.md).

### Optional AI and development extras

```bash
pip install -r requirements-ai.txt     # LangGraph + OpenAI SDK
pip install -r requirements-dev.txt    # tests, Ruff, respx
pip install -e ".[ai]"                 # alternative editable install with the AI extra
```

Every command also works without installing the entry point: `python run.py <command>`.

### Verify the install

```bash
reconx --version
reconx doctor
reconx tools check
reconx config show
```

## First-run setup

The first `reconx` launch opens a short setup wizard:

```text
WELCOME TO RECONX
Before we begin, let's configure your environment.

Would you like to enable AI-powered analysis?
  1. Yes, enable AI.
  2. No, continue without AI.
```

**With AI:** enter your OpenRouter key at a masked prompt, then choose automatic selection
(recommended), a manual free model, or the `openrouter/free` router. RECONX reads the live
OpenRouter catalogue, keeps only models with zero prompt and completion prices and the
required text and structured JSON support, ranks them, and can test the chosen model before
it saves it. Get a key at <https://openrouter.ai/keys>.

**Without AI:** choose `2`. No key is needed. Reconnaissance, scanners, reports, the TUI
and the dashboard keep working, and AI is shown as disabled.

The wizard writes `AI_SETUP_COMPLETED=true` and does not ask again. An existing valid
configuration is kept as-is. Run `reconx setup` to change it later. If the OS keyring is
unavailable, the key goes into `.env` with mode `0600`; that file is excluded from Git and
is never written to SQLite or a report.

## CLI usage

Examples below use `reconx`; replace `example.com` with a target you are authorized to
test. `example.com` is reserved for documentation, but it is still a real host if you send
traffic to it.

```bash
# Check the environment and run the offline demo (no network traffic, synthetic data)
reconx doctor
reconx demo
reconx demo --workspace /tmp/reconx-demo

# Local lab only: private addresses require --allow-private
reconx scan http://127.0.0.1:8000 --allow-private --yes --no-browser

# Authorized scan with an authorization reference and an exclusion
reconx scan example.com --note "PROGRAM-1234" --exclude admin.example.com --yes

# Everyday scan management; internal scan ids are not needed
reconx history
reconx report
reconx report --format all
reconx stop

# Advanced scope-file workflow (interactive confirmation unless --yes)
reconx scans init example.org --scope-file examples/scope.txt --note "PROGRAM-1234" --yes
reconx scans start SCAN_ID   # SCAN_ID comes from: reconx history --ids

# Interfaces and inspection
reconx                  # open the TUI
reconx dashboard        # open the local dashboard for the current scan
reconx dashboard --port 9000 --no-browser
reconx approvals list
reconx graph show SCAN_ID --surface
```

The report form is `reconx report [scan-id] [--format md|html|json|both|all]`; the default
is the newest completed scan.

| Command | Action |
| --- | --- |
| `reconx` | Terminal interface (TUI); never starts a scan by itself |
| `reconx scan <target>` | Validate, run, report and open the dashboard for one assessment |
| `reconx history [--limit N] [--ids]` | Recent scans by target and date, newest first |
| `reconx report [scan-id] [--format ...]` | Write reports; default is the latest completed scan |
| `reconx stop [scan-id] [--all]` | Stop the current scan and its running tool |
| `reconx demo [--workspace DIR]` | Offline demo with fixture tools |
| `reconx doctor` | Check Python, database, workspace, tools, AI and TUI |
| `reconx setup [--non-interactive]` | First-run wizard |
| `reconx dashboard [--scan ID] [--port N] [--no-browser]` | Local dashboard |
| `reconx tools list` / `check` | Tool status and compatibility |
| `reconx ai status \| test \| analyze <scan-id> \| enable \| disable` | AI operator controls |
| `reconx scans list \| status \| pause \| resume \| cancel <scan-id>` | Advanced scan control |
| `reconx approvals list [scan-id] \| approve \| reject <id>` | Human decisions |
| `reconx graph show <scan-id> [--surface \| --timeline]` | Terminal graphs |
| `reconx reports generate <scan-id>` | Reports from stored evidence |
| `reconx integrations status \| export <scan-id>` | Burp and Caido export |
| `reconx config show \| path` / `reconx db init \| status` | Configuration and migrations |

`reconx scan` options: `--yes`, `--note`, `--exclude RULE` (repeatable), `--allow-private`,
`--no-browser`, `--config PATH`. Full reference:
[docs/command-reference.md](docs/command-reference.md).

## Reconnaissance pipeline

```mermaid
flowchart TD
    A["reconx scan TARGET"] --> B{"Scope, private-address<br/>and DNS checks"}
    B -->|refused| X["Exit with scope error"]
    B -->|allowed| C["Create scan row and authorization note"]
    C --> D["Recon stages: subfinder, dnsx, httpx,<br/>waymore, katana, gowitness"]
    D --> E["Active stages ffuf / nuclei<br/>(approval gated)"]
    E --> F["Persist assets, relations, endpoints,<br/>findings, evidence and events"]
    F --> G["Optional AI analysis"]
    G --> H["Proposals stored as approval rows"]
    H --> I["Operator decision"]
    I -->|approved| J["Re-check scope; run adapter through runner"]
    J --> K["One bounded AI follow-up pass"]
    K --> F
    F --> L["Markdown, HTML and JSON reports"]
    G --> L
    E --> M["Final status: completed,<br/>awaiting_approval, failed or cancelled"]
    L --> M
```

- A stage already marked `completed`, `failed`, `skipped` or `cancelled` is not run again
  by `scans start`.
- A failed or skipped stage is recorded and does not hide the other stages.
- Active tools (`ffuf`, `nuclei`), retries and every AI proposal need an approval row.
- `reconx scan` writes all three report formats after the run. `reconx report` rebuilds them
  from stored rows for an earlier scan.
- The dashboard and TUI show the stored workflow nodes and edges. They never invent a fixed
  chain.

## AI operator

The AI operator is optional and off by default. Core reconnaissance works without it and
without the optional AI packages installed.

It receives a capped evidence packet built from stored rows, with stable references such as
`asset:12`, `endpoint:4`, `finding:2`, `execution:exec_...` and `scan:scan_...`. It can only
produce schema-validated observations and proposals for the eight tool adapters. It cannot
run shell commands, modify the scope, supply a wordlist or URL, or start an operation
without an approval row.

```mermaid
flowchart LR
    A["Stored evidence<br/>assets, endpoints, findings,<br/>executions, failures"] --> B["Evidence packet<br/>capped, referenced, redacted"]
    B --> C["OpenRouter free model<br/>structured JSON request"]
    C --> D{"Schema and grounding<br/>validation"}
    D -->|invalid| E["One repair attempt<br/>then warning, no approval"]
    D -->|valid| F["Grounded analysis<br/>observations, gaps, proposals"]
    F --> G["Every proposal becomes<br/>an approval row"]
    G --> H{"Operator decision"}
    H -->|reject| I["No execution"]
    H -->|approve| J["Re-check scope;<br/>run through same runner"]
    J --> K["New evidence stored"]
    K --> L["One bounded follow-up analysis"]
    L --> G
```

The model output is checked in code:

- The tool must be one of the eight adapters. Options are limited to `severity`, `depth`,
  `targets`, `wordlist` and `url`; model `targets`, `wordlist` and `url` cannot widen the
  scope.
- Every proposal needs an existing evidence reference, a target host from stored data and
  an expected outcome.
- Uncited observations and proposals without valid references are removed and recorded as
  warnings.
- A rejected key, missing model, paid or unknown-price model, rate limit, timeout,
  malformed JSON, schema failure and context overflow each have a separate diagnostic.
  None creates a fake analysis.

**Free models only.** RECONX reads `GET https://openrouter.ai/api/v1/models` and accepts a
model only when prompt and completion prices are exactly zero, input and output include
text, structured JSON is supported and the model is not an embedding, reranking, image,
audio, music or video model. The `:free` suffix is not trusted. Eligible models are ranked
with visible weights; parameter count is not part of the score.

Selection modes:

| Mode | Stored setting | Behaviour |
| --- | --- | --- |
| Automatic | `AI_MODEL_MODE=auto` | Try up to three ranked free models with a real structured request; save the first working one |
| Manual | `AI_MODEL_MODE=manual` | Use the pinned `OPENROUTER_MODEL` |
| Router | `AI_MODEL_MODE=router` | Use `openrouter/free`; the actual model can vary, so analysis is not reproducible. A pinned model is preferred |

Pricing is checked again before each scan analysis and before any model switch. A paid or
unverifiable model stops the AI step with a warning; the rest of the scan continues. There
is no paid fallback and no request is moved to another model after it starts.

```bash
reconx ai status                    # mode, model and key state (never the key)
reconx ai models [--limit N]        # live eligible free models and ranking
reconx ai refresh                   # re-read the catalogue; no model change
reconx ai select                    # automatic, manual or router; tests before save
reconx ai mode auto|manual|router
reconx ai test [--model ID]         # pricing, availability, auth and structured JSON
reconx ai analyze <scan-id>         # one analysis of stored evidence; executes nothing
reconx ai setup                     # re-run the AI part of the wizard
reconx ai enable
reconx ai disable
```

`reconx ai test` exits `2` without a key and `1` when the key, model, price or structured
response fails. Configuration variables:

| Variable | Default | Meaning |
| --- | --- | --- |
| `AI_ENABLED` | `false` | Turn the operator on |
| `AI_MODEL_MODE` | `manual` | `auto`, `manual` or `router` |
| `AI_SETUP_COMPLETED` | `false` | Suppress the first-run wizard |
| `OPENROUTER_API_KEY` | empty | Your key; never logged, stored in the database or printed |
| `OPENROUTER_API_KEY_REF` | empty | OS keyring reference, used instead of the plain key when available |
| `OPENROUTER_MODEL` | built-in fallback id | Pinned model id or `openrouter/free` |
| `AI_TIMEOUT` / `AI_MAX_TOKENS` / `AI_MAX_ATTEMPTS` | `60` / `4096` / `2` | Request limits and bounded retry budget |
| `OPENROUTER_BASE_URL` | `https://openrouter.ai/api/v1` | API base URL |

Guides: [docs/ai-operator.md](docs/ai-operator.md) and
[docs/ai-workflow.md](docs/ai-workflow.md).

**Live verification status:** no OpenRouter API key was configured in the validation
environment. The public free catalogue and zero-price filters were checked on 14 and 15
Dec 2026, and a dummy invalid key confirmed the rejection path does not print the key. A
successful live analysis, model-specific JSON compliance and proposal quality remain
**not verified**.

## Scope enforcement and safety model

RECONX does not verify that you have permission. It records your confirmation and enforces
the scope you configure. That responsibility stays with you.

- `reconx scan` and `reconx scans init` require an explicit confirmation or `--yes`. Without
  a terminal, the command exits instead of assuming approval. The decision and optional
  `--note` reference are stored on the scan.
- The scope engine supports exact hosts (`example.com` covers the apex and subdomains),
  wildcards (`*.example.com` covers subdomains only), label globs, IP addresses, CIDR ranges
  and exclusions. Exclusions always win; an empty include list allows nothing.
- Private, loopback, link-local, multicast, reserved, CGNAT, documentation and benchmark
  ranges are refused unless `--allow-private` is set for a lab. IPv6 loopback, unique-local
  and link-local addresses follow the same rule.
- Checks run before a tool starts, on every parsed asset, on resolved DNS addresses and on
  every AI proposal target before execution.
- `core/runner.py` is the only process start path: argv list, no shell, timeout, process
  group termination, output caps and redacted command artifacts.
- Pause takes effect after the current tool finishes. Cancel terminates the process group
  with SIGTERM, then SIGKILL after five seconds.
- Secrets live only in the OS keyring, `.env` (mode `0600` where supported) or the
  environment. They are never written to SQLite, reports, logs, the TUI or the dashboard.
  `.env` is gitignored.
- Burp and Caido integrations export data only; their clients were tested with mocked HTTP,
  not a live instance.

Read [docs/scope-and-safety.md](docs/scope-and-safety.md),
[docs/security-model.md](docs/security-model.md) and [SECURITY.md](SECURITY.md).

## Scanner integrations

Latest stable versions were checked on 2026-12-14. The full matrix, policy and evidence are
in [docs/compatibility.md](docs/compatibility.md). The adapter guide is
[docs/scanner-tools.md](docs/scanner-tools.md) and installation steps are in
[docs/tool-installation.md](docs/tool-installation.md).

| Tool | Purpose | Approval | Tested version | Verification |
| --- | --- | --- | --- | --- |
| [subfinder](https://github.com/projectdiscovery/subfinder) | Passive subdomains | No | 2.17.0 | Live run and parser fixture |
| [dnsx](https://github.com/projectdiscovery/dnsx) | DNS records | No | 1.3.1 | Live run and parser fixture |
| [httpx](https://github.com/projectdiscovery/httpx) | Live HTTP services | No | 1.13.1 | Live local-lab run and parser fixture |
| [waymore](https://github.com/xnl-h4ck3r/waymore) | Historical URLs | No | 8.9 package | Installed; CLI flags checked; version detection failed and live archive run not verified |
| [katana](https://github.com/projectdiscovery/katana) | Crawling | No | 1.9.0 | Live local-lab run and parser fixture |
| [gowitness](https://github.com/sensepost/gowitness) | Screenshots | No | 3.2.2 | Live local-lab screenshot and parser fixture |
| [ffuf](https://github.com/ffuf/ffuf) | Content discovery | **Yes** | 2.3.0 | Local-lab run with wordlist and parser fixture |
| [nuclei](https://github.com/projectdiscovery/nuclei) | Template checks | **Yes** | 3.11.1 | Local-lab custom template and parser fixture |

Older versions inside the documented minimum range are reported as outdated, not as
verified. Versions below the minimum are not executed. `reconx doctor` and
`reconx tools check` show the installed version, latest stable version, compatibility
status and upgrade hint. A scan never upgrades a tool.

- `ffuf` and `nuclei` are off by default and always need an approval row. `ffuf` also needs
  a wordlist in `config/tools.yaml`; without one the stage is skipped with a recorded reason.
- `gowitness` needs Chrome or Chromium. Without it, the stage is skipped with a reason.
- Starting with v3.11, unsigned custom `javascript:` nuclei templates are skipped.
- Optional integrations: OpenRouter (AI operator), Burp Suite REST export and Caido GraphQL
  export. Burp/Caido are mock-tested only.

## TUI and dashboard

### Terminal interface (TUI)

Run `reconx` or `reconx tui` to open the Textual interface. It restores the newest active
scan, or the newest scan, and reads the same database as the dashboard.

Sections: `1` Overview, `2` Pipeline, `3` Surface, `4` Results, `5` History, `6` Approvals,
`7` Activity, `8` Reports, `9` Settings. Keys: `r` refresh, `s` start, `p` pause, `u`
resume, `x` cancel, `a` approve, `d` reject, `o` open report, `q` quit. Arrow keys move in
tables and trees.

The header shows target, status, elapsed time and active operation. Tool names use a fixed
column width; the inspector hides below 110 columns and navigation wraps instead of
clipping. The layout is tested at 80×24, 100×30, 120×40 and 160×50. Full guide:
[docs/tui-guide.md](docs/tui-guide.md).

### Local dashboard

```bash
reconx dashboard
reconx dashboard --port 9000 --no-browser
reconx dashboard --scan SCAN_ID
```

The dashboard runs at `http://127.0.0.1:8765/` and binds to localhost only. It rejects a
foreign `Host` or `Origin` header. Every state change (pause, resume, cancel, approval)
needs a per-process token that the server writes into the page; the token is not stored.
Report previews and output excerpts stay inside the workspace and are length-capped.

Views: **Overview** (stored counts, stage progress, recent events and AI panel),
**Pipeline** (2D input → processor → output graph with node details), **Attack Surface**
(separate 2D relationship graph), **Results** (findings, assets, evidence and comparison
with the previous completed scan), **History**, **Approvals**, **Activity**, **Reports** and
**Settings**. The URL hash keeps the current view. Full guide:
[docs/dashboard.md](docs/dashboard.md).

The WebSocket stream sends a snapshot and then polls the database once a second for new
events. It is not a publish/subscribe bus.

### Screenshots

These screenshots come from the current application. They use the offline demo scan
(`reconx demo`, fixture tools, synthetic data) so no third-party target is contacted.

![Operations overview](docs/screenshots/overview.png)

*Overview: stored counts, current operation, stage progress and recent events.*

![Execution pipeline](docs/screenshots/pipeline.png)

*Pipeline: target input, processor stages and stored outputs. The selected subfinder node
shows its real arguments, timings and attempt output.*

![Attack surface](docs/screenshots/attack-surface.png)

*Attack Surface: a 2D relationship graph built from assets, endpoints and findings.*

![Results](docs/screenshots/results.png)

*Results: findings, assets, evidence and scan comparison.*

![Approvals](docs/screenshots/approvals.png)

*Approvals: proposed operation, reason, scope, impact and approve/reject actions.*

![Reports](docs/screenshots/reports.png)

*Reports: Markdown, HTML and JSON files written for the scan.*

![Activity](docs/screenshots/activity.png)

*Activity: the stored event stream.*

![Terminal interface](docs/screenshots/tui-pipeline.png)

*TUI pipeline at 120×40: compact stage table, fixed tool-name column and context shortcuts.*

The three finding rows and one approval in the demo screenshots were inserted into the
temporary demo database as clearly identified demonstration data. They are not scanner
output. The screenshot inventory, provenance and re-capture checklist are in
[docs/screenshot-checklist.md](docs/screenshot-checklist.md).

## Attack-surface graph

The Attack Surface view is a separate 2D graph built from stored `assets`, `relations`,
`endpoints` and `findings`. It does not show execution dependencies.

- Target: blue anchor on the left.
- Domains and subdomains: middle-left column.
- IP addresses, services, technologies and certificates: middle-right column.
- Endpoints and findings: right columns.
- Findings use severity colour; other nodes use their stored kind.

Relationships are the stored edges only. Search hides non-matching nodes; two filters hide
findings or endpoints; clicking a node opens its stored fields and JSON data. Drag to pan,
use the wheel to zoom and press Fit to frame the graph. The surface graph is capped at
1,500 nodes by the server.

The **Pipeline** view answers a different question: what ran, in what order and why? It uses
`workflow_nodes`, `workflow_edges`, `executions` and `execution_attempts`, not the
attack-surface graph. See [docs/pipeline.md](docs/pipeline.md).

## Reports and evidence

`reconx scan` writes all three formats automatically. `reconx report` rebuilds them from
stored rows for an older scan.

| Format | Location |
| --- | --- |
| Markdown | `<workspace>/reports/<scan-id>-<target>-<timestamp>.md` |
| HTML | `<workspace>/reports/<scan-id>-<target>-<timestamp>.html` |
| JSON | `<workspace>/reports/<scan-id>-<target>-<timestamp>.json` |

Reports are registered as evidence with size and SHA-256 and can be opened from the
dashboard or TUI. They are built from stored rows only and list every stage that did not
complete, so missing coverage is visible. Scanner output is an observation, not a confirmed
vulnerability. Findings are reported only when a stored tool row produced them; no example
finding or placeholder is generated.

```bash
reconx report
reconx report --format all
reconx report <scan-id> --format json
```

See the [sanitized example report](examples/sanitized-report.md), generated from the
offline demo with local workspace paths shortened. Default workspace on Linux:
`~/.local/share/reconx`. Evidence files and tool output live under
`<workspace>/artifacts/<scan-id>/`.

## Testing and verification

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
pip install -e .

pytest -q
ruff check .
ruff format --check .
python tools/ci_security.py
```

The default suite runs offline: no network access, no external security tools and no paid
API calls. `tests/integration/test_real_latest_tools.py` is an opt-in local-lab test and is
skipped unless `RECONX_LIVE_TOOLS=1` is set:

```bash
RECONX_LIVE_TOOLS=1 pytest tests/integration/test_real_latest_tools.py
```

Local environment for the latest validation: Kali GNU/Linux Rolling, Python 3.14.10 in
`.venv`, Chromium 156 headless.

| Check | Result |
| --- | --- |
| `pytest -q` | **296 passed**, 0 failed, 1 skipped (297 collected) |
| `ruff check .` | clean |
| `ruff format --check .` | clean, 135 files |
| `python tools/ci_security.py` | clean, no secrets or unsafe shell execution |
| AI-disabled local lab | 15 Dec 2026: completed with 3 assets, 3 endpoints, 5 executions, 36 events and 0 findings; all three reports written |
| Scope validation | Private target refused without `--allow-private`; refused without `--yes` in a non-interactive shell |
| TUI | Current scan loaded; Pipeline view opened; `q` exited with code 0 |
| Dashboard | Current scan loaded in headless Chromium; no console errors; API and report checks passed |
| Pipeline and surface views | Stored nodes and edges rendered; Pipeline 9 nodes, surface 7 nodes from stored rows |
| Reports | JSON, Markdown and HTML metadata, counts, evidence hashes and coverage checked; no secret matches |
| AI live analysis | **Not tested:** no OpenRouter key configured |
| External tools | Latest stable probes and local-lab runs recorded in [docs/compatibility.md](docs/compatibility.md); waymore live archive unverified |
| CI workflow | GitHub Actions: lint, format, tests and package smoke test on Python 3.12/3.13/3.14; plus security job |

**Not verified:** a live OpenRouter analysis with a valid key, a completed waymore archive
run, Python 3.15.3, Chromium 159, Go 1.27.5, Burp/Caido against live servers, Windows and
macOS, and PostgreSQL migrations. See [docs/PROJECT_STATUS.md](docs/PROJECT_STATUS.md).

## Known limitations

- Live AI integration is implemented but has not been exercised with a real key, so
  model-specific JSON compliance, grounding compliance and proposal quality are unknown.
- Evidence grounding depends on the model citing supplied references. Output that ignores
  the citation format is removed, even when the prose may be useful.
- Adapter tests use fixture binaries and documented output shapes. New releases of a tool
  can change output and break a parser.
- `gowitness` needs Chrome or Chromium. Without it, the stage is skipped with a reason.
- `nuclei` templates download on first use and may need network access.
- `ffuf` needs a wordlist and is disabled by default.
- `waymore` 8.9 prints no version for `--version`, and a live archive run timed out at a
  provider rate limit.
- Only SQLite was exercised. The database layer accepts other URLs, but migrations were
  tested on SQLite only.
- The dashboard is local-only and not hardened for multi-user or remote exposure. Its live
  stream polls the database once a second; there is no event bus.
- The surface graph is capped at 1,500 nodes by the server.
- Tool versions are not stored with scan executions, so the pipeline shows a version only
  when another record provides it; the detail panel says when it is unavailable.
- Scan comparison needs an earlier completed scan of the same target. It compares stored
  rows, not exploitability.
- The web frontend is plain ES modules with no build step.
- Burp and Caido clients are mock-tested only.
- macOS and Windows paths exist in code but were not test-run.

## Roadmap

These are intentions, not shipped features:

- Validate a real OpenRouter completion and publish the observed model, schema compliance
  and failure handling.
- Complete a waymore live archive run and verify its output on a local lab.
- Test on macOS and Windows, or document WSL2 as the supported path.
- Validate migrations against PostgreSQL if that path is kept.
- Continue accessibility work on the pipeline and surface graphs, including keyboard
  selection and screen-reader summaries.
- Add saved scope profiles and scan replay after the core workflow.

No roadmap item is claimed as implemented.

## Contributing and security

Contributions are welcome. Read [CONTRIBUTING.md](CONTRIBUTING.md) before opening a pull
request. Use fixture data and a local lab for tool tests; never scan third-party systems.
Never commit `.env`, keys, scan databases, artifacts or screenshots with real target data.

Report vulnerabilities through a private security advisory or the contact process in
[SECURITY.md](SECURITY.md). Do not open a public issue for a vulnerability.

## License and acknowledgements

RECONX is released under the MIT License. See [LICENSE](LICENSE).

RECONX runs external tools as separate programs and does not link or redistribute their
code. Their licenses still apply:

- [subfinder](https://github.com/projectdiscovery/subfinder),
  [dnsx](https://github.com/projectdiscovery/dnsx),
  [httpx](https://github.com/projectdiscovery/httpx),
  [katana](https://github.com/projectdiscovery/katana) and
  [nuclei](https://github.com/projectdiscovery/nuclei) are MIT licensed.
- [ffuf](https://github.com/ffuf/ffuf) is MIT licensed.
- [gowitness](https://github.com/sensepost/gowitness) is GPL-3.0.
- [waymore](https://github.com/xnl-h4ck3r/waymore) is MIT licensed.
