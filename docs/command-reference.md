# Command reference

All commands run as `python run.py <command>` or, after `pip install -e .`, as
`reconx <command>`. Add `--help` to any command to print its options.

## Commands

| Command | Action |
| --- | --- |
| `scan <target>` | Validate, create, run and report one assessment. Opens the dashboard. `--yes`, `--no-browser`, `--allow-private`, `--exclude`, `--note`. |
| `history` | Recent scans by target and date, newest first. `--limit N`, `--ids` for internal ids. |
| `report [scan-id]` | Write reports, default the latest completed scan. `--format md\|html\|json\|both\|all`. |
| `stop [scan-id]` | Stop the current scan. If several are active it asks by target and date. `--all` stops every active scan. |
| `setup` | Setup wizard: optional AI setup (free model discovery), tool detection, binary paths, workspace, migrations. `--non-interactive` uses current settings. |
| `doctor` | Environment, package, workspace, database, browser, tool compatibility, AI and TUI checks. Shows installed and latest stable versions with upgrade hints. |
| `demo` | Offline demonstration with fixture tools. `--workspace DIR` keeps the files. |
| `tui` | Open the terminal interface. |
| `dashboard` | Local browser dashboard, current scan by default. `--scan ID`, `--port N`, `--no-browser`. |

`python run.py` with no arguments opens the first-run wizard when setup is incomplete,
then opens the terminal interface. Later launches go straight to the TUI. With no TTY it
prints the help. It never starts a scan by itself.

## The primary workflow

```bash
reconx scan <target> [--yes] [--no-browser] [--allow-private] [--exclude RULE]... [--note TEXT]
reconx history [--limit N] [--ids]
reconx report [--format md|html|json|both|all]
reconx stop [--all]
reconx
reconx dashboard
```

Scan ids remain internal. The current scan is the newest active scan, or the newest
scan. The TUI, dashboard, `report` and `stop` use it automatically. Use `--ids` or the
advanced scan commands only for debugging.

`reconx scan` does all of this in one command:

1. Checks the target and the scope, and asks for authorization unless `--yes` is given.
2. Creates the scan and starts the orchestration engine.
3. Starts the local dashboard (or reuses one that serves the same database) and opens
   the browser.
4. Runs every enabled recon stage and streams real events into the dashboard.
5. Runs the AI operator when it is enabled and configured.
6. Writes Markdown, HTML and JSON reports and prints the final assessment summary.

A missing tool, a timeout or a failed stage is reported and does not stop the other
stages. Active tools still wait for approval and the scan ends as
`awaiting_approval` until you decide.

## Scan management (advanced)

```bash
reconx scans init <target> [--scope RULE]... [--scope-file PATH] [--exclude RULE]...
                         [--note TEXT] [--allow-private] [--no-dns-check] [--yes]
reconx scans list
reconx scans start <scan-id> [--no-browser]
reconx scans status <scan-id>
reconx scans pause <scan-id>
reconx scans resume <scan-id>
reconx scans cancel <scan-id>
reconx scans retry <scan-id> <execution-id>
```

- `target` is a domain, URL, IP address or CIDR range.
- `scans init` asks you to type `yes` to confirm authorization unless `--yes` is given.
  The confirmation and the `--note` reference are stored with the scan.
- `--allow-private` is for labs only. Without it, private and reserved addresses are
  refused.
- `--no-dns-check` skips the DNS resolution check at creation time.
- `scans start` is safe to re-run: completed stages are skipped. It starts the local
  dashboard unless `--no-browser` is given; a dashboard failure never stops the scan.
- `scans pause` stops after the current tool finishes. `scans cancel` terminates the
  running process group.
- `scans retry` needs an approved retry request and always creates a new attempt.

Scope file syntax: one rule per line, `#` starts a comment, a leading `!` marks an
exclusion. See `examples/scope.txt`.

## Approvals

```bash
reconx approvals list [scan-id]
reconx approvals approve <approval-id>
reconx approvals reject <approval-id>
```

`ffuf` and `nuclei` are disabled by default and always need an approval. Enable them in
`config/tools.yaml` first; for `ffuf`, set `options.wordlist` as well. When a scan hits
an approval, the scan ends as `awaiting_approval`. Approve it and run
`reconx scans start <scan-id>` again. A failed tool creates a pending retry approval.

## Graphs

```bash
reconx graph show <scan-id>              # execution graph
reconx graph show <scan-id> --surface    # attack-surface graph
reconx graph show <scan-id> --timeline   # event timeline
```

All three are built from database rows. There is no simulated progress.

## Reports

```bash
reconx report [scan-id] [--format md|html|json|both|all]
reconx reports generate <scan-id> [--format md|html|json|both|all]
```

Files are written to `<workspace>/reports/<scan-id>-<target>-<timestamp>.md`, `.html` and
`.json`, and registered as evidence. `all` (the default) writes every format. The command
prints the exact paths. Reports use stored rows only and include a coverage section that
names every stage that did not complete.

## Tools and AI

```bash
reconx tools list        # known tools, version, latest stable, path, compatibility, enabled state
reconx tools check       # installed/latest versions, compatibility and install guidance

reconx ai status         # mode, model and key state; the key is only shown as set or not set
reconx ai models [--limit N]  # live eligible free models, prices, capabilities and ranking
reconx ai refresh             # re-read the catalogue without changing the model
reconx ai select              # interactive: automatic, manual or router; tests before saving
reconx ai mode auto|manual|router
reconx ai test [--model ID]  # pricing, availability, auth and structured JSON
reconx ai analyze <id>   # one real analysis of stored evidence; executes nothing
reconx ai setup          # re-run the AI part of the wizard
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

Nine sections: `1` Overview, `2` Pipeline, `3` Surface, `4` Results, `5` History,
`6` Approvals, `7` Activity, `8` Reports, `9` Settings. See [tui-guide.md](tui-guide.md).

| Key | Action |
| --- | --- |
| `1`–`9` | open a section |
| `r` | refresh from the database |
| `s` | start the selected scan |
| `p` / `u` / `x` | pause / resume / cancel |
| `a` / `d` | approve / reject the selected approval |
| `o` | open the selected report |
| `q` | quit |

Use the arrow keys to move the cursor in a table or tree.
