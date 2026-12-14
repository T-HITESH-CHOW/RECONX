"""Central tool compatibility registry.

Latest stable versions were read from the official release pages on
2026-12-14. Only the versions recorded in ``tested_versions`` have live
integration evidence. Older versions inside the minimum policy are reported as
outdated, not as fully verified.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import StrEnum

_CHANGELOG_DATE = "2026-12-14"


class CompatibilityStatus(StrEnum):
    COMPATIBLE = "compatible"
    COMPATIBLE_WARNING = "compatible_with_warning"
    OUTDATED = "outdated"
    UNSUPPORTED = "unsupported"
    MISSING = "missing"
    DETECTION_FAILED = "version_detection_failed"


@dataclass(frozen=True)
class ToolCompatibility:
    name: str
    latest_stable: str
    minimum_supported: str
    latest_verified: str
    tested_versions: tuple[str, ...]
    capabilities: tuple[str, ...]
    flags: tuple[str, ...]
    output_format: str
    source: str
    checked_at: str = _CHANGELOG_DATE
    notes: str = ""


@dataclass(frozen=True)
class Evaluation:
    status: CompatibilityStatus
    detail: str
    upgrade: str = ""

    @property
    def usable(self) -> bool:
        return self.status not in {
            CompatibilityStatus.UNSUPPORTED,
            CompatibilityStatus.MISSING,
        }


def version_tuple(value: str | None) -> tuple[int, int, int] | None:
    if not value:
        return None
    match = re.search(r"(\d+)\.(\d+)(?:\.(\d+))?", value)
    if not match:
        return None
    return (
        int(match.group(1)),
        int(match.group(2)),
        int(match.group(3) or 0),
    )


def _is_prerelease(value: str) -> bool:
    lowered = value.lower()
    return any(marker in lowered for marker in ("alpha", "beta", "rc", "dev", "nightly"))


def evaluate(
    compatibility: ToolCompatibility,
    *,
    available: bool,
    version: str | None,
    version_optional: bool = False,
) -> Evaluation:
    if not available:
        return Evaluation(
            CompatibilityStatus.MISSING,
            "not installed",
            f"Install {compatibility.name}: {compatibility.source}",
        )
    installed = version_tuple(version)
    minimum = version_tuple(compatibility.minimum_supported)
    latest = version_tuple(compatibility.latest_stable)
    if installed is None:
        return Evaluation(
            CompatibilityStatus.DETECTION_FAILED,
            "installed but no version string was detected"
            + ("; this tool does not print its version" if version_optional else ""),
            "Check that the binary answers the documented version flag",
        )
    if version and _is_prerelease(version):
        return Evaluation(
            CompatibilityStatus.COMPATIBLE_WARNING,
            f"pre-release {version}; stable releases only are supported",
            f"Install stable {compatibility.latest_stable}",
        )
    if minimum is not None and installed < minimum:
        return Evaluation(
            CompatibilityStatus.UNSUPPORTED,
            f"{version} is older than minimum {compatibility.minimum_supported}",
            f"Upgrade to {compatibility.latest_stable}",
        )
    if version and version not in compatibility.tested_versions:
        if latest is not None and installed < latest:
            return Evaluation(
                CompatibilityStatus.OUTDATED,
                f"{version} is older than latest stable {compatibility.latest_stable}",
                f"Upgrade to {compatibility.latest_stable}",
            )
        return Evaluation(
            CompatibilityStatus.COMPATIBLE_WARNING,
            f"{version} is newer than the verified registry version",
            "Run the local-lab integration checks before relying on it",
        )
    return Evaluation(
        CompatibilityStatus.COMPATIBLE,
        f"{version} matches the verified stable release",
    )


TOOL_COMPATIBILITY: dict[str, ToolCompatibility] = {
    "subfinder": ToolCompatibility(
        name="subfinder",
        latest_stable="2.17.0",
        minimum_supported="2.6.0",
        latest_verified="2.17.0",
        tested_versions=("2.17.0",),
        capabilities=("passive_subdomains", "jsonl", "silent"),
        flags=("-d", "-json", "-silent", "-nc", "-duc"),
        output_format="JSON lines",
        source="https://github.com/projectdiscovery/subfinder/releases/tag/v2.17.0",
    ),
    "dnsx": ToolCompatibility(
        name="dnsx",
        latest_stable="1.3.1",
        minimum_supported="1.2.0",
        latest_verified="1.3.1",
        tested_versions=("1.3.1",),
        capabilities=("dns_records", "jsonl", "input_list"),
        flags=(
            "-l",
            "-d",
            "-json",
            "-silent",
            "-a",
            "-aaaa",
            "-cname",
            "-mx",
            "-ns",
            "-txt",
            "-resp",
            "-duc",
            "-nc",
        ),
        output_format="JSON lines",
        source="https://github.com/projectdiscovery/dnsx/releases/tag/v1.3.1",
    ),
    "httpx": ToolCompatibility(
        name="httpx",
        latest_stable="1.13.1",
        minimum_supported="1.6.0",
        latest_verified="1.13.1",
        tested_versions=("1.13.1",),
        capabilities=("http_probe", "jsonl", "input_list", "technologies"),
        flags=(
            "-l",
            "-json",
            "-silent",
            "-sc",
            "-title",
            "-td",
            "-location",
            "-no-color",
            "-timeout",
            "-retries",
        ),
        output_format="JSON lines",
        source="https://github.com/projectdiscovery/httpx/releases/tag/v1.13.1",
        notes="Use the ProjectDiscovery binary, not the Python httpx package.",
    ),
    "waymore": ToolCompatibility(
        name="waymore",
        latest_stable="8.9",
        minimum_supported="8.0",
        latest_verified="8.9",
        tested_versions=(),
        capabilities=("archive_urls", "url_output"),
        flags=("-i", "-mode", "U", "-oU"),
        output_format="URL list file",
        source="https://github.com/xnl-h4ck3r/waymore/releases/tag/v8.9",
        notes="The 8.9 binary exits 0 for --version but prints no version. Live archive execution is not verified.",
    ),
    "katana": ToolCompatibility(
        name="katana",
        latest_stable="1.9.0",
        minimum_supported="1.1.0",
        latest_verified="1.9.0",
        tested_versions=("1.9.0",),
        capabilities=("crawl", "jsonl", "input_list", "javascript_crawl"),
        flags=("-list", "-jsonl", "-silent", "-no-color", "-d", "-jc", "-ct"),
        output_format="JSON lines",
        source="https://github.com/projectdiscovery/katana/releases/tag/v1.9.0",
    ),
    "gowitness": ToolCompatibility(
        name="gowitness",
        latest_stable="3.2.2",
        minimum_supported="3.0.0",
        latest_verified="3.2.2",
        tested_versions=("3.2.2",),
        capabilities=("screenshots", "jsonl_sidecar", "chrome_path"),
        flags=(
            "scan",
            "file",
            "-f",
            "-s",
            "--write-jsonl",
            "--write-jsonl-file",
            "-q",
            "--no-log-color",
            "--chrome-path",
        ),
        output_format="JSONL sidecar and image files",
        source="https://github.com/sensepost/gowitness/releases/tag/3.2.2",
        notes="Requires a Chrome or Chromium binary.",
    ),
    "ffuf": ToolCompatibility(
        name="ffuf",
        latest_stable="2.3.0",
        minimum_supported="2.1.0",
        latest_verified="2.3.0",
        tested_versions=("2.3.0",),
        capabilities=("content_discovery", "json_output", "wordlist"),
        flags=("-u", "-w", "-mc", "-of", "json", "-o", "-s"),
        output_format="JSON result file",
        source="https://github.com/ffuf/ffuf/releases/tag/v2.3.0",
        notes="Active tool; approval and a configured wordlist are required.",
    ),
    "nuclei": ToolCompatibility(
        name="nuclei",
        latest_stable="3.11.1",
        minimum_supported="3.0.0",
        latest_verified="3.11.1",
        tested_versions=("3.11.1",),
        capabilities=("templates", "jsonl", "input_list", "severity_filter"),
        flags=("-l", "-jsonl", "-silent", "-no-color", "-severity", "-stats=false", "-nc"),
        output_format="JSON lines",
        source="https://github.com/projectdiscovery/nuclei/releases/tag/v3.11.1",
        notes="Active tool; approval is required. A custom local HTTP template was used for the integration check.",
    ),
}


def compatibility_for(name: str) -> ToolCompatibility | None:
    return TOOL_COMPATIBILITY.get(name)
