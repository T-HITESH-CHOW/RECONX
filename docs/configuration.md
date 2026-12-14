# Configuration

Three layers, later layers win:

1. `config/default.yaml` (or the bundled default when the file is absent)
2. environment variables with the `RECONX_` prefix
3. `.env` for AI settings only (read by the AI module, not by the YAML loader)

## Precedence and file lookup

`reconx` looks for a config file in this order:

1. `--config <path>`
2. `RECONX_CONFIG=<path>`
3. `<repo>/config/default.yaml`
4. `./config/default.yaml`
5. the bundled `src/reconx/config/default.yaml`

Unknown keys are rejected so a typo cannot silently disable a limit.

## config/default.yaml

| Key | Default | Meaning |
| --- | --- | --- |
| `app.workspace` | `null` | `null` = platform data directory |
| `app.log_level` | `INFO` | `DEBUG`, `INFO`, `WARNING`, `ERROR`, `CRITICAL` |
| `app.log_format` | `console` | `console` or `json` |
| `database.url` | `null` | `null` = `sqlite:///<workspace>/reconx.db` |
| `database.busy_timeout_ms` | `30000` | SQLite lock wait |
| `execution.default_timeout` | `600` | seconds per tool run |
| `execution.max_concurrency` | `4` | reserved for multi-target stages |
| `execution.max_output_bytes` | `33554432` | per-run stdout/stderr cap |
| `execution.max_output_lines` | `200000` | per-run line cap |
| `execution.poll_interval` | `0.5` | control polling seconds |
| `rate_limit.requests_per_second` | `5.0` | our own HTTP calls |
| `retention.artifact_days` | `30` | informational retention setting |

Environment overrides: `RECONX_WORKSPACE`, `RECONX_LOG_LEVEL`, `RECONX_DATABASE_URL`,
`RECONX_CONFIG`.

## config/tools.yaml

```yaml
tools:
  subfinder:
    enabled: true
    binary: subfinder
    timeout: 600
  ffuf:
    enabled: false
    binary: ffuf
    timeout: 900
    options:
      wordlist: null
```

- `enabled: false` makes the stage `skipped` and records why.
- `binary` accepts a bare name or an absolute path. On Kali use
  `binary: httpx-toolkit` for ProjectDiscovery httpx.
- `timeout` overrides `execution.default_timeout` for that tool.
- `options` are adapter-specific: `severity` (nuclei), `depth` (katana), `wordlist`
  (ffuf).
- Assessment tools (`ffuf`, `nuclei`) are **off by default** and are off even if they are
  absent from the file.

RECONX never rewrites this file during a scan. The setup wizard appends binary paths only
after you confirm each one.

## .env

```ini
AI_ENABLED=false
AI_SETUP_COMPLETED=false
AI_MODEL_MODE=manual
OPENROUTER_API_KEY=
OPENROUTER_MODEL=
AI_TIMEOUT=60
AI_MAX_TOKENS=4096
```

- The file is created with mode 600 where the OS supports it.
- The key is never printed in full, never logged and never stored in SQLite.
- If an OS keyring is available, `OPENROUTER_API_KEY_REF` holds the reference and the
  plain key is not written to `.env`.
- `reconx ai disable` writes `AI_ENABLED=false` and keeps the rest of the file.
- Existing unrelated lines are preserved.

## Model selection

Run `reconx` for the first-run wizard, or `reconx ai select` later. RECONX reads
`GET https://openrouter.ai/api/v1/models` and excludes every model whose prompt or
completion price is not exactly zero. It also requires text input and output, structured
JSON support and chat use, and excludes embedding, reranking, image, audio, music and
video models. The `:free` suffix is not trusted.

`AI_MODEL_MODE` controls the behaviour:

- `auto` — rank the eligible free models and validate the best candidate; on failure try
  at most two more, save the first working model, and switch only between validated free
  models.
- `manual` — a pinned model id in `OPENROUTER_MODEL`.
- `router` — `OPENROUTER_MODEL=openrouter/free`; OpenRouter chooses per request, so the
  model can vary and scans are not reproducible. A pinned model is preferred.

Pricing is rechecked on every refresh, before a model change and before each scan
analysis. If zero pricing cannot be verified, the AI step stops with a warning; there is
no paid fallback. `reconx ai test` checks the model list, requires a zero prompt and
completion price, sends one small structured completion and reports only `set` or
`not set` for the key.

## Database URL

SQLite is the default. A different URL is accepted (for example PostgreSQL), but
Alembic migrations in this release were only executed against SQLite.
