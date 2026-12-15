# AI operator guide

The AI operator is optional. With `AI_ENABLED=false`, reconnaissance, scanners, reports,
the TUI and the dashboard all work normally. The AI reads stored evidence and proposes
next steps; it never runs a command. Every proposal becomes an approval row and waits
for a human decision.

For the implementation and the full error table, see
[ai-workflow.md](ai-workflow.md). For environment variables, see
[configuration.md](configuration.md).

## Enable AI on first launch

The first `reconx` run shows the welcome wizard. Choose `1` to enable AI, then:

1. Enter your OpenRouter key at the masked prompt. Get one at
   <https://openrouter.ai/keys>.
2. RECONX reads `GET https://openrouter.ai/api/v1/models`.
3. Choose automatic, manual or router selection (below).
4. RECONX tests the model with one small structured request before it saves anything.
5. The TUI opens.

If you choose `2` (no AI), RECONX writes `AI_ENABLED=false` and
`AI_SETUP_COMPLETED=true`, and no key is requested. Later launches open the TUI directly.

You can run `reconx setup` or `reconx ai setup` at any time to change the configuration.

## Free model discovery

RECONX does not trust the `:free` suffix. A model is eligible only when:

- its prompt and completion prices are exactly zero;
- its input and output modalities include text;
- it supports structured JSON output (`response_format` or `structured_outputs`);
- it is not an embedding, reranking, image, audio, music or video model.

`openrouter/free` is excluded from the pinned list and offered as a separate router
choice.

Ranking uses visible weights: reasoning 30, tools 15, structured output 15 (20 with both
structured parameters), context up to 20, provider reliability 10, cybersecurity wording
5 and latency 0 (the catalogue has no reliable latency field). Parameter count is not
used.

## Selection modes

| Mode | Stored settings | Behaviour |
| --- | --- | --- |
| Automatic | `AI_MODEL_MODE=auto` | Try up to three ranked free models with a real structured request. Save the first working one. |
| Manual | `AI_MODEL_MODE=manual` | Use the pinned `OPENROUTER_MODEL` chosen from the eligible list. |
| Router | `AI_MODEL_MODE=router`, `OPENROUTER_MODEL=openrouter/free` | OpenRouter chooses a model per request. The model can vary, so analysis is not reproducible. Prefer a pinned model. |

Before every scan analysis, and before a model change, RECONX re-reads the catalogue and
checks that pricing is still zero. If the model is missing, paid or cannot be verified,
the AI step stops with a warning and the rest of the scan continues. There is no paid
fallback.

In automatic mode, if the configured model becomes unavailable, RECONX checks the free
catalogue, validates a free replacement and tells you before switching. A request that
already started is never moved to a different model. Manual and router selections are
never switched automatically.

## Commands

```bash
reconx ai status                  # mode, model and key state (never the key)
reconx ai models                  # eligible free models with prices, context, capabilities and score
reconx ai models --limit 10       # show only the first 10 rows
reconx ai refresh                 # re-read the catalogue and revalidate the saved model; no model change
reconx ai select                  # interactive: automatic, manual or router; tests before save
reconx ai mode auto|manual|router # switch mode
reconx ai test                    # key, model, zero price and structured response check
reconx ai test --model MODEL_ID   # test another model without saving it
reconx ai setup                   # re-run the AI part of the wizard
reconx ai enable                  # turn AI on when a key and model are set
reconx ai disable                 # turn AI off; scanners keep working
reconx ai analyze <scan-id>       # one real analysis of stored evidence; executes nothing
```

`reconx ai test` exits `2` when no key is configured and `1` when the key, model, price or
structured response fails. A missing model prints current free alternatives without
changing the configuration. The command never prints the key.

## Credential storage

- The key is read from `OPENROUTER_API_KEY` or a keyring reference in
  `OPENROUTER_API_KEY_REF`.
- When an OS keyring is available, the secret is stored there and only the reference is
  written to `.env`.
- When no keyring is available, the key is written to `.env` with file mode `0600` where
  the OS supports it. `.env` is excluded from Git.
- The key is never written to SQLite, reports, logs, the TUI or the dashboard.
- `reconx ai status` shows only `set` or `not set`.

## Failure handling

| Failure | Behaviour |
| --- | --- |
| Invalid key format in the wizard | Ask again, up to three tries, then continue without AI |
| Rejected key (401/403) during setup | Explain the problem, offer one retry with a different key, or continue without AI |
| OpenRouter unreachable during setup | Explain the problem and continue without AI; never trap the user in setup |
| Missing or paid model at test or scan time | Fail or skip the AI step with a warning; never call a paid model |
| Rate limit, timeout, network error | Bounded retries with backoff, then a clear error |
| Malformed JSON or schema failure | One repair request; a second failure creates no approval |
| Context too large | No retry; the message says to reduce the evidence or raise `AI_MAX_TOKENS` |
| Unsupported response format | One retry without `response_format`; the prompt still requires JSON |

## Safety boundary

- The model receives a capped evidence packet with `asset:`, `endpoint:`, `finding:`,
  `execution:` and `scan:` references. It does not receive a shell.
- A proposal must use one of the eight tool adapters, cite existing evidence, name a host
  that appears in the stored data and state an expected outcome.
- Uncited observations and proposals are removed and recorded as warnings.
- Model-supplied `targets`, `wordlist` and `url` values cannot widen the scope.
- Every proposal becomes an approval row. Nothing runs without a human decision.
- At most one follow-up analysis runs after approved operations; there is no open-ended
  planning loop.

## Live verification status

No OpenRouter API key was available in the validation environment. The live catalogue
and the zero-price filters were checked on 14 and 15 Dec 2026. Missing-key, rejected-key,
missing-model, paid-model, rate-limit, timeout, malformed-JSON, schema-repair,
context-overflow and fallback paths are covered by fake-client and mocked-catalogue tests.
A successful live analysis with a valid key is not yet verified.
