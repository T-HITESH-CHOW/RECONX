# Security model

## Authorization

`reconx scan` and `reconx scans init` require an explicit confirmation or `--yes`. The confirmation and an
optional reference (for example a ticket id) are stored on the scan. RECONX does not
verify that you really have permission; that is your responsibility. The tool refuses to
pretend otherwise.

## Scope

`Scope` is the single authority on what may be touched or reported:

- exact hosts (`example.com` covers the apex and subdomains)
- wildcards (`*.example.com` covers subdomains only, never the apex)
- label globs (`api-*.example.com`)
- IP addresses and CIDR ranges
- exclusions, which always win

An empty include list allows nothing. Every one of these is refused unless the scope
itself contains private ranges:

- loopback, private, link-local, multicast, reserved and unspecified addresses
- carrier-grade NAT (`100.64.0.0/10`)
- documentation and benchmark ranges
- IPv6 loopback, unique-local and link-local

Checks happen:

1. before a tool runs (`adapter.validate` and `check_target` at `scans init`);
2. on every parsed asset before it is stored;
3. on the target of every AI proposal before execution;
4. on redirect-like results (final URLs from tools are validated as assets).

## DNS

`Scope.check_resolved` resolves the host and refuses the run if any address is unsafe.
This blocks simple rebinding tricks at the boundary.

Residual risk: external tools run their own resolution, so a hostile DNS server could
change an answer after our check. Mitigations: discovered IPs are re-checked, private
destinations are refused, and the scan is a single operator-controlled session. For
high-assurance work, pin the host's addresses in `/etc/hosts` or use a resolver you
control.

## Process execution

- One choke point: `core/runner.py`.
- `asyncio.create_subprocess_exec` with an argv list; `shell=True` never appears in the
  codebase (enforced by a test).
- New process group on POSIX; SIGTERM, five seconds, SIGKILL.
- Per-run timeout, byte cap, line cap.
- The recorded command is redacted; proxy credentials and header values never land in
  artifacts.
- No `eval`, no `exec`, no `os.system`, no `os.popen` (enforced by a test).

## Data handling

- Tool output is untrusted. It is parsed defensively; malformed lines are skipped.
- Large outputs live in files. The database stores path, SHA-256, size and MIME type.
- HTML reports escape every field.
- Logs pass through a redaction filter for key-shaped secrets, bearer tokens and
  `api_key`/`token`/`secret`/`password` values.

## Secrets

- Only in `.env` (mode 600 when supported) or the environment.
- Never in SQLite, never in reports, never in the TUI, never in full in any command
  output (`reconx ai status` shows only `set` or `not set`).
- Never committed: `.env` is in `.gitignore`.

## Approvals and audit

- `ffuf` and `nuclei` always need an approval row.
- Every AI proposal needs an approval row.
- Every retry needs an approval row and creates a new attempt.
- Approval decisions record time, actor and an optional note.
- Events are append-only with a per-scan sequence number.

## Explicit non-goals

RECONX does not implement exploitation, credential attacks, payload delivery, WAF
evasion, stealth, or scope bypass. The AI cannot run shell commands. There is no mode
that removes human approval for active tools.
