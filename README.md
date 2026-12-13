# RECONX

AI-assisted reconnaissance for authorized security testing: one scope-checked
pipeline, stored history, and human approval for every active step.

> ### Authorized and educational use only
>
> RECONX is for education, research and security testing that you have **written
> permission** to perform. You are responsible for your targets and your actions.
> Do not use RECONX against a system you do not own or have no written authorization
> to test. The built-in tools send real traffic to the target. Unauthorized use can
> break the law.
>
> RECONX has no exploitation, evasion or credential-attack features, and it refuses
> private and reserved addresses unless the scope says otherwise.

## Features

- **Scope enforcement** on every tool run, every parsed asset and every AI proposal.
- **Eight tool adapters** behind one registry, with tool detection and install hints.
- **Full history** of scans, executions, attempts, assets, endpoints, findings and
  evidence in SQLite. Retries never overwrite earlier results.
- **Human control**: approve, reject, pause, resume and cancel. `ffuf` and `nuclei`
  always need approval.
- **Three terminal views** (execution graph, attack surface, timeline), a local
  browser dashboard with a live attack-surface graph, and Markdown/HTML reports.
- **Optional AI operator** on OpenRouter, off by default, limited to an allowlist of
  tools and checked proposals.

## Supported tools and integrations

| Tool | Purpose | Approval |
| --- | --- | --- |
| subfinder | passive subdomain enumeration | no |
| dnsx | DNS records and resolution | no |
| httpx | live hosts and HTTP services | no |
| waymore | historical URLs | no |
| katana | crawling | no |
| gowitness | screenshots (needs Chrome or Chromium) | no |
| ffuf | content discovery | **yes** |
| nuclei | template checks | **yes** |

Integrations: OpenRouter (optional AI operator), Burp Suite REST and Caido GraphQL
export clients, and `examples/` for scope and tool configuration.

## Requirements

- Python 3.12 or newer.
- Linux (Kali or Ubuntu recommended) or macOS. Windows works with limits.
- External tools are optional. RECONX starts without them and reports what is missing.
- An OpenRouter API key is optional. Core reconnaissance does not need one.

## Installation

```bash
git clone https://github.com/T-HITESH-CHOW/RECONX.git
cd RECONX

python3 -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install --upgrade pip
pip install -r requirements.txt
```

Optional:

```bash
pip install -r requirements-ai.txt     # AI operator
pip install -e .                       # the "reconx" command
```

Every command below also works as `python run.py <command>`.

## Setup and configuration

```bash
python run.py setup      # optional AI setup, tool detection, database migrations
python run.py doctor     # checks Python, packages, workspace, database, tools, AI
```

## Live dashboard

```bash
python run.py scan example.com --yes       # create, run, report and open the dashboard
python run.py dashboard                    # open the newest scan
python run.py dashboard --port 9000 --no-browser
```

The dashboard runs at `http://127.0.0.1:8765/` and reads the same database as the
CLI: overview, attack-surface graph, execution graph, live events, findings,
approvals and reports. It is optional, binds to localhost only, and needs the
per-page token for every state change. See `docs/dashboard.md`.

`doctor` prints `PASS`, `WARNING`, `FAIL` or `OPTIONAL`. A missing optional tool is a
warning, and an uninitialized database is a warning too. `doctor` is read-only: it never
creates or changes the database. The command exits non-zero only on a real failure.

| File | Purpose |
| --- | --- |
| `config/default.yaml` | workspace, database, timeouts, limits |
| `config/tools.yaml` | per-tool `enabled`, `binary`, `timeout`, `options` |
| `.env` | secrets and AI settings (copy `.env.example`) |

These environment variables override the files: `RECONX_CONFIG`, `RECONX_WORKSPACE`,
`RECONX_DATABASE_URL`, `RECONX_LOG_LEVEL`. Default workspace is
`~/.local/share/reconx` (Linux), `~/Library/Application Support/reconx` (macOS) or
`%APPDATA%\reconx` (Windows). Secrets stay in `.env` and never reach the database.

## Quick start

1. Check the installation offline. No target and no tools are needed, and the data is
   synthetic:

   ```bash
   python run.py doctor
   python run.py demo
   ```

