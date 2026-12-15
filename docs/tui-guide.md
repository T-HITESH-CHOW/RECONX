# TUI guide

The terminal interface (TUI) is the default screen. It reads the same SQLite database as
the CLI and the dashboard. Every value comes from stored rows; there are no simulated
metrics or fake progress.

## Launch

```bash
reconx          # first run: setup wizard, then the TUI; later runs: TUI directly
reconx tui      # open the TUI without the first-run check
```

On first launch, the welcome wizard runs before the TUI. After it finishes, or on every
later launch, the TUI opens and shows the newest active scan, or the newest scan. If no
scan exists yet, the sections show empty states that tell you to run `reconx scan
<target>`.

## Sections

| Key | Section | Shows |
| --- | --- | --- |
| `1` | Overview | Stored counts, current scan status, elapsed time, active operation and AI state |
| `2` | Pipeline | Stage table from stored workflow nodes with tool, status, attempts, duration and results; an inspector shows real command arguments, exits and bounded output when the terminal is wide enough |
| `3` | Surface | Attack-surface tree built from stored assets, relations, endpoints and findings; selecting a node shows its stored fields |
| `4` | Results | Findings and assets with severity, target, source and evidence |
| `5` | History | Scans by target, status and date; select one to open it |
| `6` | Approvals | Pending and decided approvals with reason, target, scope, impact and evidence; approve or reject here |
| `7` | Activity | Stored event stream, newest first |
| `8` | Reports | Generated Markdown, HTML and JSON reports for the current scan |
| `9` | Settings | Read-only scan state, AI state and internal identifiers |

The execution pipeline and the attack-surface graph are separate views. The pipeline
shows what ran and in what order; the surface shows stored relationships.

## Keys

| Key | Action |
| --- | --- |
| `1`–`9` | Open a section |
| Arrow keys | Move the cursor in a table or tree |
| `r` | Refresh from the database |
| `s` | Start the selected scan |
| `p` | Pause the scan after the current tool finishes |
| `u` | Resume a paused or approval-waiting scan |
| `x` | Cancel the scan and terminate the running tool |
| `a` | Approve the selected approval |
| `d` | Reject the selected approval |
| `o` | Open the selected report |
| `q` | Quit |

Controls write the same scan status values and events as the CLI. A CLI process and the
TUI can control the same scan through the database.

## Layout

- The header shows target, status, elapsed time and the active operation.
- The navigation row shows all nine sections and wraps on narrow terminals.
- The bottom line shows context shortcuts.
- The layout is tested at 80×24, 100×30, 120×40 and 160×50.
- Tool names use a fixed column width. The pipeline inspector hides below 110 columns so
  the stage table stays readable.
- Backgrounds are opaque and set in CSS.

## Empty and error states

- No scans yet: sections show a short message with the next command.
- No approvals: the Approvals section says there are none.
- No reports yet: the Reports section says to run `reconx report`.
- A failed or skipped stage appears with its real status and stored error, not as a
  success.
- Tool output shown in the inspector is redacted and capped.

If the TUI does not start, use a real terminal, not a pipe. `reconx doctor` reports
whether Textual is available. See [troubleshooting.md](troubleshooting.md).
