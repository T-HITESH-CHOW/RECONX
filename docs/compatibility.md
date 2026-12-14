# Tool and dependency compatibility

RECONX reads the installed version of every external tool before a scan. The central
registry is `src/reconx/tools/compatibility.py`. `reconx doctor` and
`reconx tools check` print the installed version, the latest stable version, the
compatibility status and an upgrade hint.

Latest stable versions were checked on **2026-12-14** from the official GitHub release
pages, the official Python FTP index, the Chromium Dash release API and PyPI. Prerelease,
nightly and release-candidate versions are not used.

## Compatibility policy

- The latest stable release is the verified target.
- A version below `minimum_supported` is **unsupported** and is not executed.
- A version between the minimum and the latest stable is **outdated**; it may run, but
  RECONX records a visible warning and recommends an upgrade. Only the version in the
  `Tested` column has live test evidence.
- A version newer than the registry entry is **compatible with warning** until it is
  verified.
- A missing binary is **missing**. A binary that is present but does not report a version
  is **version detection failed**.
- A scan never upgrades tools and never rewrites `config/tools.yaml`.

## External tools

| Tool | Installed version | Latest stable | Minimum supported | Tested version | Status |
| --- | --- | --- | --- | --- | --- |
| subfinder | 2.17.0 | 2.17.0 | 2.6.0 | 2.17.0 | Compatible |
| dnsx | 1.3.1 | 1.3.1 | 1.2.0 | 1.3.1 | Compatible |
| httpx (ProjectDiscovery) | 1.13.1 | 1.13.1 | 1.6.0 | 1.13.1 | Compatible |
| waymore | 8.9 package; binary reports no version | 8.9 | 8.0 | CLI flags checked only | Version detection failed |
| katana | 1.9.0 | 1.9.0 | 1.1.0 | 1.9.0 | Compatible |
| gowitness | 3.2.2 | 3.2.2 | 3.0.0 | 3.2.2 | Compatible |
| ffuf | 2.3.0 | 2.3.0 | 2.1.0 | 2.3.0 | Compatible |
| nuclei | 3.11.1 | 3.11.1 | 3.0.0 | 3.11.1 | Compatible |

Notes:

- Kali's `/usr/bin/httpx-toolkit` was 1.9.0. The tested binary is ProjectDiscovery httpx
  1.13.1 from `~/go/bin/httpx`. Do not confuse it with the Python `httpx` library.
- `katana` 1.8.0 was replaced by 1.9.0 in `~/.local/bin/katana`. The command flags and
  JSONL fields used by the adapter are unchanged.
- `waymore` 8.9 exits 0 for `--version` but prints nothing. The package version was
  confirmed with `pip show waymore`. The adapter output format and flags were checked, but
  a live archive run was not verified: URLScan rate-limited the run and the remaining
  providers did not finish inside the timeout.
- The minimum values are policy floors. Versions below the latest stable are reported as
  outdated and are **not** claimed as fully verified.

Official release sources:

- <https://github.com/projectdiscovery/subfinder/releases/tag/v2.17.0>
- <https://github.com/projectdiscovery/dnsx/releases/tag/v1.3.1>
- <https://github.com/projectdiscovery/httpx/releases/tag/v1.13.1>
- <https://github.com/xnl-h4ck3r/waymore/releases/tag/v8.9>
- <https://github.com/projectdiscovery/katana/releases/tag/v1.9.0>
- <https://github.com/sensepost/gowitness/releases/tag/3.2.2>
- <https://github.com/ffuf/ffuf/releases/tag/v2.3.0>
- <https://github.com/projectdiscovery/nuclei/releases/tag/v3.11.1>

## Runtime and dependency audit

| Component | Installed | Latest stable | Compatibility |
| --- | --- | --- | --- |
| Python | 3.14.10 | 3.15.3 | 3.14.10 tested; 3.15.3 not tested. RECONX requires >=3.12. |
| Go | 1.27.4 | 1.27.5 | Build-time only; existing binaries run without Go. 1.27.5 not tested. |
| Chromium | 156.0.8078.129 | 159.0.8154.58 | Outdated. gowitness 3.2.2 was tested with 156. |
| chromedriver | not installed | 159 (Chrome for Testing) | Not required by gowitness. |
| Node.js | 24.22.2 | not a runtime dependency | Frontend uses plain ES modules; there is no `package.json`. |
| SQLite (Python module) | 3.54.1 | 3.55.0 | Bundled with Python; not upgraded separately. |

Backend packages in `.venv` were compared with PyPI. Core packages were already current;
uvicorn was upgraded from 0.56.0 to 0.57.0 and openai from 3.68.0 to 3.69.0 for the final
test run. `jsonpatch`, `linkify-it-py` and `platformdirs` were also upgraded to their
latest releases. `pip list --outdated` still lists `uuid_utils` 0.20.0, a transitive
dependency of `langchain-core` and `langsmith` whose latest 1.3.0 is a major upgrade; it
is not imported directly by RECONX.

Database and migration dependencies:

- SQLAlchemy 2.1.10 (latest)
- alembic 1.20.1 (latest)
- SQLite 3.54.1
- pyproject constraint: Python >=3.12

AI client dependencies:

- langgraph 1.3.3
- langchain-core 1.9.4
- openai 3.69.0

## Verification evidence

Live runs on 2026-12-14:

- subfinder 2.17.0: `-d example.com -json -silent -nc -duc`, exit 0, JSONL captured.
- dnsx 1.3.1: A/AAAA/CNAME/MX/NS/TXT against `example.com`, exit 0, JSONL captured.
- httpx 1.13.1: local HTTP lab, exit 0, status/title/tech parsed.
- katana 1.9.0: local HTTP lab, exit 0, 5 JSONL records; endpoints persisted.
- gowitness 3.2.2: local HTTP lab, exit 0, one JPEG and JSONL sidecar. This run found a
  real field-name difference: 3.2.2 writes `file_name`, not `filename`. The adapter was
  fixed and now accepts both.
- ffuf 2.3.0: local HTTP lab with a wordlist, exit 0, 2 matches parsed.
- nuclei 3.11.1: custom local template (no signing required for a local file), exit 0,
  one finding parsed.
- Full local-lab scan: `RECONX_LIVE_TOOLS=1 pytest tests/integration/test_real_latest_tools.py`
  passed. It asserts compatible probe status, completed executions, persisted endpoints
  and a persisted screenshot.

Fixture tests:

- `tests/unit/test_compatibility.py` covers all six statuses, version parsing, missing
  binaries and the unsupported-version error.
- `tests/unit/test_real_output_fixtures.py` parses captured JSON/JSONL from subfinder,
  dnsx, httpx, katana, gowitness, ffuf and nuclei. These are fixture tests, not live
  integration tests.
- `tests/integration/test_orchestrator.py` checks that an unsupported version is skipped
  and recorded instead of executed.
- `tests/integration/test_real_latest_tools.py` is the opt-in live test; normal CI skips
  it because it executes installed external binaries.

## Known limitations

- Python 3.15.3 and Go 1.27.5 were not tested on this host.
- Chromium 159 was not installed. Screenshot verification used Chromium 156.
- waymore 8.9 did not complete a live archive run. Its version cannot be detected from the
  binary because upstream `--version` prints nothing.
- FFUF and nuclei are active tools. They still require explicit approval; the live runs
  used the local lab only.
- A version inside the minimum range but below the tested version is not a compatibility
  claim. Upgrade to the latest stable release for verified behavior.