2. Run a complete assessment for a target you are authorized to test. The command asks
   you to type `yes`. For scripts, add `--yes`:

   ```bash
   python run.py scan example.com --note "PROGRAM-1234"
   ```

   This one command validates the scope, creates the scan, starts the dashboard at
   <http://127.0.0.1:8765/>, runs every enabled stage, streams events, writes Markdown,
   HTML and JSON reports, and prints the assessment summary. Add
   `--exclude admin.example.com` or `--allow-private` for a local lab.

3. Review the results:

   ```bash
   python run.py history            # recent scans, newest first
   python run.py report <scan-id>   # write all report formats again
   python run.py dashboard --scan <scan-id>
   ```

   The dashboard has these sections: Overview, Attack Surface, Execution Graph, Live
   Activity, Findings, Assets, Evidence, Approvals, Reports and Settings.

4. Stop a running scan or show the terminal graphs:

   ```bash
   python run.py stop <scan-id>
   python run.py graph show <scan-id>              # execution graph
   python run.py graph show <scan-id> --surface    # attack surface
   python run.py graph show <scan-id> --timeline   # event timeline
   ```

5. If a scan waits for approval, review it and start the scan again:

   ```bash
   python run.py approvals list <scan-id>
   python run.py approvals approve <approval-id>
   python run.py scans start <scan-id>
   ```

   `ffuf` and `nuclei` are active tools and always need approval. Enable them in
   `config/tools.yaml` first.

Run `python run.py` with no arguments to open the terminal interface. It never starts a
scan by itself.

## Reports

```bash
python run.py report               # newest scan, all formats
python run.py report <scan-id> --format json
```

`reconx scan` writes all three formats automatically. Reports are built from stored
rows only. They are written to `<workspace>/reports/` as `.md`, `.html` and `.json`, and
registered as evidence for the dashboard. Each report lists coverage limits: a stage
that did not run means the related coverage was not achieved. Outcomes from scanners
are observations, not confirmed vulnerabilities.

## The five everyday commands

```bash
reconx                       # terminal interface
reconx scan <target>         # full assessment, dashboard and reports
reconx history               # recent scans
reconx report [scan-id]      # write reports
reconx stop [scan-id]        # cancel a running scan
```

Advanced management lives under `reconx scans ...`, `reconx reports ...`,
`reconx graph ...` and `reconx approvals ...`.

## Documentation

| Document | Content |
| --- | --- |
| [docs/installation.md](docs/installation.md) | install per platform, virtual environment, tool install |
| [docs/configuration.md](docs/configuration.md) | every setting, environment variables, workspace layout |
| [docs/command-reference.md](docs/command-reference.md) | every command and option, terminal keys, approvals |
| [docs/architecture.md](docs/architecture.md) | components, data flow, design limits |
| [docs/execution-graph.md](docs/execution-graph.md) | how the three views are built |
| [docs/ai-workflow.md](docs/ai-workflow.md) | OpenRouter setup and the AI proposal flow |
| [docs/database-schema.md](docs/database-schema.md) | tables, relations, migrations |
| [docs/security-model.md](docs/security-model.md) | scope rules, approvals, threat model |
| [docs/tool-installation.md](docs/tool-installation.md) | install and detect each external tool |
| [docs/troubleshooting.md](docs/troubleshooting.md) | common failures and fixes |
| [docs/friend-testing.md](docs/friend-testing.md) | first-time walkthrough from clone to first scan |
| [docs/PROJECT_STATUS.md](docs/PROJECT_STATUS.md) | what is implemented, tested and still unverified |

## Known limitations

- The six reconnaissance adapters are tested with fixture binaries and documented
  output shapes, not with every real tool version.
- OpenRouter support is implemented but has not been tested with a real paid call.
- Burp Suite and Caido clients are tested against mocked HTTP only.
- Windows and macOS are implemented but not test-run.
- Only SQLite has been exercised.
- Output format changes in future tool releases can break a parser. `doctor` and
  `tools check` show the detected version.

## License

MIT. See [LICENSE](LICENSE). GoWitness is GPL-3.0; RECONX only runs it as a separate
program and does not link or redistribute its code.
