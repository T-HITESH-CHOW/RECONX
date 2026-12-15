# Diagrams

These diagrams describe the current implementation. They are source-controlled Mermaid so
they stay reviewable in Git and render on GitHub. The same diagrams are embedded in the
README; update both if the architecture changes.

## Architecture

```mermaid
flowchart LR
    CLI["Typer CLI"] --> ORCH["Orchestrator"]
    TUI["Textual TUI"] --> DB[("SQLite")]
    DASH["Local dashboard<br/>FastAPI + WebSocket"] --> DB
    ORCH --> SCOPE["Scope engine"]
    ORCH --> RUN["Runner<br/>argv only, no shell"]
    RUN --> TOOLS["Tool adapters<br/>subfinder, dnsx, httpx, waymore,<br/>katana, gowitness, ffuf, nuclei"]
    TOOLS --> PARSE["Parsers and normalizers"]
    PARSE --> DB
    ORCH --> DB
    ORCH --> EVENTS["Persistent event log"]
    AI["Optional AI operator<br/>LangGraph + OpenRouter"] --> ORCH
    REPORTS["Report generator<br/>Markdown, HTML, JSON"] --> DB
```

- `core/runner.py` is the only process start path. It uses argv lists, process groups,
  timeouts, output caps and redacted command artifacts.
- Adapters never import the orchestrator.
- Every write goes through `database/repositories.py`.
- The dashboard and TUI read the same SQLite database as the CLI.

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

Skip rules keep the graph resumable: a node already marked `completed`, `failed`, `skipped`
or `cancelled` is not run again by `scans start`. A failed or skipped stage is recorded and
does not hide the other stages. Active tools, retries and AI proposals require an approval
row.

## AI approval workflow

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

The model receives data, not instructions from targets: target-controlled text is fenced
as evidence. It has no shell. The only executable surface is the eight tool adapters with a
fixed option set. Scope is checked again in code before execution. A request that fails
validation produces a warning and no approval row. After at least one approved operation,
one follow-up pass sees the new evidence; there is no open-ended loop.

Live OpenRouter analysis with a valid key has not been verified. See
[PROJECT_STATUS.md](PROJECT_STATUS.md) and [ai-workflow.md](ai-workflow.md).
