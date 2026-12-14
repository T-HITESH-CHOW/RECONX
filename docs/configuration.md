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
OPENROUTER_API_KEY=
OPENROUTER_MODEL=nvidia/nemotron-3-ultra-550b-a55b:free
AI_TIMEOUT=60
AI_MAX_TOKENS=4096
```

- The file is created with mode 600 where the OS supports it.
- The key is never printed in full, never logged and never stored in SQLite.
- `reconx ai disable` writes `AI_ENABLED=false` and nothing else.
- Existing unrelated lines are preserved.

## config/models.yaml

Documentation for choosing a model. The default is the free model
`nvidia/nemotron-3-ultra-550b-a55b:free`. Set `OPENROUTER_MODEL` to any free model id
you have access to, then run `reconx ai test`. The test checks the model list, requires a
zero price for the configured model and sends one small real completion. It fails when
the key is rejected, the model is not listed or the price is not zero. RECONX never falls
back to a paid model and does not change the model automatically.

## Database URL

SQLite is the default. A different URL is accepted (for example PostgreSQL), but
Alembic migrations in this release were only executed against SQLite.
