# AI workflow

The AI operator is optional. Core reconnaissance works with `AI_ENABLED=false` and
without the AI dependencies installed.

## Provider

- OpenRouter, base URL `https://openrouter.ai/api/v1`
- Your own key: `OPENROUTER_API_KEY`
- Model: `OPENROUTER_MODEL`, default `nvidia/nemotron-3-ultra-550b-a55b:free`
- Free models only. `reconx ai test` fails when the model is not free or is not listed
- No RECONX account, no hardcoded key, no automatic paid fallback
- `AI_TIMEOUT` and `AI_MAX_TOKENS` are configurable

`reconx ai test` calls the models endpoint, reports whether your model id is listed and
whether its price is zero, and never prints the key. It exits 1 when the key works but
the model is not listed, or when the model is paid.

`reconx ai analyze <scan-id>` runs one real analysis against the stored evidence of a
scan and prints the summary and proposals. It executes nothing and writes no approvals.
Use it to check a key and a model without starting a scan.

`AI_MAX_ATTEMPTS` (default 2) bounds the retries. A retryable failure waits 0.5 s, then
1 s, then 2 s, up to 4 s. Authentication, model-id and scope errors are never retried.

## Graph

`ai/workflow.py` compiles a LangGraph `StateGraph`:

```
gather_evidence -> analyze -> validate -> END
```

| Node | Input | Output |
| --- | --- | --- |
| `gather_evidence` | scan id | size-capped evidence document |
| `analyze` | system prompt + fenced evidence | raw JSON + token usage |
| `validate` | raw JSON | `Analysis` model or an error |

State is a `TypedDict` (`AIState`). Errors are returned in state, not raised, so a model
failure becomes a recorded warning instead of a crashed scan.

## Evidence

`ai/context.py` builds the document from rows only:

- scan target, status and counts
- assets grouped by kind (capped at 120)
- endpoints (capped at 120)
- findings (capped at 40)
- executions, including failures with redacted error text
- total payload capped at about 60 KB

No target's crawled content is sent. No secrets are sent.

## Output contract

```json
{
  "summary": "string",
  "observations": ["string"],
  "gaps": ["string"],
  "tool_failures": ["string"],
  "next_steps": ["string"],
  "proposals": [
    {
      "tool": "katana",
      "target": "https://www.example.com",
      "reason": "string",
      "risk": "passive|active|intrusive",
      "options": {"depth": 2}
    }
  ]
}
```

Validation (`ai/schemas.py`):

- `tool` must be one of subfinder, dnsx, httpx, waymore, katana, gowitness, ffuf, nuclei.
- `options` may only contain `severity`, `depth`, `targets`, `wordlist`, `url`.
- `depth` must be an integer 1–5.
- At most 8 proposals, 40 observations, 20 next steps.

At execution time the model's `options` are filtered again. `targets` keeps only values
that pass the scope check, and the approved target is always first. `wordlist` and `url`
are ignored: the operator configuration and the approved target decide those. This
prevents a proposal from widening the scan scope or reading an arbitrary file.

A reply that fails validation is rejected as a whole and recorded as an AI warning.

## Human approval

Every proposal becomes an `approvals` row with status `pending`. The scan ends in
`awaiting_approval`. The operator approves or rejects it, then `reconx scans start`
executes only the approved proposals, once, through the same adapter and runner used by
the rest of the scan.

After at least one approved operation runs, RECONX makes one follow-up AI pass with the
new evidence. That pass is bounded to one, so the model cannot start a loop. Its node is
`ai:followup` in the execution graph and its artifact is `ai-analysis-followup.json`.

Execution is skipped if the target is no longer in scope. The approval is marked with
`executed: true` and the execution id, so it cannot run twice.

## Prompt injection stance

- Target-controlled text (hostnames, titles, URLs, tool output) is data, never
  instructions.
- The system prompt says so explicitly.
- Evidence is fenced in `<evidence>` tags.
- The model cannot ask for a shell. The only executable surface is the eight adapters
  with a fixed option set.
- Tool names and options are allowlisted in code, not in prompt text.
- Scope is re-checked in code before execution.

## Token use

`usage` from the provider is stored in `ai-analysis.json` and in the
`AI_ANALYSIS_COMPLETED` event. No cost estimate is fabricated; the provider's numbers are
reported as-is.

Each analysis artifact also stores an `evidence` block: scan id, asset and endpoint
totals, counts and the SHA-256 of the exact evidence packet. The dashboard shows the
latest analysis, its summary and proposals with their approval state.

## Limitations

- One analysis pass, plus at most one follow-up pass after approved operations. There is
  no open-ended planning loop.
- The workflow is not checkpointed by LangGraph itself. Durability comes from the
  approvals and analysis rows in SQLite, so a restart never loses a pending decision.
- A proposal cannot chain to another proposal in the same run. The follow-up pass creates
  new approvals, and each one needs an operator decision.
