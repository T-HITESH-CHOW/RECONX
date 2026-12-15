# Contributing to RECONX

## Setup

```bash
git clone https://github.com/T-HITESH-CHOW/RECONX.git
cd RECONX
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
pip install -e .
python run.py doctor
```

## Before you send a change

```bash
ruff check .
ruff format --check .
pytest -q
python tools/ci_security.py
```

All four must pass. The suite runs without network access, without real security tools
and without paid API calls. If your change needs a new external behaviour, add a fake
binary or a saved fixture; do not add a test that depends on the internet.

## Rules that are not negotiable

1. No `shell=True`, `os.system`, `os.popen`, `eval` or `exec` in `src/`. A test enforces
   this.
2. Adapters never skip scope validation.
3. Active tools stay behind an approval row.
4. The AI never receives an execution path; proposals are validated data.
5. A retry must create a new attempt. Never update or delete a failed attempt.
6. Never place a secret in the database, a report or a log line.
7. Do not claim a tool integration works until its parser is tested with real-shaped
   output and documented as such.

## Adding a tool adapter

1. Add a `ToolSpec` in `src/reconx/tools/specs.py` with binaries, version args and minimum
   major version.
2. Create `src/reconx/tools/<name>.py` subclassing `ToolAdapter`:
   - `build_argv(ctx)` returns an argv list; `argv[0]` is the binary name.
   - `parse(ctx, outcome)` returns `ParseResult` and must tolerate partial output.
3. Register it in `src/reconx/tools/registry.py`.
4. Add the stage name to `RECON_CHAIN` or the assessment tuple in the orchestrator.
5. Add parser tests with saved output, and a fake-binary emission in
   `tests/fixtures/fake_tool.py`.
6. Add the tool to `config/tools.yaml`, the README table and `docs/tool-installation.md`.
7. Update `docs/PROJECT_STATUS.md`.

## Adding a database column or table

1. Change `src/reconx/database/models.py`.
2. Add repository helpers with explicit arguments.
3. Generate a migration: `alembic revision --autogenerate -m "..."` and review it.
4. Add a test that the migration applies to a fresh database.
5. Update `docs/database-schema.md`.

## Code style

- Python 3.12+ syntax, type hints on public functions.
- Line length 100, Ruff defaults plus `E,F,W,I,UP,B`.
- Small modules with one responsibility; no god modules.
- Comments explain *why*, not *what*.

## Documentation

If behaviour changes, update the README, the relevant `docs/` page and
`docs/PROJECT_STATUS.md` in the same change.

## Licence

By contributing you agree your work is licensed under the MIT licence.
