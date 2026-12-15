# Scanner tools

RECONX runs eight external security tools as separate programs behind one registry. Each
adapter detects the installed version, checks the compatibility policy, validates the
target against the scope, runs the tool through the safe runner and parses the output.
A missing or failed tool is recorded and does not stop the other stages.

Installation commands are in [tool-installation.md](tool-installation.md). The full
compatibility policy, release sources and test evidence are in
[compatibility.md](compatibility.md).

## Tools and roles

| Tool | Stage | What it does | Approval | Output parsed |
| --- | --- | --- | --- | --- |
| subfinder | Passive subdomains | Finds subdomains from passive sources | No | JSON lines |
| dnsx | DNS discovery | Resolves A, AAAA, CNAME, MX, NS and TXT records | No | JSON lines |
| httpx (ProjectDiscovery) | HTTP probing | Finds live services, status, title and technologies | No | JSON lines |
| waymore | Historical URLs | Collects URLs from web archives | No | URL file (`-oU`) |
| katana | Endpoint discovery | Crawls in-scope pages and scripts | No | JSON lines (`-jsonl`) |
| gowitness | Screenshots | Captures page screenshots with Chrome or Chromium | No | JSONL sidecar + images |
| ffuf | Content discovery | Tests a wordlist against a URL | **Yes** | JSON (`-of json`) |
| nuclei | Template checks | Runs vulnerability templates | **Yes** | JSON lines |

`ffuf` and `nuclei` are disabled by default. Enable them in `config/tools.yaml`; for
`ffuf`, also set `options.wordlist`. Their stages always create an approval row and wait
for a decision. RECONX has no exploitation, credential attack or evasion stage.

## Compatibility matrix

Latest stable versions and the compatibility policy were checked on 2026-12-14. Only the
versions in the Tested column have live run evidence.

| Tool | Installed (validation host) | Latest stable | Minimum supported | Tested version | Compatibility |
| --- | --- | --- | --- | --- | --- |
| subfinder | 2.17.0 | 2.17.0 | 2.6.0 | 2.17.0 | Compatible |
| dnsx | 1.3.1 | 1.3.1 | 1.2.0 | 1.3.1 | Compatible |
| httpx (ProjectDiscovery) | 1.13.1 | 1.13.1 | 1.6.0 | 1.13.1 | Compatible |
| waymore | 8.9 package; binary prints no version | 8.9 | 8.0 | CLI flags checked only | Version detection failed |
| katana | 1.9.0 | 1.9.0 | 1.1.0 | 1.9.0 | Compatible |
| gowitness | 3.2.2 | 3.2.2 | 3.0.0 | 3.2.2 | Compatible |
| ffuf | 2.3.0 | 2.3.0 | 2.1.0 | 2.3.0 | Compatible |
| nuclei | 3.11.1 | 3.11.1 | 3.0.0 | 3.11.1 | Compatible |

Policy summary:

- Below `minimum_supported`: unsupported and not executed.
- Between the minimum and the latest stable: outdated; it may run with a visible warning,
  but it is not claimed as verified.
- Newer than the registry version: compatible with warning until verified.
- Installed but no version banner: version detection failed.
- Missing binary: missing; core RECONX still runs.

Compatibility data lives in `src/reconx/tools/compatibility.py`. A scan never upgrades a
tool and never rewrites `config/tools.yaml`.

## Commands

```bash
reconx tools list     # known tools, enabled state, installed version, latest stable, path, approval
reconx tools check    # compatibility status and official install guidance for missing tools
reconx doctor         # environment, database, browser, AI, TUI and the tool matrix in one view
```

`reconx doctor` prints `PASS`, `WARNING`, `FAIL` or `OPTIONAL` and exits non-zero only on
a real failure. It is read-only and never creates or migrates the database.

## Configuration

In `config/tools.yaml`:

```yaml
tools:
  ffuf:
    enabled: true
    binary: ffuf
    timeout: 900
    options:
      wordlist: /usr/share/wordlists/dirb/common.txt
  nuclei:
    enabled: true
    binary: nuclei
    timeout: 900
    options:
      severity: medium,high,critical
```

- `enabled: false` marks the stage `skipped` and records why.
- `binary` accepts a name or an absolute path. On Kali, ProjectDiscovery httpx is
  `httpx-toolkit`; RECONX detects both names.
- `timeout` overrides the default per-run timeout.
- Adapter options are allowlisted in code: `severity` (nuclei), `depth` (katana),
  `wordlist` (ffuf).

## Tool-specific notes

- **gowitness** needs Chrome or Chromium. Without a browser the stage is skipped with a
  reason. gowitness 3.2.2 writes `file_name`; the adapter accepts `file_name` and
  `filename`.
- **nuclei** downloads templates on first use. From v3.11, custom `javascript:` templates
  must be signed or they are skipped. A custom local template was parsed in the live run.
- **waymore** 8.9 exits 0 for `--version` without printing a version, so RECONX reports
  version detection failed. The live archive run timed out at an URLScan rate limit.
- **ffuf** needs a wordlist; without one the stage is skipped with a recorded reason.
- **katana** uses standard crawling with a per-target cap; headless mode is opt-in.
- **httpx**: use the ProjectDiscovery binary, not the Python `httpx` package. Kali's
  `/usr/bin/httpx-toolkit` was 1.9.0; the tested binary was `~/go/bin/httpx` 1.13.1.

Do not run external scanners against systems you do not own or have written permission
to test. See [scope-and-safety.md](scope-and-safety.md).
