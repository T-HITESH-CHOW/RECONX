# Architecture

RECONX is three cooperating subsystems around one database.

1. **Reconnaissance engine** — adapters, runner, scope enforcement, persistence.
2. **AI orchestration engine** — LangGraph workflow over collected evidence.
3. **Human operator** — CLI and TUI control, approvals, inspection.

Nothing is executed that the operator has not enabled or approved, and every action is
recorded.

## Module map

```
src/reconx/
  cli/          app.py (Typer), doctor.py, setup_wizard.py
  core/         orchestrator.py, runner.py, events.py, enums.py, errors.py
  config/       settings.py, paths.py, default.yaml
  scope/        models.py  (Scope + ScopeRules)
  tools/        base.py, specs.py, registry.py, one module per tool
  ai/           config.py, credentials.py, models.py, provider.py, schemas.py,
                context.py, workflow.py, onboarding.py
  processing/   normalize.py, persist.py
  graph/        execution.py, attack_surface.py
  visualization/render.py, timeline.py
  database/     models.py, session.py, repositories.py, migrations/
  dashboard/    server.py, launch.py, static/ (2D SVG views)
  reporting/    generator.py
  integrations/ burp/, caido/, export.py
  tui/          app.py
```

Dependency direction is one-way: `config`, `core.errors`, `database` at the bottom;
`scope`, `tools`, `processing` above them; `core.orchestrator` coordinates; `cli`, `tui`,
`reporting`, `visualization` at the top. Adapters never import the orchestrator.

## Execution flow

```
scan init      -> Scope.from_rules(...) -> scan row (initialized)
scan start     -> Orchestrator.run()
                    set status running
                    create workflow nodes/edges if missing
                    for each recon stage:
                        wait while paused
                        probe tool (version banner)
                        validate target against scope
                        create execution + attempt rows
                        Runner.run(argv) -> artifacts
                        adapter.parse(outcome) -> ParseResult
                        persist assets/relations/endpoints/findings
                        write execution metrics, node status
                        emit TOOL_COMPLETED / TOOL_FAILED
                    assessment stage: needs approval, then runs
                    AI stage (optional): analysis -> proposals -> approvals
                    status: completed, awaiting_approval, failed or cancelled
```

Skip rules keep the graph resumable: a node that is already `completed`, `failed`,
`skipped` or `cancelled` is not run again by `scan start`.

## The runner is the only exec path

`core/runner.py` is the single place that starts a process:

- argv list only, `asyncio.create_subprocess_exec`, never a shell;
- new session/process group, terminated with SIGTERM then SIGKILL;
- timeout per run, chunked reads, byte and line caps with a `truncated` flag;
- stdout, stderr and the redacted command written to the scan artifact directory;
- the caller records SHA-256 and size in `artifacts`.

## Persistence rules

- Every write goes through `database/repositories.py`.
- An execution has one or more attempts. Retrying inserts a new attempt; old attempts and
  their artifacts stay.
- Events are written first, then published to the in-process bus. A slow consumer cannot
  reorder or lose stored data.
- The execution graph is a projection of `workflow_nodes`, `workflow_edges`,
  `executions` and `execution_attempts`. The TUI and CLI rebuild it on every read, so a
  restart shows the same graph.

## Control by database status

`scans pause`, `scans resume`, `scans cancel` are plain status updates. A running
orchestrator polls the status between stages and during approval waits. Cancel sets an
`asyncio.Event` that the runner uses to terminate the process group. This is why the TUI
and a separate CLI process can control the same scan.

## AI boundary

The AI never receives a shell. It receives a size-capped JSON evidence document inside
`<evidence>` tags, and returns one JSON object validated by `ai/schemas.py`:

- proposal tool must be one of eight known adapters;
- options are limited to `severity`, `depth`, `targets`, `wordlist`, `url`;
- target must already be in scope, checked again by code before execution;
- every proposal becomes an `approvals` row; execution happens only after approval.

## Why these choices

| Decision | Reason |
| --- | --- |
| Synchronous SQLAlchemy sessions | SQLite is single-writer; short sessions with WAL are simpler and predictable |
| asyncio only for subprocess work | Tool execution is IO-bound; the rest is fast DB work |
| Version-banner tool detection | Avoids the Python `httpx` / ProjectDiscovery `httpx` clash and stale installs |
| ASCII graph rendering | Works over SSH with no browser, no fake GUI |
| Approvals in the database, not memory | A restart cannot lose a pending decision |

## Interfaces

The TUI and the browser dashboard are read-only projections of the same database. Both
read scan summaries, workflow nodes, assets, findings, approvals, events and reports from
`repositories.py`. Neither has its own workflow engine or mock data. The dashboard adds a
token-guarded control API; the TUI writes the same status values and events.

The execution pipeline is an SVG projection of `workflow_nodes`, `workflow_edges`,
`executions` and `execution_attempts`. The attack surface is a separate SVG projection of
`assets`, `relations`, `endpoints` and `findings`. They are never mixed.

## Rejected alternatives

- **Docker-first deployment** (as in RedAmon): too heavy for a single-user CLI tool.
- **Neo4j graph database**: SQLite plus NetworkX covers this scale; the graph is derived.
- **Raw `sqlite3` with inline schema** (as in Spyder): no migrations, hard to evolve.
- **Prompt-only structured output** (as in ReconAI): unvalidated model output is a
  safety problem; schemas and allowlists are enforced in code.
- **A WebGL or React build step for the interface**: the project has no bundler and must
  run on integrated graphics. SVG plus ES modules keeps the frontend dependency-free.
