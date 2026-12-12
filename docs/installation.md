# Installation

## Linux (Kali, Ubuntu, Debian)

```bash
git clone https://github.com/T-HITESH-CHOW/RECONX.git
cd RECONX

python3 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt

python run.py setup
python run.py doctor
python run.py
```

Kali ships Python without `venv` by default on some images. If `python3 -m venv` fails:

```bash
sudo apt install python3-venv
```

## macOS

```bash
brew install python@3.12
git clone https://github.com/T-HITESH-CHOW/RECONX.git
cd RECONX
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python run.py setup
```

## Windows (PowerShell)

```powershell
git clone https://github.com/T-HITESH-CHOW/RECONX.git
cd RECONX
py -3.12 -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python run.py setup
python run.py doctor
```

Notes for Windows:

- The default data directory is `%APPDATA%\reconx`.
- Process-group termination uses `CREATE_NEW_PROCESS_GROUP`. A child that ignores
  termination may survive; this is a documented limitation.
- Most security tools are distributed for Linux. Use WSL2 for full tool support.
- If PowerShell blocks activation: `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`.

## Optional components

```bash
pip install -r requirements-ai.txt    # AI operator (LangGraph + OpenAI SDK)
pip install -r requirements-dev.txt   # tests, ruff, respx
pip install -e .                      # `reconx` command instead of `python run.py`
```

## Verify

```bash
python run.py --version
python run.py doctor
python run.py config show
python run.py db status
```

`doctor` exits non-zero only when a required check fails. Missing optional tools are
warnings.

## Upgrade

```bash
git pull
source .venv/bin/activate
pip install -r requirements.txt
python run.py db init     # applies new migrations, keeps your data
```

`db init` never deletes an existing database. Migrations are additive; check
`CHANGELOG.md` before upgrading across schema versions.

## Uninstall

Remove the virtual environment and, if you want, the data directory:

```bash
deactivate
rm -rf .venv
rm -rf ~/.local/share/reconx     # Linux; deletes scans, evidence and reports
```

RECONX writes nothing outside the project directory, the workspace and `.env`.
