# Friend testing guide

This guide is for someone who has never seen RECONX. Follow it in order. Nothing here
needs an API key, and the first parts need no security tools.

## 1. Install

Linux or macOS:

```bash
git clone https://github.com/T-HITESH-CHOW/RECONX.git
cd RECONX
python3 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt
```

Windows PowerShell:

```powershell
git clone https://github.com/T-HITESH-CHOW/RECONX.git
cd RECONX
py -3.12 -m venv .venv
.venv\Scripts\Activate.ps1
pip install --upgrade pip
pip install -r requirements.txt
```

Python 3.12 or newer is required. Check with `python --version`.

## 2. Check the environment

```bash
python run.py doctor
```

You should see `PASS` for python, dependencies, workspace, database and tui. Lines for
tools you do not have are `WARNING` or `OPTIONAL`. The command exits non-zero only on
`FAIL`.

If the database check fails, run `python run.py db init`.

## 3. Run the offline demo (no network, no tools)

```bash
python run.py demo
```

The demo creates a temporary workspace, writes six fixture tool scripts, runs the whole
pipeline against the reserved documentation domain `example.com`, and prints the
execution graph, attack-surface graph, timeline and report paths.

The demo output is **synthetic**. The fixture tools send no traffic. This proves the
pipeline, database and report code work; it does not prove that any real asset exists.

## 4. Configure the AI operator (optional)

Skip this if you do not have an OpenRouter key. Core reconnaissance works without it.

```bash
python run.py setup
```

Answer "1" to enable AI and paste your key (input is hidden and never shown again). RECONX
lists the currently eligible free models from OpenRouter. Choose automatic selection,
a manual free model, or the `openrouter/free` router; automatic is recommended. The key
is written to `.env` with mode 600 when no OS keyring is available. It is never stored in
the database and never printed in full.

```bash
python run.py ai test
python run.py ai status
python run.py ai models
```

## 5. Install the security tools you have

```bash
python run.py tools check
```

Every missing tool prints its official repository and install command. Nothing is
installed silently. On Kali:

```bash
sudo apt install subfinder dnsx httpx-toolkit katana gowitness ffuf nuclei
pip install waymore
```

Kali names ProjectDiscovery httpx `httpx-toolkit`. RECONX tries both names. If detection
still fails, set `binary:` in `config/tools.yaml` to the full path.

## 6. Prepare a scope file

Copy `examples/scope.txt`, replace `example.com` with a target **you are authorized to
test**, and keep the exclusions you want.

```bash
reconx scans init example.org --scope-file examples/scope.txt --note "TICKET-1"
```

The command asks you to type `yes` to confirm authorization, or accepts `--yes` for a
non-interactive run. The confirmation and note are stored with the scan.

## 7. Run a scan

One command runs the complete assessment, opens the dashboard and writes all reports:

```bash
reconx scan example.org
```

Advanced management of an existing scan:

```bash
reconx history
reconx scans start <scan-id>
reconx scans status <scan-id>
reconx stop <scan-id>
```

Watch it live in the terminal interface:

```bash
python run.py
```

Keys: `r` refresh, `s` start, `p` pause, `u` resume, `x` cancel, `a` approve,
`d` reject, `Enter` select, `q` quit.

## 8. Review the three views

```bash
reconx graph show <scan-id>              # execution graph
reconx graph show <scan-id> --surface    # attack surface
reconx graph show <scan-id> --timeline   # timeline
reconx report <scan-id>
```

Reports are written to the workspace `reports/` directory in Markdown, HTML and JSON.
The paths are printed.

## 9. Approve active tools (optional)

`ffuf` and `nuclei` are disabled and approval gated. To use them:

1. Set `enabled: true` for the tool in `config/tools.yaml`.
2. For ffuf, set `options.wordlist` to a wordlist path.
3. `reconx scans start <scan-id>` — the scan stops with a pending approval.
4. Approve it in the dashboard, or run `reconx approvals list <scan-id>` and
   `reconx approvals approve <approval-id>`.
5. `reconx scans start <scan-id>` again. Only the approved stage runs.

A failed tool creates a retry approval. `reconx scans retry <scan-id> <execution-id>`
creates a new attempt after approval; earlier attempts stay in history.

## 10. What to report

If something fails, send:

- `python run.py --version`
- `python run.py doctor` output
- the exact command and the error text
- your OS and Python version

Do not paste `.env`, API keys, or real target data.

## What is not verified yet

- The six recon adapters were tested with fixture binaries and vendor document shapes,
  not with every real tool binary.
- OpenRouter has not been exercised with a real paid completion.
- Burp Suite and Caido clients are tested against mocked HTTP only.
- Windows and macOS are implemented but were not test-run.
- Only SQLite was exercised.

See `docs/PROJECT_STATUS.md` for the exact list.
