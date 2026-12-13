"""Repository guard used by CI.

Two checks run here:

1. no committed secrets,
2. no unsafe shell execution in the source tree.

The checks fail the job when they find a problem. Nothing is printed that could
copy a secret into a build log: only the path, the line and the rule name.

Run locally with ``python tools/ci_security.py``. ``--root`` selects another
directory, which the tests use.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

# rule name -> pattern. Keep patterns specific to limit false positives.
SECRET_PATTERNS: dict[str, re.Pattern[str]] = {
    "openrouter-key": re.compile(r"sk-or-v1-[A-Za-z0-9]{24,}"),
    "openai-key": re.compile(r"(?<![A-Za-z0-9])sk-[A-Za-z0-9]{32,}"),
    "github-token": re.compile(r"(?:gh[pousr]_[A-Za-z0-9]{36,}|github_pat_[A-Za-z0-9_]{40,})"),
    "aws-access-key": re.compile(r"(?<![A-Z0-9])AKIA[0-9A-Z]{16}(?![A-Z0-9])"),
    "google-api-key": re.compile(r"AIza[0-9A-Za-z_-]{35}"),
    "slack-token": re.compile(r"xox[baprs]-[0-9A-Za-z-]{10,}"),
    "private-key": re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH |PGP |DSA )?PRIVATE KEY-----"),
}

UNSAFE_PATTERNS: dict[str, re.Pattern[str]] = {
    "shell-true": re.compile(r"shell\s*=\s*True"),
    "os-system": re.compile(r"os\.system\("),
    "os-popen": re.compile(r"os\.popen\("),
    "eval-call": re.compile(r"(?<![.\w])eval\("),
    "exec-call": re.compile(r"(?<![.\w])exec\("),
}

# Path -> reason. Only documentation placeholders belong here.
ALLOWLIST: dict[str, str] = {
    # Example files show the shape of a key, never a real one.
    ".env.example": "placeholder values only",
    "docs/ai-workflow.md": "documentation placeholders such as sk-or-v1-...",
    "docs/configuration.md": "documentation placeholders",
    "src/reconx/ai/config.py": "error text names the variable, not a value",
}

SKIP_SUFFIXES = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".pdf", ".zip", ".gz", ".xz"}
TEXT_LIMIT_BYTES = 2_000_000
UNSAFE_SCAN_DIRS = ("src/", "tests/fixtures/")


@dataclass(frozen=True)
class Finding:
    path: str
    line: int
    rule: str

    def render(self) -> str:
        return f"{self.path}:{self.line}: {self.rule}"


def tracked_files(root: Path) -> list[Path]:
    """Return tracked and untracked-but-not-ignored files.

    Including untracked files matters locally: a new file that is not committed
    yet must still be scanned, or the guard passes and CI fails later.
    """
    try:
        result = subprocess.run(
            ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
            cwd=root,
            capture_output=True,
            check=True,
            text=True,
        )
        names = [name for name in result.stdout.split("\0") if name]
        if names:
            return [root / name for name in names]
    except (OSError, subprocess.CalledProcessError):
        pass
    return [path for path in root.rglob("*") if path.is_file() and ".git" not in path.parts]


def tracked_env_file(root: Path) -> bool:
    """True when a .env file is tracked. A local, ignored .env is normal."""
    try:
        subprocess.run(
            ["git", "ls-files", "--error-unmatch", ".env"],
            cwd=root,
            capture_output=True,
            check=True,
        )
        return True
    except (OSError, subprocess.CalledProcessError):
        return False


def _read(path: Path) -> str | None:
    if path.suffix.lower() in SKIP_SUFFIXES:
        return None
    try:
        if path.stat().st_size > TEXT_LIMIT_BYTES:
            return None
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None


def scan_secrets(files: Iterable[Path], root: Path) -> list[Finding]:
    findings: list[Finding] = []
    for path in files:
        rel = path.relative_to(root).as_posix()
        if rel in ALLOWLIST:
            continue
        text = _read(path)
        if text is None:
            continue
        for number, line in enumerate(text.splitlines(), start=1):
            for rule, pattern in SECRET_PATTERNS.items():
                if pattern.search(line):
                    findings.append(Finding(rel, number, rule))
    return findings


def scan_unsafe_shell(files: Iterable[Path], root: Path) -> list[Finding]:
    findings: list[Finding] = []
    for path in files:
        rel = path.relative_to(root).as_posix()
        if not rel.endswith(".py") or not rel.startswith(UNSAFE_SCAN_DIRS):
            continue
        text = _read(path)
        if text is None:
            continue
        for number, line in enumerate(text.splitlines(), start=1):
            for rule, pattern in UNSAFE_PATTERNS.items():
                if pattern.search(line):
                    findings.append(Finding(rel, number, rule))
    return findings


def run(root: Path) -> list[Finding]:
    files = tracked_files(root)
    return scan_secrets(files, root) + scan_unsafe_shell(files, root)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="RECONX repository security guard.")
    parser.add_argument("--root", default=".", help="repository root (default: .)")
    args = parser.parse_args(argv)
    root = Path(args.root).resolve()

    if tracked_env_file(root):
        print("FAIL .env is tracked by git; secrets must stay out of the repo")
        return 1

    findings = run(root)
    if findings:
        print(f"FAIL {len(findings)} security finding(s):")
        for finding in findings:
            print(f"  {finding.render()}")
        print("Values are not printed on purpose. Remove the value and rotate it if it was real.")
        return 1

    print(f"OK scanned {len(tracked_files(root))} files: no secrets, no unsafe shell execution")
    return 0


if __name__ == "__main__":
    sys.exit(main())
