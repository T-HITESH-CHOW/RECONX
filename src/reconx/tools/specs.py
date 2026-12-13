"""Declarative tool specifications.

Capability facts live here so the doctor, setup wizard and runner agree.
Only tools RECONX actually implements are listed.
"""

from __future__ import annotations

from reconx.core.runner import ToolSpec

SUBFINDER = ToolSpec(
    name="subfinder",
    binaries=("subfinder",),
    version_args=("-version",),
    min_major=2,
    description="Passive subdomain enumeration",
    install_url="https://github.com/projectdiscovery/subfinder",
    install_hint=(
        "Kali/Ubuntu: sudo apt install subfinder  |  "
        "Go: go install -v github.com/projectdiscovery/subfinder/v2/cmd/subfinder@latest"
    ),
)

DNSX = ToolSpec(
    name="dnsx",
    binaries=("dnsx",),
    version_args=("-version",),
    min_major=1,
    description="DNS resolution and record collection",
    install_url="https://github.com/projectdiscovery/dnsx",
    install_hint=(
        "Kali/Ubuntu: sudo apt install dnsx  |  "
        "Go: go install -v github.com/projectdiscovery/dnsx/cmd/dnsx@latest"
    ),
)

HTTPX = ToolSpec(
    name="httpx",
    # Kali ships ProjectDiscovery httpx as "httpx-toolkit" to avoid the Python package clash.
    # Keep "httpx" first so a local PATH override wins; the version probe rejects a
    # binary that does not answer with a ProjectDiscovery version string.
    binaries=("httpx", "httpx-toolkit"),
    version_args=("-version",),
    min_major=1,
    description="Live host and HTTP service probing",
    install_url="https://github.com/projectdiscovery/httpx",
    install_hint=(
        "Kali: sudo apt install httpx-toolkit  |  "
        "Go: go install -v github.com/projectdiscovery/httpx/cmd/httpx@latest"
    ),
)

WAYMORE = ToolSpec(
    name="waymore",
    binaries=("waymore",),
    version_args=("--version",),
    version_optional=True,
    description="Historical URL discovery from web archives",
    install_url="https://github.com/xnl-h4ck3r/waymore",
    install_hint="pip install waymore   or   sudo apt install waymore",
)

KATANA = ToolSpec(
    name="katana",
    binaries=("katana",),
    version_args=("-version",),
    min_major=1,
    description="Web crawling and endpoint discovery",
    install_url="https://github.com/projectdiscovery/katana",
    install_hint=(
        "Kali/Ubuntu: sudo apt install katana  |  "
        "Go: go install github.com/projectdiscovery/katana/cmd/katana@latest"
    ),
)

GOWITNESS = ToolSpec(
    name="gowitness",
    binaries=("gowitness",),
    version_args=("version",),
    min_major=3,
    description="Website screenshots (make sure Chrome or Chromium is installed)",
    install_url="https://github.com/sensepost/gowitness",
    install_hint=(
        "Kali: sudo apt install gowitness  |  Go: go install github.com/sensepost/gowitness@latest"
    ),
)

FFUF = ToolSpec(
    name="ffuf",
    binaries=("ffuf",),
    version_args=("-V",),
    min_major=2,
    requires_approval=True,
    description="Content and path discovery (active, needs a wordlist)",
    install_url="https://github.com/ffuf/ffuf",
    install_hint="Kali/Ubuntu: sudo apt install ffuf  |  Go: go install github.com/ffuf/ffuf/v2@latest",
)

NUCLEI = ToolSpec(
    name="nuclei",
    binaries=("nuclei",),
    version_args=("-version",),
    min_major=3,
    requires_approval=True,
    description="Template-based vulnerability checks (active)",
    install_url="https://github.com/projectdiscovery/nuclei",
    install_hint=(
        "Kali/Ubuntu: sudo apt install nuclei  |  "
        "Go: go install -v github.com/projectdiscovery/nuclei/v3/cmd/nuclei@latest"
    ),
)

RECON_SPECS = (SUBFINDER, DNSX, HTTPX, WAYMORE, KATANA, GOWITNESS)
ASSESSMENT_SPECS = (FFUF, NUCLEI)
ALL_SPECS = RECON_SPECS + ASSESSMENT_SPECS
