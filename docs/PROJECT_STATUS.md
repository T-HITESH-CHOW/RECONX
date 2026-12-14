# RECONX project status

Last updated: 2026-12-14
Version: 0.3.0 (alpha)

This file states exactly what exists, what was tested, and what was not verified.

## Environment used for verification

| Item | Value |
| --- | --- |
| OS | Kali GNU/Linux Rolling 2026.4 |
| Python | 3.14.10 in `.venv` |
| Installed external tools | subfinder 2.17.0, dnsx 1.3.1, httpx 1.13.1 (ProjectDiscovery), katana 1.9.0, gowitness 3.2.2, ffuf 2.3.0, nuclei 3.11.1 |
| Missing external tools | waymore |
| Browser used for UI checks | system Chromium (headless); gowitness screenshot run not performed |
| OpenRouter | no API key was available. The configured model was listed publicly with zero price on 14 Dec 2026; no live analysis succeeded |

## Implemented and tested

| Area | State | Evidence |
| --- | --- | --- |
| Configuration (YAML, env, `.env`) | done | `tests/unit/test_config.py` |
| Workspace paths (Linux/macOS/Windows) | done | `tests/unit/test_config.py` |
| Secret redaction in logs and messages | done | `tests/unit/test_redact.py` |
| SQLite + SQLAlchemy models (12 tables) | done | `tests/unit/test_database.py` |
| Alembic initial migration | done | applied in every test run |
| Event system (persist then publish) | done | `tests/unit/test_events.py` |
| Scope engine (include/exclude/IP/CIDR/DNS) | done | `tests/unit/test_scope.py`, `tests/security` |
| Safe runner (timeout, process group, cap) | done | `tests/unit/test_runner.py` |
| Version detection (labelled version preferred) | done | `tests/unit/test_version_parse.py` |
| subfinder adapter | done, real run | argv/parse tests, 12 Dec run |
| dnsx adapter (`-l` input list) | done, real run | 13 Dec run on example.com |
| httpx adapter (ProjectDiscovery) | done, real run | 13 Dec run against a local lab |
| waymore adapter | done, fixture only | file parsing test, fake-binary end-to-end |
| katana adapter | done, real run | 13 Dec run against a local lab |
| gowitness adapter (JSONL writer, browser check) | done, dependency-gated | JSONL test; skips when Chrome is missing |
| ffuf adapter (approval gated) | done, real run | 13 Dec run against a local lab |
| nuclei adapter (approval gated, v3 only) | done, version verified | parse test, approval flow test |
| Orchestrator (chain, persist, skip, resume) | done | `tests/integration/test_orchestrator.py` |
| Pause / resume / cancel by database status | done | orchestrator tests |
| Retry approval + new attempt | done | orchestrator and database tests |
| Execution graph from database | done | `test_execution_graph_is_rebuilt_from_database` |
| Attack-surface graph (NetworkX) | done | used by TUI, CLI and dashboard |
| One-command `reconx scan <target>` | done, real run | 13 Dec local-lab run: completed, 3 reports |
| `history`, `report`, `stop` | done; no scan id needed in the normal path | `tests/integration/test_cli.py` |
| Current-scan restore | done; newest active scan wins, else newest scan | `repo.current_scan`, TUI and dashboard tests |
| Scan comparison | done; previous completed scan of the same target | `test_scan_comparison_uses_stored_rows` |
| Automatic Markdown, HTML and JSON reports | done | `tests/unit/test_reporting.py` |
| CLI (setup, doctor, config, db, tools, ai, scans, approvals, graph, reports, integrations, tui) | done | `tests/integration/test_cli.py` |
| TUI (9 sections, responsive layout, keyboard control, live refresh) | done | `tests/integration/test_tui.py` at 80×24, 100×30, 120×40 and 160×50 |
| Setup wizard | done | `tests/integration/test_setup.py` |
| Doctor | done | `tests/integration/test_doctor.py` |
| AI schemas and evidence grounding | done; uncited observations and proposals are removed | `tests/unit/test_ai.py` |
| OpenRouter client (auth, retry, JSON repair, errors, usage) | done; fake-client tests plus a real rejected-key request | `tests/unit/test_ai.py`, `reconx ai test` with a dummy key |
| AI connection test (model list, free price, real completion) | done; real completion not possible without a key | `tests/unit/test_ai.py` |
| AI proposal fields (evidence, expected outcome, approval) | done; preserved in the approval row | `test_ai_proposals_become_approvals_with_evidence` |
| LangGraph workflow | constructed and compiled | exercised only with a fake client |
| Burp REST and Caido GraphQL clients | request/response only | `tests/integration/test_integrations.py` |
| URL/scope export for Burp and Caido | done | integration tests |
| Offline demo (`reconx demo`) | done | `tests/integration/test_demo.py` |
| Dashboard API, websocket, token guard, launcher | done | `tests/integration/test_dashboard_api.py`, `test_dashboard_launch.py` |
| Dashboard UI (9 views, scan selector, 2D graph interactions) | checked in a headless browser | 14 Dec, demo scan; 0 console errors |
| Execution pipeline (input → processors → outputs, dependencies, node details) | done, checked in Chromium | 14 Dec, 14 nodes / 16 edges from stored rows |
| Attack surface (2D layered SVG, search, filters, fit, export) | done, checked in Chromium | 14 Dec |
| Responsive dashboard | done, checked | 1600×1000 and 390×844; no page-level horizontal overflow |
| Reduced motion | done, CSS rule | edge animation disabled under `prefers-reduced-motion` |
| AI scope-safe options and one follow-up pass | done | `test_orchestrator.py` |
| Free-model default, paid-model refusal and free alternatives | done | `test_ai.py`, public model list check |
| Dashboard AI panel (evidence, expected outcome, grounding) | done, checked in Chromium | stored analysis display test; 0 console errors; no live model response |
| Test suite | 230 passed, 0 failed | `pytest` |
| Lint and format | clean | `ruff check .`, `ruff format --check .` |
| Repository security guard | clean | `python tools/ci_security.py` on 143 files |

