# Tool installation

RECONX detects tools by version banner and runs them as external programs. It does not
install binaries silently and never pipes a remote script into a shell.

Check current state:

```bash
reconx tools check
```

## Version requirements

Checked against official stable releases on 2026-12-14. The full matrix is in
[compatibility.md](compatibility.md).

| Tool | Latest stable | Minimum supported | Output mode used |
| --- | --- | --- | --- |
| subfinder | 2.17.0 | 2.6.0 | `-json` (JSONL) |
| dnsx | 1.3.1 | 1.2.0 | `-json` |
| httpx (ProjectDiscovery) | 1.13.1 | 1.6.0 | `-json` |
| waymore | 8.9 | 8.0 | URL file via `-oU` |
| katana | 1.9.0 | 1.1.0 | `-jsonl` |
| gowitness | 3.2.2 | 3.0.0 | `--write-jsonl` sidecar + screenshots |
| ffuf | 2.3.0 | 2.1.0 | `-of json` |
| nuclei | 3.11.1 | 3.0.0 | `-jsonl` |

A tool below the minimum is reported as unsupported and is not run. A tool between the
minimum and the latest stable is reported as outdated and records a warning. Only the
latest tested versions are claimed as verified. `reconx doctor` shows the installed and
latest stable versions plus an upgrade hint; it never upgrades anything during a scan.

waymore 8.9 has an upstream defect: `waymore --version` exits 0 without printing a
version. RECONX therefore reports `version detection failed` even when the package is
installed. Confirm it with `pip show waymore` or `pipx list`.

## Kali Linux

Most are packaged:

```bash
sudo apt update
sudo apt install subfinder dnsx httpx-toolkit katana nuclei ffuf gowitness
pip install waymore          # or: pipx install waymore
```

Kali names ProjectDiscovery httpx `httpx-toolkit` to avoid the Python package name. RECONX
tries both names. If detection still fails, set the path explicitly in
`config/tools.yaml`:

```yaml
tools:
  httpx:
    binary: /usr/bin/httpx-toolkit
```

Kali's `waymore` package can be older than the upstream release. `pip install waymore`
inside the virtual environment is usually the better choice.

## Ubuntu / Debian

The ProjectDiscovery tools are not in the default repositories. Use Go, or the official
release binaries.

```bash
sudo apt install golang-go chromium
go install -v github.com/projectdiscovery/subfinder/v2/cmd/subfinder@latest
go install -v github.com/projectdiscovery/dnsx/cmd/dnsx@latest
go install -v github.com/projectdiscovery/httpx/cmd/httpx@latest
go install github.com/projectdiscovery/katana/cmd/katana@latest
go install -v github.com/projectdiscovery/nuclei/v3/cmd/nuclei@latest
go install github.com/ffuf/ffuf/v2@latest
go install github.com/sensepost/gowitness@latest
pipx install waymore
```

Add Go's bin directory to `PATH`:

```bash
echo 'export PATH="$PATH:$(go env GOPATH)/bin"' >> ~/.bashrc
```

RECONX also looks in `~/go/bin` and `~/.local/bin` without a `PATH` change.

## macOS

```bash
brew install subfinder dnsx httpx katana nuclei ffuf
brew install --cask chromium
pipx install waymore
```

GoWitness: `go install github.com/sensepost/gowitness@latest`.

## Windows

Full tool support is easiest in WSL2. Native Windows works for the Python application,
but most tools are Linux-first. Install the tools inside WSL and run RECONX there.

## Requirements per tool

- **gowitness** needs Chrome or Chromium. Without it, screenshots fail; RECONX records a
  warning instead of a silent empty result.
- **katana** uses headless mode only if you enable it; the default adapter run is standard
  crawling with a 120 s per-target cap.
- **nuclei** downloads and updates templates on first use. From v3.11, custom
  `javascript:` templates must be signed or they are skipped.
- **waymore** works without API keys for Wayback, Common Crawl, AlienVault and basic
  URLScan. An optional `URLSCAN_API_KEY` improves results.
- **ffuf** needs a wordlist. Set `options.wordlist` in `config/tools.yaml`; without it the
  stage is skipped with a recorded reason.
- **subfinder** works without keys for free sources; some providers need
  `~/.config/subfinder/provider-config.yaml`.

## What RECONX does not do

- It does not run `go install`, `pip install`, `curl | bash` or `apt install` on your
  behalf.
- It does not edit your shell profile.
- It does not download tool binaries.

The setup wizard and `tools check` show the official command and repository for each
missing tool so you stay in control.
