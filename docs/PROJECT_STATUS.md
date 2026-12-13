# RECONX project status

Last updated: 2026-12-12
Version: 0.1.1 (alpha)

This file states exactly what exists, what was tested, and what was not verified. It is
updated with every meaningful change.

## Environment used for verification

| Item | Value |
| --- | --- |
| OS | Kali GNU/Linux Rolling 2026.4 |
| Python | 3.14.10 in `.venv` |
| Installed external tools | subfinder 2.17.0, ffuf 2.3.0 |
| Missing external tools | dnsx, httpx, waymore, katana, gowitness, nuclei |
| Go toolchain | not installed |
| OpenRouter | reachable; no API key was available, so no live completion was made |

## Implemented and tested

| Area | State | Evidence |
| --- | --- | --- |
| Configuration (YAML, env, `.env`) | done | `tests/unit/test_config.py` |
| Workspace paths (Linux/macOS/Windows) | done | `tests/unit/test_config.py` |
| Secret redaction in logs and messages | done | `tests/unit/test_redact.py` |
| SQLite + SQLAlchemy models (12 tables) | done | `tests/unit/test_database.py` |
| Alembic initial migration | done | migration applied in every test run |
| Event system (persist then publish) | done | `tests/unit/test_events.py` |
| Scope engine (include/exclude/IP/CIDR/DNS) | done | `tests/unit/test_scope.py`, `tests/security` |
| Safe runner (timeout, process group, cap) | done | `tests/unit/test_runner.py` |
| subfinder adapter | done | argv test, parse test, fake-binary end-to-end |
| dnsx adapter | done | parse test, fake-binary end-to-end |
| httpx adapter | done | parse test, fake-binary end-to-end |
| waymore adapter | done | file parsing test, fake-binary end-to-end |
| katana adapter | done | parse test, fake-binary end-to-end |
| gowitness adapter | done | JSONL sidecar test, fake-binary end-to-end |
| ffuf adapter (approval gated) | done | parse test, approval flow test |
| nuclei adapter (approval gated) | done | parse test, approval flow test |
| Orchestrator (chain, persist, skip, resume) | done | `tests/integration/test_orchestrator.py` |
| Pause / resume / cancel by database status | done | orchestrator tests |
| Retry approval + new attempt | done | orchestrator and database tests |
| Execution graph from database | done | `test_execution_graph_is_rebuilt_from_database` |
| Attack-surface graph (NetworkX) | done | used by TUI and CLI; rendered in tests |
| Timeline renderer | done | CLI `graph show --timeline` |
| CLI (setup, doctor, config, db, tools, ai, scan, approvals, graph, report, integrations, tui) | done | `tests/integration/test_cli.py` |
| TUI (5 tabs, keyboard control, live refresh) | done | `tests/integration/test_tui.py` |
| Setup wizard | done | `tests/integration/test_setup.py` |
| Doctor | done | `tests/integration/test_doctor.py` |
| AI schemas and validation | done | `tests/unit/test_ai.py` |
| OpenRouter client (request shape, errors, usage) | done with a fake client | `tests/unit/test_ai.py` |
| LangGraph workflow | constructed and compiled | exercised only with a fake client |
| Markdown and HTML reports | done | report tests |
| Burp REST client | request/response only | `tests/integration/test_integrations.py` |
| Caido GraphQL client | request/response only | `tests/integration/test_integrations.py` |
| URL/scope export for Burp and Caido | done | integration tests |
| Offline demo (`reconx demo`) | done | `tests/integration/test_demo.py` |
| Scope file support | done | `tests/unit/test_scope_file.py` |
| Fresh clone install | verified in a new venv: install, doctor, setup, demo | 12 Dec 2026 |
| Doctor database states (fresh, healthy, corrupted, directory, drift, unreadable) | done | `tests/integration/test_doctor_database.py` |
| CI repository guard (secrets, tracked `.env`, unsafe shell) | done | `tests/security/test_ci_guard.py`, `tools/ci_security.py` |
| Local dashboard (API, websocket snapshot, token guard, approvals, launcher) | done | `tests/integration/test_dashboard_api.py`, `test_dashboard_launch.py`; checked by hand with a demo scan |
| Test suite | 173 passed, 0 failed | `pytest` |
| Lint and format | clean | `ruff check .`, `ruff format --check .` |

## External tool verification (12 Dec 2026)

Only installed binaries were executed; everything else stays unverified.

| Tool | Version | Command run | Result |
| --- | --- | --- | --- |
| subfinder | 2.17.0 | `subfinder -d example.com -json -silent -nc -duc` (reserved domain) | exit 0, 22,671 JSON lines, all parsed, no warnings |
| ffuf | 2.3.0 | `ffuf -u http://127.0.0.1:8765/FUZZ -w words.txt -mc 200,204,301,302,307,401,403 -of json -o ffuf.json -s` against a local test server | exit 0, 2 matches, URLs and status codes parsed correctly |
| dnsx, httpx, waymore, katana, gowitness, nuclei | not installed | none | unverified, fixture-tested only |

## Not verified (honest list)

1. **No real run of six tools.** dnsx, httpx, waymore, katana, gowitness and nuclei are
   not installed here. Their adapters were tested with fake binaries that emit the same
   JSON shapes documented by the vendors, plus saved-output parsers. Real CLI drift
   (flags, key names) remains a risk and is the first thing to re-test on a machine with
   the tools installed.
2. **No live OpenRouter completion.** The client is covered by a fake client and by a
   real reachability check of `openrouter.ai`. A paid call was not made.
3. **No live Burp Suite or Caido instance.** Both clients only have mocked HTTP tests.
   The Burp REST API requires Burp Suite Professional; Caido's GraphQL schema differs
   between releases.
4. **No Windows or macOS run.** Paths are implemented and unit tested for those
   platforms, but the application was not executed there.
5. **No PostgreSQL run.** The models use portable SQLAlchemy types, but migrations were
   only executed against SQLite.
6. **Pause is coarse.** A running tool finishes; pause takes effect at the next stage.
   Cancel terminates the process group immediately.
7. **DNS rebinding is mitigated, not eliminated.** Hosts are resolved and checked before
   a run, but external tools perform their own resolution. Discovered assets are
   re-checked against scope.

## Known functional limits

- The AI workflow runs one analysis pass per scan and returns proposals. It does not
  plan multi-step campaigns.
- Attack-surface rendering is capped (200 nodes in the TUI, 120 in the CLI tree).
- The TUI refreshes the whole view every two seconds; very large scans will feel slow.
- `ffuf` needs a wordlist path in `config/tools.yaml`; it is skipped otherwise.

## Publication

| Item | Value |
| --- | --- |
| Repository | https://github.com/T-HITESH-CHOW/RECONX (public) |
| Default branch | `main` |
| Release | `v0.1.1` |
| CI | GitHub Actions: tests on Python 3.12, 3.13 and 3.14, a package smoke test, and a security job that runs `tools/ci_security.py` |
| Documentation | short `README.md`; detail in `docs/` (`command-reference.md`, `troubleshooting.md`, and the rest) |

## Next work

1. Re-test all eight adapters on a machine with the real binaries; add fixture files from
   real output.
2. Live-test Burp and Caido with a local instance and document exact versions.
3. Add PostgreSQL CI job.
4. Add per-host concurrency to large crawls.
