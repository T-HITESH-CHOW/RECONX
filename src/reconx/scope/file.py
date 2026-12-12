"""Scope file loading.

A scope file is a plain text list:

    # comment
    example.com
    *.example.com
    10.10.0.0/24
    !admin.example.com      # leading "!" marks an exclusion
"""

from __future__ import annotations

from pathlib import Path

from reconx.core.errors import ScopeError


def load_scope_file(path: Path | str) -> tuple[list[str], list[str]]:
    """Return (includes, excludes) from a scope file."""
    scope_path = Path(path).expanduser()
    if not scope_path.is_file():
        raise ScopeError(f"Scope file not found: {scope_path}")
    includes: list[str] = []
    excludes: list[str] = []
    for number, raw in enumerate(scope_path.read_text(encoding="utf-8").splitlines(), start=1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if "#" in line:
            line = line.split("#", 1)[0].strip()
        if not line:
            continue
        if any(ch.isspace() for ch in line):
            raise ScopeError(f"{scope_path}:{number}: scope rules cannot contain whitespace")
        if line.startswith("!"):
            value = line[1:].strip()
            if not value:
                raise ScopeError(f"{scope_path}:{number}: empty exclusion rule")
            excludes.append(value)
        else:
            includes.append(line)
    if not includes:
        raise ScopeError(f"Scope file {scope_path} contains no inclusion rules")
    return includes, excludes
