# Database schema

SQLite by default, SQLAlchemy 2.0 models, Alembic migrations.

```
scans
  id, target, target_type, status, scope_json, options_json,
  authorization_note, created_at, started_at, finished_at

assets
  id, scan_id, kind, value, data_json, source, first_seen, last_seen
  UNIQUE(scan_id, kind, value)

endpoints
  id, scan_id, asset_id, url, method, status_code, content_type,
  fingerprint, source, data_json, first_seen
  UNIQUE(scan_id, fingerprint)

asset_relations
  id, scan_id, src_id, dst_id, relation, created_at
  UNIQUE(scan_id, src_id, dst_id, relation)

executions
  id, scan_id, adapter, stage, target, status, command_json,
  metrics_json, error, created_at, started_at, finished_at

execution_attempts
  id, execution_id, attempt_no, status, started_at, finished_at,
  timeout_s, exit_code, stdout_path, stderr_path, command_path,
  output_bytes, output_lines, truncated, error
  UNIQUE(execution_id, attempt_no)

execution_events
  id, scan_id, execution_id, attempt_id, seq, ts, type, payload_json
  UNIQUE(scan_id, seq)

workflow_nodes
  id, scan_id, execution_id, kind, label, status, depends_on_json,
  created_at, updated_at

workflow_edges
  id, scan_id, src, dst
  UNIQUE(scan_id, src, dst)

approvals
  id, scan_id, kind, title, proposal_json, status,
  requested_at, decided_at, decided_by, note

findings
  id, scan_id, source, fingerprint, severity, title, target, status,
  evidence_json, created_at, updated_at
  UNIQUE(scan_id, fingerprint)

artifacts
  id, scan_id, execution_id, kind, path, sha256, bytes, mime, created_at
```

## Rules

- **Retry = new attempt.** `execution_attempts` is append-only. A retry inserts
  `attempt_no + 1`; nothing is updated or deleted.
- **Findings start as `observed`.** `suspected`, `confirmed`, `false_positive` and
  `accepted_risk` are operator decisions. No code path sets `confirmed` automatically.
- **Artifacts are files.** The row holds the path, SHA-256, size and MIME type. The
  content is never in the database.
- **Events are ordered.** `seq` is monotonic per scan and unique.
- **Graph is derived.** `workflow_nodes` and `workflow_edges` are enough to rebuild the
  execution graph; the TUI and CLI always rebuild from rows.

## Status values

| Column | Values |
| --- | --- |
| `scans.status` | `initialized`, `running`, `paused`, `awaiting_approval`, `completed`, `failed`, `cancelled` |
| `executions.status` | `pending`, `running`, `completed`, `failed`, `timed_out`, `skipped`, `cancelled`, `awaiting_approval` |
| `execution_attempts.status` | `running`, `completed`, `failed`, `timed_out`, `cancelled` |
| `approvals.status` | `pending`, `approved`, `rejected`, `modified` |
| `findings.status` | `observed`, `suspected`, `confirmed`, `false_positive`, `accepted_risk` |

## Migrations

```bash
reconx db init                  # upgrade to head (keeps data)
reconx db status                # current revision and head
alembic upgrade head            # same, from the repo root
alembic revision --autogenerate -m "change"
```

SQLite runs with `foreign_keys=ON`, `journal_mode=WAL`, `busy_timeout=30000` and
`synchronous=NORMAL`. Keep one writer process per database.

## Portable types

Timestamps are naive UTC `DateTime`, text is `String`/`Text`, JSON is stored as text.
This is portable to PostgreSQL, but only SQLite was executed in this release.
