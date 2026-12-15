# AI workflow

The AI operator is optional. Core reconnaissance works with `AI_ENABLED=false` and
without the AI dependencies installed.

## Provider

- OpenRouter, base URL `https://openrouter.ai/api/v1`
- Your own key: `OPENROUTER_API_KEY`, or a keyring reference in `OPENROUTER_API_KEY_REF`
- Model: `OPENROUTER_MODEL`, with `AI_MODEL_MODE=auto|manual|router`
- Free models only, discovered from the live catalogue. `reconx ai test` fails when the
  model is missing, paid or of unknown price
- No RECONX account, no hardcoded key and no automatic paid fallback
- `AI_TIMEOUT`, `AI_MAX_TOKENS` and `AI_MAX_ATTEMPTS` are configurable

## Free model discovery

`GET https://openrouter.ai/api/v1/models` is the source. A model is eligible only if its
prompt and completion prices are exactly zero, its input and output modalities include
text, it accepts structured JSON output (`response_format` or `structured_outputs`) and it
is not an embedding, reranking, image, audio, music or video model. `:free` in the id is
not enough. The `openrouter/free` router is excluded from the pinned list and offered as a
separate routing choice.

The score is transparent: reasoning 30, tools 15, structured output 15 (20 with both
structured parameters), context up to 20, provider reliability 10, cybersecurity wording
5 and latency 0 because the catalogue has no reliable latency field. Parameter count is
not used.

Automatic mode validates up to three ranked free models with a real structured request
and saves the first working one. Before every scan analysis, and before a model switch,
RECONX re-fetches the catalogue and verifies zero pricing. If the model is paid, missing
or the catalogue cannot be fetched, the AI node is marked failed with a warning and the
rest of the scan continues. If automatic mode finds a validated free replacement, it
saves the new model and emits a warning. A request that already started is never moved to
a different model. A manual model is never switched automatically.

`reconx ai test`:

1. Reads the model list and checks that the configured id is present.
2. Checks the listed prompt and completion prices. A paid model fails. No paid model is
   selected.
3. Sends a small structured completion. The model list is public, so only the completion
   proves that the key is valid and that the key can use this model.
4. Prints only `set` or `not set` for the key. The key is not stored in the database or
   written to a report.

If the model is missing, the command prints free alternatives from the current catalogue.
It does not change `OPENROUTER_MODEL`. Use `reconx ai models`, `reconx ai refresh`,
`reconx ai select` and `reconx ai mode` to inspect and change the selection.

`reconx ai analyze <scan-id>` runs one real analysis against stored evidence. It executes
nothing and writes no approvals. Use it to inspect the model output without a scan.

`AI_MAX_ATTEMPTS` (default 2) bounds retries. A retryable failure waits 0.5 s, then 1 s,
then 2 s, up to 4 s.

## Error handling

| Failure | Behaviour |
| --- | --- |
| Missing key | Clear error before a request; `reconx setup` guidance |
| Rejected key (401/403) | No retry; the message says the key was rejected |
| Model missing (404) | No retry; free alternatives are listed; no model is changed |
| Paid or unknown price | `reconx ai test` fails; no probe with a paid model |
| Rate limit (429) | Retry with bounded backoff; final error asks the operator to wait |
| Timeout | Retry with bounded backoff; final error names `AI_TIMEOUT` |
| Network/DNS/TLS failure | Retry; final error names the connection or base URL |
| Malformed JSON | One repair request with a stricter instruction |
| Schema failure | One repair request; a second failure is recorded and creates no approval |
| Context length | No retry; the message says the evidence is too large for the model |
| JSON response mode unsupported | One retry without `response_format`; the prompt still requires JSON |
| Empty reply | Clear error; no empty analysis is stored |

Provider error text passes through `redact_text`. A key, bearer token or authorization
header cannot appear in an event, artifact or terminal message.

## Graph

`ai/workflow.py` compiles a LangGraph `StateGraph`:

```
gather_evidence -> analyze -> validate (schema + evidence grounding) -> END
```

| Node | Input | Output |
| --- | --- | --- |
| `gather_evidence` | scan id | capped evidence document with stable references |
| `analyze` | system prompt + fenced evidence | raw JSON + token usage |
| `validate` | raw JSON | grounded `Analysis` or an error |

State is a `TypedDict` (`AIState`). Errors are returned in state, not raised, so a model
failure becomes a recorded warning instead of a crashed scan.

## Evidence

`ai/context.py` builds the document from rows only:

- scan target, status, counts and scope rules
- assets grouped by kind, each with `ref`, source and clipped stored data
- relations with source and target references
- endpoints with `ref`, URL, status, content type, source and stored title/technology
- findings with `ref`, severity, target, status and clipped stored evidence
- executions with `ref`, adapter, stage, status, metrics and redacted error
- failures with the stored status and error
- explicit limits and a `truncated` flag

Limits: 240 assets (40 per kind), 120 endpoints, 40 findings, 200 relations and 40
executions. The prompt is capped at 60,000 characters. No crawled page body, secret or
arbitrary file is sent.

