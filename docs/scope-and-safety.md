# Scope and safety

RECONX sends real traffic to real systems. Use it only on systems you own or have
written permission to test. RECONX does not verify that you have permission; it records
your confirmation so the decision is visible in the scan history.

This guide is for operators. Technical controls and residual risk are described in
[security-model.md](security-model.md).

## Authorization confirmation

`reconx scan <target>` and `reconx scans init <target>` ask you to type `yes` before a
scan is created. You can add a reference with `--note`, for example a ticket or program
id:

```bash
reconx scan example.com --note "PROGRAM-1234"
```

`--yes` skips only that interactive confirmation. It never skips scope validation,
private-address checks, DNS checks or approval requirements. Without a terminal, the
command requires `--yes`; it does not silently assume approval.

## Scope rules

The scope engine decides what may be touched or stored.

- Exact host: `example.com` covers the apex and subdomains.
- Wildcard: `*.example.com` covers subdomains only, never the apex.
- Label glob: `api-*.example.com`.
- IP address: `203.0.113.10`.
- CIDR range: `203.0.113.0/24`.
- Exclusion: `--exclude admin.example.com` or a leading `!` in a scope file.
- Exclusions always win. An empty include list allows nothing.

Example:

```bash
reconx scan example.com --exclude admin.example.com --exclude '*.internal.example.com'
```

Scope files use one rule per line, `#` for comments and `!` for exclusions; see
`examples/scope.txt`.

## Private and reserved addresses

Loopback, private, link-local, multicast, reserved, unspecified, carrier-grade NAT
(`100.64.0.0/10`), documentation and benchmark ranges, and IPv6 loopback, unique-local
and link-local addresses are refused unless `--allow-private` is set.

Use `--allow-private` only for a local lab:

```bash
reconx scan http://127.0.0.1:8000 --allow-private --yes --no-browser
```

## Where checks apply

1. Before the scan row is created: target, include/exclude rules and private-address
   checks.
2. Before a tool runs: target validation against the stored scope.
3. On every parsed asset before it is stored, including final URLs returned by tools.
4. On resolved DNS addresses; an unsafe address stops the run.
5. On every AI proposal target before execution. Model-supplied targets, wordlists and
   URLs cannot widen the scope.

Residual risk: external tools do their own DNS resolution, so a hostile DNS server could
change an answer after the check. For high-assurance work, pin host addresses in
`/etc/hosts` or use a resolver you control.

## Process execution and limits

- `core/runner.py` is the only place that starts a process. It uses an argument list and
  never a shell.
- Each run has a timeout, byte cap and line cap. Large output goes to files with a
  SHA-256 digest in the database.
- A cancel terminates the process group (SIGTERM, then SIGKILL after five seconds).
- Configurable limits and defaults are in [configuration.md](configuration.md), including
  `execution.default_timeout`, `execution.max_output_bytes`,
  `execution.max_output_lines` and `rate_limit.requests_per_second`.
- Pause takes effect after the current tool finishes.

## Approvals

- `ffuf` and `nuclei` are off by default and always need an approval row.
- Every AI proposal needs an approval row, even passive ones.
- Every retry needs an approval row and creates a new attempt.
- Approval decisions record the time, actor and optional note.

Review and decide with `reconx approvals list`, `reconx approvals approve <id>` and
`reconx approvals reject <id>`, or in the TUI and dashboard.

## Secrets and local data

- The OpenRouter key lives only in the OS keyring or in `.env` (mode `0600`) or the
  environment. It is never written to SQLite, reports, logs, the TUI or the dashboard.
- `.env` is excluded from Git. The CI security guard rejects common secret patterns and
  unsafe shell calls.
- Scans, evidence, artifacts, screenshots and reports stay in the workspace
  (`~/.local/share/reconx` by default on Linux) or under `RECONX_WORKSPACE`.
- The dashboard binds to `127.0.0.1` only and requires a per-process token for state
  changes. Any local user can still reach the port; close the process when you are done.

## Non-goals

RECONX has no exploitation, credential attacks, payload delivery, WAF evasion, stealth or
scope bypass. The AI cannot run shell commands. There is no mode that removes human
approval for active tools.