## External tool verification (13 Dec 2026)

Only installed binaries were executed; everything else stays unverified.

| Tool | Version | Command run | Result |
| --- | --- | --- | --- |
| subfinder | 2.17.0 | `subfinder -d example.com -json -silent -nc -duc` (reserved domain, 12 Dec) | exit 0, 22,671 JSON lines, all parsed |
| dnsx | 1.3.1 | `dnsx -l dnsx.txt -json -a -aaaa -cname -mx -ns -txt -resp` on example.com | exit 0, 2 hosts, 8 addresses, 10 records |
| httpx | 1.13.1 | `httpx -l targets.txt -json -sc -title -td` against a local lab server | exit 0, 1 live endpoint, status 200, technologies parsed |
| katana | 1.9.0 | `katana -list targets.txt -jsonl -d 1` against a local lab server | exit 0, 3 endpoints parsed |
| ffuf | 2.3.0 | `ffuf -u http://127.0.0.1:PORT/FUZZ -w words.txt -of json` against a local lab server | exit 0, 3 matches parsed |
| gowitness | 3.2.2 | version probe only | needs Chrome/Chromium; the stage now skips with a clear message |
| nuclei | 3.11.1 | version probe only | v3 detected correctly; not executed (no template run) |
| waymore | not installed | none | adapter fixture-tested only |

## End-to-end result (14 Dec 2026)

```bash
RECONX_WORKSPACE=/tmp/reconx-lab-ui reconx scan http://127.0.0.1:9101 --allow-private --yes --no-browser
```

Result: `completed`, 3 assets, 2 endpoints, 4 executions, 31 events, 0 findings and
Markdown, HTML and JSON reports. The new 2D dashboard showed the same counts and 14
pipeline nodes with 12 edges; it reported 0 console errors.

AI-enabled negative run:

```bash
RECONX_WORKSPACE=/tmp/reconx-ai-lab AI_ENABLED=true OPENROUTER_API_KEY= \
  reconx scan http://127.0.0.1:9102 --allow-private --yes --no-browser
```

Result: `completed`, 3 assets, 2 endpoints, 4 executions, 32 events. The AI node was
`skipped` with `AI_ENABLED is true but OPENROUTER_API_KEY or OPENROUTER_MODEL is missing`.
No AI analysis artifact, proposal or approval was written. This is the honest no-key path,
not a live model test.

## End-to-end result (13 Dec 2026)

```bash
RECONX_WORKSPACE=/tmp/reconx-e2e3 reconx scan http://127.0.0.1:9100 --allow-private --yes --no-browser
```

Result: `completed`, 3 assets, 2 endpoints, 3 executions, 26 events, Markdown, HTML and
JSON reports written. The dashboard showed the same 3 assets, 2 endpoints and 3 reports
in a headless browser with no console errors. A second earlier run took 56 s because
subfinder ran against an IP; that stage is now skipped for IP targets.

## Not verified (honest list)

1. **No live AI analysis.** There is no OpenRouter key in this environment; `.env`
   contains only `AI_ENABLED=false`. The workflow, connection probe, retry, JSON repair,
   schema validation and grounding are tested with fake clients. A real request with a
   dummy invalid key confirmed the rejection path and secret-free error text, but not a
   successful model response.
2. **No waymore run.** The package is not installed.
3. **No gowitness screenshot.** Chrome/Chromium is not installed; the dependency check
   and JSONL parsing are tested instead.
4. **No nuclei template run.** The binary is detected; template execution and its network
   traffic were not run here.
5. **No Burp Suite or Caido instance.** Their clients were tested with mocked responses.
6. **Windows and macOS are untested.** Only Linux was used.
7. **No publish-subscribe event bus.** The dashboard polls the database once a second.