Every asset, endpoint, finding and execution has an exact reference:

```
asset:12
endpoint:4
finding:2
execution:exec_...
scan:scan_...
```

The model may cite only these references.

## Output contract

```json
{
  "summary": "string",
  "observations": ["nginx serves the host [asset:12]"],
  "gaps": ["missing evidence"],
  "tool_failures": ["failed tool and stored error"],
  "next_steps": ["useful next step"],
  "proposals": [
    {
      "tool": "katana",
      "target": "https://www.example.com",
      "reason": "the stored service and endpoint support a crawl",
      "evidence": ["asset:12", "endpoint:4"],
      "expected_outcome": "new stored endpoints under the host",
      "risk": "active",
      "approval_required": true,
      "options": {"depth": 2}
    }
  ]
}
```

Validation (`ai/schemas.py`):

- `tool` must be one of subfinder, dnsx, httpx, waymore, katana, gowitness, ffuf, nuclei.
- Every proposal needs at least one evidence reference and a non-empty
  `expected_outcome`.
- Evidence references must use the five allowed prefixes.
- `options` may only contain `severity`, `depth`, `targets`, `wordlist`, `url`.
- `depth` must be an integer 1–5.
- At most 8 proposals, 40 observations, 20 next steps.

## Evidence grounding

Schema validation does not prove that a statement is supported by the scan. After schema
validation, `ground_analysis` checks the citations:

- An observation must have at least one bracketed reference, and every cited reference
  must exist in the evidence packet. Uncited observations are removed.
- A proposal keeps only references that exist. A proposal with no valid reference is
  removed.
- The proposal target host must appear in the stored target, assets, endpoints or
  findings. A proposal for a host that was not collected is removed.
- A `tool_failures` entry must mention a stored failed or skipped adapter, or its execution
  reference. An invented failure is removed.
- `approval_required` is forced to `true`.
- Removed items are recorded as `TOOL_WARNING` events and in the `grounding` list of the
  analysis artifact. They are not silently shown as facts.

The dashboard shows the grounding messages, the evidence references and the expected
outcome for each proposal.

At execution time the model's `options` are filtered again. `targets` keeps only values
that pass the scope check, and the approved target is always first. `wordlist` and `url`
are ignored: the operator configuration and the approved target decide those. This
prevents a proposal from widening the scan scope or reading an arbitrary file.

## Human approval

Every proposal becomes an `approvals` row with status `pending`, including passive
proposals. The scan ends in `awaiting_approval`. The operator approves or rejects it, then
`reconx scans start` executes only the approved proposals, once, through the same adapter
and runner used by the rest of the scan.

The approval stores the tool, target, reason, evidence references, expected outcome, risk
and `approval_required`. The TUI and dashboard show these fields.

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
- An invented reference removes the statement or proposal before an approval is created.

## Token use

`usage` from the provider is stored in `ai-analysis.json` and in the
`AI_ANALYSIS_COMPLETED` event. No cost estimate is fabricated; the provider's numbers are
reported as-is.

Each analysis artifact stores the model, usage, grounding warnings and an evidence block:
scan id, asset and endpoint totals, counts and the SHA-256 of the exact evidence packet.
The dashboard shows the latest analysis, its summary, observations, gaps, tool failures,
next steps, grounding warnings and proposals.

## Live verification status

No `OPENROUTER_API_KEY` is present in this environment. `.env` contains only
`AI_ENABLED=false`. The following were verified without a live success claim:

- Missing key: `reconx ai test` exits 2 with a clear message.
- Invalid key: a real request with a dummy invalid key reached OpenRouter and the client
  reported `the API key was rejected` without printing the key.
- Public catalogue: the live endpoint returned eligible zero-price text models on
  14 and 15 Dec 2026 through `reconx ai models`; image, music, audio, video and embedding
  entries were excluded. The catalogue can change between requests.
- First launch: a real pseudo-terminal run of `reconx` showed the welcome, accepted `2`
  (no AI), wrote `AI_ENABLED=false` and `AI_SETUP_COMPLETED=true` with mode `0600`, and
  opened the TUI. A second launch skipped the wizard and opened the TUI directly.
- Local scan with `AI_ENABLED=true` and no key: scan completed, the AI node was marked
  `skipped` with the missing-key warning, and no analysis, proposal or approval was
  written.
- Authentication, completion, rate-limit, timeout, malformed JSON, schema, context-length,
  model-missing, pricing-change and fallback paths: fake-client and mocked-catalogue
  tests.

A real scan with a real model response, real recommendations, real approval creation and
the dashboard display remains unverified until a key is configured. The mock tests are
not presented as live AI verification.

## Limitations

- One analysis pass, plus at most one follow-up pass after approved operations. There is
  no open-ended planning loop.
- The workflow is not checkpointed by LangGraph itself. Durability comes from the
  approvals and analysis rows in SQLite, so a restart never loses a pending decision.
- A proposal cannot chain to another proposal in the same run. The follow-up pass creates
  new approvals, and each one needs an operator decision.
- Free-model JSON quality is model-dependent. A schema or grounding failure is visible,
  but it can remove useful output.
