# Command reference

All commands run as `python run.py <command>` or, after `pip install -e .`, as
`reconx <command>`. Add `--help` to any command to print its options.

## Commands

| Command | Action |
| --- | --- |
| `setup` | First-run wizard: optional AI setup, tool detection, binary paths, workspace, migrations. `--non-interactive` uses current settings. |
| `doctor` | Environment, package, workspace, database, tool, AI and TUI checks. |
| `demo` | Offline demonstration with fixture tools. `--workspace DIR` keeps the files. |
| `tui` | Open the terminal interface. |
| `dashboard` | Local browser dashboard. `--scan ID`, `--port N`, `--no-browser`. |

`python run.py` with no arguments opens the terminal interface when a TTY is attached.
With no TTY it prints the help. It never starts a scan by itself.

## Scans

```bash
reconx scan init <target> [--scope RULE]... [--scope-file PATH] [--exclude RULE]...
                          [--note TEXT] [--allow-private] [--no-dns-check] [--yes]
reconx scan run <target> [--yes] [--no-browser] [--allow-private]
reconx scan list
reconx scan start <scan-id> [--no-browser]
reconx scan status <scan-id>
reconx scan pause <scan-id>
reconx scan resume <scan-id>
reconx scan cancel <scan-id>
reconx scan retry <scan-id> <execution-id>
```

- `target` is a domain, URL, IP address or CIDR range.
- `scan init` asks you to type `yes` to confirm authorization unless `--yes` is given.
  The confirmation and the `--note` reference are stored with the scan.
- `--allow-private` is for labs only. Without it, private and reserved addresses are
  refused.
- `--no-dns-check` skips the DNS resolution check at creation time.
- `scan run` creates the scan and starts it in one step. `--yes` confirms authorization.
- `scan start` is safe to re-run: completed stages are skipped. It starts the local
  dashboard unless `--no-browser` is given; the dashboard failure never stops the scan.
- `scan pause` stops after the current tool finishes. `scan cancel` terminates the
  running process group.
- `scan retry` needs an approved retry request and always creates a new attempt.

Scope file syntax: one rule per line, `#` starts a comment, a leading `!` marks an
exclusion. See `examples/scope.txt`.

## Approvals

```bash
reconx approvals list <scan-id>
reconx approvals approve <approval-id>
reconx approvals reject <approval-id>
```

`ffuf` and `nuclei` are disabled by default and always need an approval. Enable them in
`config/tools.yaml` first; for `ffuf`, set `options.wordlist` as well. When a scan hits
an approval, it stops. Approve it and run `scan start` again. A failed tool creates a
pending retry approval.

## Graphs

```bash
reconx graph show <scan-id>              # execution graph
reconx graph show <scan-id> --surface    # attack-surface graph
reconx graph show <scan-id> --timeline   # event timeline
```

All three are built from database rows. There is no simulated progress.

## Reports

```bash
reconx report generate <scan-id> [--format md|html|both]
```

Files are written to `<workspace>/reports/<scan-id>-<target>-<timestamp>.md` and `.html`.
The command prints the exact paths. Reports use stored evidence only.

## Tools and AI

```bash
reconx tools list        # known tools, version, path, enabled state
reconx tools check       # availability plus install guidance

reconx ai status         # configuration, key masked
reconx ai test           # verifies the key and whether the model is listed
reconx ai enable
reconx ai disable
```

Tool detection uses the version banner, not the file name. Kali installs
ProjectDiscovery `httpx` as `httpx-toolkit`; RECONX detects both. If detection still
fails, set `binary:` in `config/tools.yaml` to the full path.

## Database, configuration and integrations

```bash
reconx db init           # create the schema (migrations)
reconx db status         # current revision and head
reconx config show       # resolved configuration, secrets hidden
reconx config path       # configuration file in use
reconx integrations status
reconx integrations export <scan-id>
```

## Global options

| Option | Effect |
| --- | --- |
| `--version`, `-V` | Print the version and exit. |
| `--config PATH` | Use a different YAML configuration file. |
| `--help` | Print help for the command. |

## Exit codes

| Code | Meaning |
| --- | --- |
| 0 | success |
| 1 | the operation ran and reported a failure (for example `doctor` found a `FAIL`) |
| 2 | usage, configuration, scope or database error |

## Terminal interface keys

Five tabs: Scans, Execution, Surface, Timeline, Approvals.

| Key | Action |
| --- | --- |
| `r` | refresh |
| `s` | start the selected scan |
| `p` / `u` / `x` | pause / resume / cancel |
| `a` / `d` | approve / reject the selected approval |
| `Enter` | select a row (scan or graph node) |
| `q` | quit |
