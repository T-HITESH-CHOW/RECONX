# RECONX

[![CI](https://github.com/T-HITESH-CHOW/RECONX/actions/workflows/ci.yml/badge.svg)](https://github.com/T-HITESH-CHOW/RECONX/actions/workflows/ci.yml)
![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-3776AB)
![License MIT](https://img.shields.io/badge/license-MIT-2f6f9f)
![Version 0.3.0](https://img.shields.io/badge/version-0.3.0-4b8bad)

RECONX is a local, scope-checked reconnaissance and web-security assessment framework for
authorized testing. One command runs the enabled stages, stores every result, writes
reports, and shows execution and the attack surface in a compact SVG dashboard and a
terminal interface. Active stages and every AI proposal wait for a human decision.

> **Authorized use only.** Use RECONX only on systems you own or have written permission
> to test. The tools send real traffic. You are responsible for your targets, your scope
> and the law. RECONX has no exploitation, credential attacks, evasion or scope bypass.

**Release status:** v0.3.0 (alpha). The core workflow, CLI, TUI and dashboard are
implemented and tested. The interface uses a 2D SVG execution pipeline and a 2D attack
surface; it does not use WebGL. Live OpenRouter completion is **not verified** in this
environment because no API key was available. See
[Testing and verification](#testing-and-verification).

## First run

The first `reconx` launch opens a short setup wizard:

```text
WELCOME TO RECONX
Before we begin, let's configure your environment.

Would you like to enable AI-powered analysis?
  1. Yes, enable AI.
  2. No, continue without AI.
```

**With AI:** enter your OpenRouter key at a masked prompt, then choose **automatic**
selection (recommended), a **manual** free model, or the `openrouter/free` router. RECONX
reads the live OpenRouter catalogue, keeps only models with zero prompt and completion
prices and the required text and structured JSON support, ranks them, and can test the
chosen model before it saves it. Get a key at <https://openrouter.ai/keys>.

**Without AI:** choose `2`. No key is needed. Reconnaissance, scanners, reports, the TUI
and the dashboard keep working, and AI is shown as disabled.

The wizard writes `AI_SETUP_COMPLETED=true` and does not ask again. An existing valid
configuration is kept as-is. Run `reconx setup` to change it later, or use the AI commands
below to refresh the catalogue, test, or switch model. If the keyring is unavailable, the
key goes into the project `.env` with mode `0600`; that file is excluded from Git and is
never written to SQLite or a report.

## Why RECONX

Most recon setups are a folder of scripts, a loose target list and a spreadsheet. RECONX
puts the same pipeline behind one scope model and one database:

- **Scope is enforced in code** before a tool runs, before a result is stored and before
  an approved AI proposal executes.
- **Every action is recorded**: scans, executions, attempts, assets, relations,
  endpoints, findings, approvals, events and evidence with SHA-256 hashes.
- **Active tools never run silently.** `ffuf`, `nuclei`, retries and AI proposals need an
  approval row. Pause, resume and cancel work across processes.
- **Reports and the dashboard read stored rows only.** No simulated progress, no demo
  nodes in the live views.

## Key features

| Area | What exists |
| --- | --- |
| Recon pipeline | subfinder, dnsx, httpx, waymore, katana, gowitness, ffuf, nuclei behind one registry |
| Scope engine | exact hosts, wildcards, label globs, IPs, CIDR, exclusions, DNS safety checks |
| Persistence | SQLite with migrations; full scan, execution and attempt history |
| Human control | approvals, pause, resume, cancel, retry; in CLI, TUI and dashboard |
| Reports | Markdown, HTML and JSON from stored evidence, with coverage limits |
| Dashboard | local FastAPI app, compact SVG views, token-guarded actions, live WebSocket updates |
| Pipeline | input → processor → output graph from stored workflow dependencies; pan, zoom, minimap and node details |
| TUI | compact Textual sections for overview, pipeline, surface, results, history, approvals, activity, reports and settings |
| AI operator | optional OpenRouter analysis, schema-validated proposals, human approval, free models only |

## Screenshots

These screenshots come from the current application. They use the offline demo scan
(`reconx demo`) so no third-party target is contacted.

![Operations overview](docs/screenshots/overview.png)

*Overview: stored counts, current operation, stage progress and recent events.*

![Execution pipeline](docs/screenshots/pipeline.png)

*Pipeline: target input, processor stages and stored outputs. The selected subfinder
node shows its real arguments, timings and attempt output.*

![Attack surface](docs/screenshots/attack-surface.png)

*Attack Surface: a 2D relationship graph built from assets, endpoints and findings.*

![Results](docs/screenshots/results.png)

*Results: findings, assets, evidence and scan comparison.*

![Approvals](docs/screenshots/approvals.png)

*Approvals: proposed operation, reason, scope, impact and the approve/reject actions.*

![Reports](docs/screenshots/reports.png)

*Reports: the Markdown, HTML and JSON files written for the scan.*

![Terminal interface](docs/screenshots/tui-pipeline.png)

*TUI pipeline at 120×40: compact stage table, fixed tool-name column and context shortcuts.*

The three finding rows and one approval in the demo screenshots were inserted into the
temporary demo database as clearly identified demonstration data. They are not scanner
output. The screenshots use the offline `reconx demo` scan.

## Attack Surface

The Attack Surface view is a separate 2D graph built from `assets`, `relations`,
`endpoints` and `findings`. It does not show execution dependencies.

- Target: blue anchor on the left.
- Domains and subdomains: middle-left column.
- IP addresses, services, technologies and certificates: middle-right column.
- Endpoints and findings: right columns.
- Findings use severity colour; other nodes use their stored kind.

Relationships are the stored edges only. Search hides non-matching nodes, two filters
hide findings or endpoints, and clicking a node opens its stored fields and JSON data.
Drag to pan, use the wheel to zoom and press Fit to frame the graph.

## Execution pipeline

The Pipeline view answers a different question: what ran, in what order, and why?

- Input node: target, scope counts and authorization note.
- Processor nodes: only workflow stages recorded for this scan. Each shows the tool
  name, status, duration, attempts, result count and a short explanation.
- Output nodes: assets, endpoints, findings and reports with real stored counts.
- Edges: stored `depends_on` relationships. An input edge is added only for a stage
  with no recorded dependency. Result edges are drawn only when rows carry that
  adapter as their source.
- Branching and merge points follow the stored graph; the view does not invent a fixed
  chain.

Selecting a node shows the stored command arguments, start and end times, exit code,
attempts, retry history, error text and bounded stdout/stderr excerpts. Tool versions
are not stored in scan records, so the detail panel says so instead of guessing.

The frontend is plain ES modules with SVG and CSS. There is no React build step, no
Three.js, no WebGL and no GPU particle system. Pan, zoom, fit, minimap, search and
status colours are local operations over the snapshot.

## AI Operator and OpenRouter

The AI operator is optional and off by default. Core reconnaissance works without it.

| Capability | State |
| --- | --- |
| Evidence collection from stored rows | Implemented; stable `asset:`, `endpoint:`, `finding:` and `execution:` references; capped at about 60 KB |
| OpenRouter client, retries, bounded JSON repair | Implemented; tested with a fake client; real invalid-key rejection checked |
| Schema validation, evidence grounding and tool allowlist | Implemented; uncited observations and proposals are removed |
| Connection test | Implemented; checks the model list, zero price and one real completion |
| Scope-safe proposals | Implemented; out-of-scope options are dropped or refused |
| Human approval before execution | Implemented; every proposal creates an approval row |
| Follow-up pass after approved operations | Implemented; one bounded pass per scan |
| Dashboard AI panel and `reconx ai analyze` | Implemented |
| Real analysis with an OpenRouter key | **Not verified:** no OpenRouter API key was available in the validation environment |
| Free model discovery and ranking | Implemented; live catalogue checked on 14 Dec 2026; zero-price, text, chat and structured-output filters |

### Free model discovery and selection

User guide: [docs/ai-operator.md](docs/ai-operator.md). Internals and error table:
[docs/ai-workflow.md](docs/ai-workflow.md).

RECONX reads `GET https://openrouter.ai/api/v1/models` and does not trust the `:free`
suffix. A model enters the menu only when:

- its prompt and completion prices are exactly zero;
- its input and output modalities include text;
- it accepts structured JSON output (`response_format` or `structured_outputs`);
- it is not an embedding, reranking, image, audio, music or video model;
- it is not the `openrouter/free` router (that is offered separately).

Eligible models are ranked with visible weights: reasoning 30, tools 15, structured output
15 (20 with both structured parameters), context up to 20, provider reliability 10,
cybersecurity wording 5, and latency 0 because the catalogue has no reliable latency
field. Parameter count is not part of the score.

The wizard offers **automatic** selection (try up to three ranked free models until one
passes a real structured validation), **manual** selection (name, provider, id, context,
capabilities, zero price and availability, with an optional test), or **skip**.
`openrouter/free` is a separate routing choice: OpenRouter chooses a model per request,
so the actual model can vary and scan analysis is not reproducible. A pinned model is
preferred.

Automatic mode stores `AI_MODEL_MODE=auto`. If the selected model becomes unavailable or
a scan starts with a paid or unknown-price model, RECONX rechecks the free catalogue,
validates a replacement and tells you before switching. It never switches in the middle
of a request and never falls back to a paid model. Every scan checks the configured
model's current price before any analysis; if it cannot verify zero pricing, the AI step
stops with a warning and the rest of the scan continues.

**Configuration**

Use `reconx` or `reconx setup` for the guided path, or copy the example file:

```bash
cp .env.example .env
```

```ini
AI_ENABLED=true
AI_SETUP_COMPLETED=true
AI_MODEL_MODE=auto
OPENROUTER_API_KEY=your-key-here
OPENROUTER_MODEL=<a currently free model id>
```

| Variable | Default | Meaning |
| --- | --- | --- |
| `AI_ENABLED` | `false` | Turn the operator on |
| `AI_MODEL_MODE` | `manual` | `auto`, `manual` or `router` |
| `AI_SETUP_COMPLETED` | `false` | Suppresses the first-run wizard |
| `OPENROUTER_API_KEY` | empty | Your key; never logged, stored in the database or printed |
| `OPENROUTER_API_KEY_REF` | empty | OS keyring reference; used instead of the plain key when available |
| `OPENROUTER_MODEL` | built-in fallback id | Pinned model id or `openrouter/free`; the wizard and `ai select` write a current id |
| `AI_TIMEOUT` | `60` | Request timeout in seconds |
| `AI_MAX_TOKENS` | `4096` | Reply token cap |
| `AI_MAX_ATTEMPTS` | `2` | Attempts, including one repair round |
| `OPENROUTER_BASE_URL` | `https://openrouter.ai/api/v1` | API base URL |

RECONX uses **free models only**. `reconx ai test` checks the public model list, requires a
zero prompt and completion price and sends one small structured completion. A paid model
or an unknown price fails. If the model is missing, the command lists current free
alternatives. Model availability changes: a model that was free yesterday can become paid
or disappear, so RECONX revalidates instead of assuming. The built-in fallback id is for
missing configuration only; run `reconx ai select` or use automatic mode to choose a model
that is currently free.

```bash
reconx ai status                    # current mode, model and key state (never the key)
reconx ai models [--limit N]        # live eligible free models and the ranking
reconx ai refresh                   # re-read the catalogue (no model change)
reconx ai select                     # interactive: automatic, manual or router; tests before save
reconx ai mode auto|manual|router
reconx ai test [--model ID]         # pricing, availability, auth and structured JSON; exits 1 on failure, 2 without a key
reconx ai analyze <scan-id>         # one real analysis; executes nothing
reconx ai setup                     # re-run the AI part of the wizard
reconx ai enable
reconx ai disable
reconx setup                        # full setup, including AI and tools
```

**Safety boundary**

- The model receives evidence, not a shell. It can only propose one of the eight tool
  adapters with a small option set.
- Every proposed target is checked against the scope again in code. Model-supplied
  `targets`, `wordlist` and `url` values cannot widen the scan.
- Every proposal needs actual evidence references, a target host from the stored
  evidence and an expected outcome. Every proposal becomes an approval row. Nothing
  intrusive runs without a decision.
- Model output is rejected as a whole if the schema fails. A repair attempt adds a
  stricter instruction; it does not invent values. After validation, an observation or
  proposal that cites a missing reference is removed and recorded as a warning.
- A rejected key, missing model, rate limit, timeout, malformed JSON and context overflow
  each have a separate diagnostic. None of them creates a fake analysis.

## Supported tools and integration status

Latest stable versions were checked on 2026-12-14. The full matrix, policy and evidence
are in [docs/compatibility.md](docs/compatibility.md). The user guide is
[docs/scanner-tools.md](docs/scanner-tools.md) and installation steps are in
[docs/tool-installation.md](docs/tool-installation.md).

| Tool | Purpose | Approval | Installed / latest stable | Status |
| --- | --- | --- | --- | --- |
| [subfinder](https://github.com/projectdiscovery/subfinder) | passive subdomains | no | 2.17.0 / 2.17.0 | Compatible, live run |
| [dnsx](https://github.com/projectdiscovery/dnsx) | DNS records | no | 1.3.1 / 1.3.1 | Compatible, live run |
| [httpx](https://github.com/projectdiscovery/httpx) | live HTTP services | no | 1.13.1 / 1.13.1 | Compatible, live run |
| [waymore](https://github.com/xnl-h4ck3r/waymore) | historical URLs | no | 8.9 package / 8.9 | Version detection failed; archive run not verified |
| [katana](https://github.com/projectdiscovery/katana) | crawling | no | 1.9.0 / 1.9.0 | Compatible, live run |
| [gowitness](https://github.com/sensepost/gowitness) | screenshots | no | 3.2.2 / 3.2.2 | Compatible, live screenshot |
| [ffuf](https://github.com/ffuf/ffuf) | content discovery | **yes** | 2.3.0 / 2.3.0 | Compatible, local-lab run |
| [nuclei](https://github.com/projectdiscovery/nuclei) | template checks | **yes** | 3.11.1 / 3.11.1 | Compatible, local template run |

Older versions inside the documented minimum range are reported as outdated, not as
verified. Versions below the minimum are not executed. `reconx doctor` and
`reconx tools check` show the installed version, latest stable version, compatibility
status and upgrade hint. A scan never upgrades a tool.

Starting with v3.11, custom `javascript:` nuclei templates must be signed or they are
skipped. `ffuf` needs a wordlist in `config/tools.yaml`; without one the stage is skipped
with a recorded reason. `reconx tools list` shows what is installed and enabled.

Optional integrations: OpenRouter (AI operator), Burp Suite REST and Caido GraphQL
export clients. The Burp and Caido clients were tested against mocked HTTP only.

## Architecture

```mermaid
flowchart LR
    CLI["Typer CLI / TUI"] --> ORCH["Orchestrator"]
    ORCH --> SCOPE["Scope engine"]
    ORCH --> RUN["Safe runner<br/>argv only, no shell"]
    RUN --> ADAPTERS["Tool adapters<br/>subfinder ... nuclei"]
    ADAPTERS --> PARSE["Parsers and normalizers"]
    PARSE --> DB[("SQLite")]
    ORCH --> DB
    ORCH --> EVENTS["Event log"]
    AI["AI operator<br/>LangGraph"] --> ORCH
    DASH["Local dashboard<br/>FastAPI + WebSocket"] --> DB
    REPORTS["Report generator"] --> DB
```

- `core/runner.py` is the only place that starts a process. It uses an argv list, a new
  process group, a timeout, byte and line caps, and redacted command artifacts.
- Adapters never import the orchestrator. They build argv and parse output.
- Every write goes through `database/repositories.py`.
- The execution graph is a projection of `workflow_nodes`, `workflow_edges`,
  `executions` and `execution_attempts`. A restart shows the same graph.
- The AI is a separate module with a validated boundary into the orchestrator.

More detail: [docs/architecture.md](docs/architecture.md).

## Installation

### Requirements

- Linux (Kali or Debian/Ubuntu recommended). macOS works. Native Windows is untested;
  WSL2 is the safer option.
- Python 3.12 or newer. The verified runtime is Python 3.14.10.
- External tools are optional. RECONX starts without them and records what is missing.
- Run `reconx doctor` after installation to see installed, latest stable and compatibility
  status for every tool.

### Kali Linux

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

Then check the environment:

```bash
reconx doctor
reconx tools check
```

Kali names ProjectDiscovery httpx `httpx-toolkit`. RECONX detects both names. If not,
set `tools.httpx.binary` in `config/tools.yaml`.

### Debian or Ubuntu

```bash
sudo apt update
sudo apt install -y python3 python3-venv python3-pip git golang-go ffuf chromium
git clone https://github.com/T-HITESH-CHOW/RECONX.git
cd RECONX
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.txt
pip install -e .

export PATH="$PATH:$(go env GOPATH)/bin"
echo 'export PATH="$PATH:$(go env GOPATH)/bin"' >> ~/.bashrc
go install -v github.com/projectdiscovery/subfinder/v2/cmd/subfinder@latest
go install -v github.com/projectdiscovery/dnsx/cmd/dnsx@latest
go install -v github.com/projectdiscovery/httpx/cmd/httpx@latest
go install github.com/projectdiscovery/katana/cmd/katana@latest
go install -v github.com/projectdiscovery/nuclei/v3/cmd/nuclei@latest
go install github.com/ffuf/ffuf/v2@latest
go install github.com/sensepost/gowitness@latest
pip install waymore
```

### AI extra

Install the AI dependencies with one of these commands.

Option 1, from the requirements file:

```bash
pip install -r requirements-ai.txt
```

Option 2, editable install with the `ai` extra:

```bash
pip install -e ".[ai]"
```

### Run without installing the entry point

Every command works as `python run.py <command>`.

## Configuration

Configuration layers, later wins:

1. `config/default.yaml`
2. environment variables with the `RECONX_` prefix
3. `.env` for AI settings

Main files:

| File | Purpose |
| --- | --- |
| `config/default.yaml` | workspace, database, timeouts, limits |
| `config/tools.yaml` | per-tool `enabled`, `binary`, `timeout`, `options` |
| `.env` | AI key and model (never commit it) |

| Environment variable | Default | Meaning |
| --- | --- | --- |
| `RECONX_WORKSPACE` | platform data directory | database, artifacts, reports, screenshots |
| `RECONX_DATABASE_URL` | `sqlite:///<workspace>/reconx.db` | database URL |
| `RECONX_CONFIG` | `config/default.yaml` | alternative config file |
| `RECONX_LOG_LEVEL` | `INFO` | `DEBUG`, `INFO`, `WARNING`, `ERROR`, `CRITICAL` |
| `AI_ENABLED` | `false` | AI operator on/off |
| `OPENROUTER_API_KEY` | empty | OpenRouter key |
| `OPENROUTER_MODEL` | free default model | model id |
| `AI_TIMEOUT` | `60` | AI request timeout |
| `AI_MAX_TOKENS` | `4096` | AI reply cap |
| `AI_MAX_ATTEMPTS` | `2` | retry and repair budget |

Default workspace on Linux: `~/.local/share/reconx`. Use
`reconx config show` to print the resolved values with secrets hidden. Full reference:
[docs/configuration.md](docs/configuration.md).

## Quick start

```bash
# 1. Install and check the environment (offline)
reconx doctor

# 2. Run the offline demo; no network traffic and synthetic data
reconx demo

# 3. Run an assessment on a target you are authorized to test
reconx scan example.com --note "PROGRAM-1234"

# 4. List scans by target and date, newest first
reconx history

# 5. Write reports for the latest completed scan
reconx report

# 6. Stop the current scan
reconx stop
```

Scan ids stay internal. RECONX restores the newest active scan, or the newest scan,
after a restart. If more than one scan is active, `reconx stop` asks you to choose by
target and date. Use `reconx history --ids` and the advanced commands only when you
need an internal id for debugging.

```bash
# local lab only
reconx scan http://127.0.0.1:8000 --allow-private --yes --no-browser

# exclude part of the scope
reconx scan example.com --exclude admin.example.com --yes

# open the dashboard on the current scan
reconx dashboard
reconx dashboard --port 9000 --no-browser

# advanced: select a scan by internal id
reconx dashboard --scan <scan-id>
```

## CLI command reference

| Command | Action |
| --- | --- |
| `reconx` | Terminal interface (TUI); never starts a scan by itself |
| `reconx scan <target>` | Full assessment: validate, run, report and open the dashboard |
| `reconx history [--limit N] [--ids]` | List recent scans by target and date |
| `reconx report [scan-id] [--format md\|html\|json\|both\|all]` | Write reports; latest completed scan by default |
| `reconx stop [scan-id] [--all]` | Stop the current scan; ask when several are active |
| `reconx demo [--workspace DIR]` | Offline demo with fixture tools |
| `reconx doctor` | Check Python, database, workspace, tools, AI and TUI; external tool issues are warnings, required failures exit 1 |
| `reconx setup` | First-run wizard |
| `reconx dashboard [--scan ID] [--port N] [--no-browser]` | Local dashboard; current scan by default |
| `reconx tools list` | Installed tools, versions, paths and enabled state |
| `reconx tools check` | Detect tools and print install guidance |
| `reconx ai status \| test \| analyze <scan-id> \| enable \| disable` | AI operator |
| `reconx scans list \| status \| pause \| resume \| cancel <scan-id>` | Advanced scan control |
| `reconx approvals list [scan-id] \| approve \| reject <id>` | Human decisions; current scan by default |
| `reconx graph show <scan-id> [--surface \| --timeline]` | Terminal graphs |
| `reconx reports generate <scan-id>` | Reports from stored evidence |
| `reconx integrations status \| export <scan-id>` | Burp and Caido export |
| `reconx config show \| path` | Resolved configuration |
| `reconx db init \| status` | Database migrations |

`reconx scan` options: `--yes`, `--note`, `--exclude RULE` (repeatable),
`--allow-private`, `--no-browser`, `--config PATH`.

Full reference: [docs/command-reference.md](docs/command-reference.md).

## Dashboard

```bash
reconx dashboard
```

The dashboard runs at `http://127.0.0.1:8765/`, reads the same SQLite database as the
CLI and TUI, and binds to localhost only. A per-process token is required for pause,
resume, cancel and approval actions. The token is written into the page and is not
stored.

Views:

- **Overview** — stored counts, active operation, stage progress and recent events.
- **Pipeline** — 2D input → processor → output graph with real dependencies, pan,
  zoom, minimap, search and a node detail panel with command and output excerpts.
- **Attack Surface** — separate 2D relationship graph with search, filters, fit and
  JSON export.
- **Results** — findings, assets, evidence and comparison with the previous completed
  scan of the same target.
- **History** — select a scan by target and date.
- **Approvals** — proposed operation, reason, scope, impact and decisions.
- **Activity** — the stored event stream.
- **Reports** — open generated Markdown, HTML and JSON.
- **Settings** — read-only scan state, AI state and internal identifiers.

The URL hash keeps the current view (`#pipeline`, `#reports`, ...). The header select
switches scans. More detail: [docs/dashboard.md](docs/dashboard.md) and
[docs/pipeline.md](docs/pipeline.md).

## Terminal interface

Run `reconx` with no subcommand to open the Textual interface. It restores the newest
active scan, or the newest scan, and reads the same database as the dashboard.

Sections: `1` Overview, `2` Pipeline, `3` Surface, `4` Results, `5` History,
`6` Approvals, `7` Activity, `8` Reports, `9` Settings. The header shows target, status,
elapsed time and the active operation. The bottom line shows context shortcuts.

The layout is tested at 80×24, 100×30, 120×40 and 160×50. Tool names have a fixed
column width; the inspector hides below 110 columns and the navigation wraps instead of
clipping. Backgrounds are opaque and set in CSS. No value is simulated.

Full key reference and section guide: [docs/tui-guide.md](docs/tui-guide.md).

## Scan workflow

```mermaid
flowchart TD
    A["reconx scan <target>"] --> B["Scope and private-address checks"]
    B -->|refused| X["Stop: out of scope"]
    B -->|allowed| C["Create scan row"]
    C --> D["Run enabled recon stages"]
    D --> E{"Active stage or<br/>retry needed?"}
    E -->|yes| F["Approval row; scan waits"]
    F --> G["Operator approves and starts scan again"]
    G --> D
    E -->|no| H["Optional AI analysis"]
    H --> I["AI proposals become approvals"]
    I --> J["Operator decision"]
    J --> D
    H --> K["Markdown, HTML, JSON reports"]
    D --> K
    K --> L["Completed, awaiting approval, failed or cancelled"]
```

- A stage that is already `completed`, `failed`, `skipped` or `cancelled` is not run
  again by `scans start`.
- A failure is recorded and does not stop the other stages.
- Active tools (`ffuf`, `nuclei`), retries and AI proposals always need approval.
- After at least one approved operation, the AI gets one bounded follow-up pass over the
  new evidence.

## Reports and locations

`reconx scan` writes all three formats automatically. `reconx report` rebuilds them for
an older scan.

| Format | Location |
| --- | --- |
| Markdown | `<workspace>/reports/<scan-id>-<target>-<timestamp>.md` |
| HTML | `<workspace>/reports/<scan-id>-<target>-<timestamp>.html` |
| JSON | `<workspace>/reports/<scan-id>-<target>-<timestamp>.json` |

Reports are registered as evidence with size and SHA-256 and can be opened from the
dashboard. They are built from stored rows only and list every stage that did not
complete, so missing coverage is visible. Scanner output is an observation, not a
confirmed vulnerability.

## Security, authorization and scope

- `reconx scan` and `reconx scans init` require an explicit confirmation or `--yes`.
  The decision and the optional `--note` reference are stored on the scan.
- The scope engine supports exact hosts, wildcards, label globs, IP addresses, CIDR
  ranges and exclusions. Exclusions always win; an empty include list allows nothing.
- Private, loopback, link-local, multicast, reserved, CGNAT and documentation ranges are
  refused unless `--allow-private` is set for a lab.
- Checks run before a tool starts, on every parsed asset, on resolved DNS addresses and
  on every approved AI proposal.
- `core/runner.py` is the only process start path: argv list, no shell, timeout, process
  group termination, output caps and redacted commands.
- Secrets live only in `.env` (mode 600 when supported) or the environment. They are
  never written to SQLite, reports, logs or the dashboard, and `.env` is gitignored.
- The repository security guard rejects common secret patterns and unsafe shell calls in
  CI.

RECONX does not verify that you have permission. That responsibility stays with you.
Read [docs/scope-and-safety.md](docs/scope-and-safety.md),
[docs/security-model.md](docs/security-model.md) and [SECURITY.md](SECURITY.md).

## Testing and verification

Local environment: Kali GNU/Linux Rolling, Python 3.14.10 in `.venv`.

| Check | Result |
| --- | --- |
| `pytest` | **293 passed**, 0 failed, 1 skipped (opt-in live tool test) |
| `ruff check .` | clean |
| `ruff format --check .` | clean, 132 files |
| `python tools/ci_security.py` | clean, 167 files |
| Tool compatibility | latest stable 2.17.0/1.3.1/1.13.1/1.9.0/3.2.2/2.3.0/3.11.1 verified; waymore 8.9 detection failed |
| Live local lab | httpx, katana and gowitness completed; endpoints and screenshot persisted |
| CI workflow | GitHub Actions: security + tests on Python 3.12, 3.13 and 3.14 |
| TUI layout | 80×24, 100×30, 120×40 and 160×50 in the Textual test harness |
| Dashboard in Chromium | all views loaded; 0 console errors |
| Pipeline | 14 nodes and 16 edges from stored dependencies and results in the demo scan |
| Responsive dashboard | 1600×1000 and 390×844; no page-level horizontal overflow |
| Refresh | page reload and browser refresh kept the scan and live stream |
| Reduced motion | CSS edge animation disabled by the reduced-motion rule |
| AI panel in Chromium | stored analysis, evidence references, expected outcome and grounding warnings rendered; 0 console errors |
| OpenRouter invalid key | a real request with a dummy invalid key was rejected with a clear message that did not print the key |

Test evidence:

- Scope, runner, parser, database, reporting, AI schema and retry tests are in
  `tests/`.
- Orchestrator approval, follow-up and scope-safe proposal tests are in
  `tests/integration/test_orchestrator.py`.
- AI tests cover missing, invalid and paid models, free alternatives, a real completion
  probe, malformed JSON, schema repair, rate limits, timeouts, context overflow, network
  errors and evidence grounding. See `tests/unit/test_ai.py`.
- A real request with a dummy invalid OpenRouter key reached the API and was rejected with
  a clear key-rejection error without printing the key. The configured model was listed
  with zero price on 14 Dec.
  No valid key was available, so no live analysis succeeded.
- Local scan with `AI_ENABLED=true` and no key: completed with 3 assets, 2 endpoints and
  32 events; the AI node was skipped with a warning and no analysis, proposal or approval
  was written.
- Dashboard API, snapshot, static assets and the graph contract are covered in
  `tests/integration/test_dashboard_api.py`.
- Real tool runs: subfinder 2.17.0, dnsx 1.3.1, httpx 1.13.1, katana 1.9.0, ffuf 2.3.0,
  gowitness 3.2.2 (real screenshot) and nuclei 3.11.1 (custom local template). waymore
  8.9 is installed; its live archive run timed out at a provider rate limit and its
  `--version` prints nothing. Details are in [docs/compatibility.md](docs/compatibility.md).
- 14 Dec local lab: `reconx scan http://127.0.0.1:9101 --allow-private --yes
  --no-browser` completed with 3 assets, 2 endpoints, 4 executions, 31 events, 0 findings
  and three reports. The new dashboard showed the same rows and 0 console errors.

**Not verified:** a live OpenRouter analysis with a valid key (no OpenRouter API key was
available in the validation environment), a completed waymore archive run, Python 3.15.3,
Chromium 159, Go 1.27.5, Burp/Caido against live servers, Windows and
macOS, and PostgreSQL migrations. See [docs/PROJECT_STATUS.md](docs/PROJECT_STATUS.md).

## Known limitations

- Live AI integration is implemented but has not been exercised with a real key, so
  model-specific JSON compliance, grounding compliance and proposal quality are unknown.
- Evidence grounding depends on the model citing the supplied references. Output that
  ignores the citation format is removed, even when the prose may be useful.
- Adapter tests use fixture binaries and documented output shapes. New releases of a
  tool can change output and break a parser.
- `gowitness` needs Chrome or Chromium. Without it, the stage is skipped with a reason.
  A real screenshot was verified with gowitness 3.2.2 and Chromium 156.
- `nuclei` templates download on first use and may need network access.
- `ffuf` needs a wordlist and is disabled by default.
- Only SQLite was exercised. The database layer accepts other URLs, but migrations were
  tested on SQLite only.
- The dashboard is local-only and not hardened for multi-user or remote exposure.
- The surface graph is capped at 1,500 nodes by the server.
- Tool versions are not stored with scan executions, so the pipeline can show a version
  only when another record provides it; the detail panel says when it is not available.
- Scan comparison needs an earlier completed scan of the same target. It compares stored
  rows, not exploitability.
- The web frontend is plain ES modules with no build step; React Flow was not added
  because the existing frontend has no bundler.
- Windows and macOS are implemented but were not test-run.

## Roadmap

These are intentions, not shipped features:

- Validate a real OpenRouter completion and publish the observed model, schema
  compliance and failure handling.
- Exercise `nuclei` templates, `gowitness` screenshots and `waymore` on a local lab.
- Test on macOS and Windows (or document WSL2 as the supported path).
- Validate migrations against PostgreSQL if that path is kept.
- Continue accessibility work on the pipeline and surface graphs, including keyboard
  selection and screen-reader summaries.
- Add saved scope profiles and scan replay after the core workflow.

No roadmap item is claimed as implemented.

## Contributing

Contributions are welcome. Read [CONTRIBUTING.md](CONTRIBUTING.md) first.

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
pip install -r requirements-ai.txt
pip install -e ".[dev]"
```

Run the checks:

```bash
pytest
ruff check .
ruff format --check .
python tools/ci_security.py
```

Guidelines:

- Never commit `.env`, keys, tokens, scan databases, artifacts or screenshots with real
  target data.
- Add a test for a new parser, scope rule or approval path.
- Keep the runner as the only process start path. No shell, no `eval`, no silent
  privilege changes.
- Use fixture data and a local lab for tool tests. Do not scan third-party systems.
- Update the relevant document in `docs/` when behavior changes.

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
