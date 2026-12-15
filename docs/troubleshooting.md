# Troubleshooting

Start with `python run.py doctor`. It prints the failing component and a fix hint.
Records are `PASS`, `WARNING`, `FAIL` or `OPTIONAL`, and the command exits non-zero only
on a real failure of a required component (for example Python, dependencies, workspace,
database, tool config or TUI). External tools are optional: a missing, outdated,
unsupported or unreadable tool is a warning. `doctor` is read-only: it never creates,
migrates or changes the database.

| Symptom | Action |
| --- | --- |
| `doctor` shows `database` as `WARNING` on a fresh install | Normal. No database exists yet and none was created. Run `reconx db init` or `reconx setup`. |
| `doctor` shows `database` as `FAIL` | The file is corrupted, unreadable, or a directory sits in its place. Move the file aside, then run `reconx db init`. |
| `doctor` says the schema is behind the head | Run `reconx db init`; it applies the pending migrations and keeps existing rows. |
| A required Python package is missing | Activate the virtual environment, then `pip install -r requirements.txt`. |
| A tool is missing | `reconx tools check` prints the official install command for each tool. |
| `httpx` not detected on Kali | Install `httpx-toolkit`, or set `binary: /usr/bin/httpx-toolkit` in `config/tools.yaml`. |
| gowitness screenshots are empty | Install Chrome or Chromium. gowitness needs it. |
| `database is locked` | Run one writer at a time. WAL mode and a busy timeout are already set. |
| A scan waits and does nothing | It is waiting for an approval: `reconx approvals list <scan-id>`. |
| `ffuf` or `nuclei` does not run | Both are disabled by default. Enable them in `config/tools.yaml`, and set a wordlist for `ffuf`. |
| AI is enabled but skipped | `reconx ai status`, then check the key, the model id and `pip install -r requirements-ai.txt`. |
| `reconx: command not found` | Use `python run.py`, or run `pip install -e .` inside the active virtual environment. |
| The TUI does not start | Use a real terminal. `doctor` reports TUI availability. |
| Scope error on a lab address | Add `--allow-private` for a lab target only. |
| A parser fails after a tool update | Check the detected version with `reconx tools list`; the output format may have changed. |
| Want to test without a target | `python run.py demo`. It uses fixture tools and synthetic data. |

## Collecting information for a bug report

Send:

```bash
python run.py --version
python run.py doctor
reconx tools list
```

Add the exact command and the error text, plus your OS and Python version. Do not send
`.env`, API keys or real target data.
