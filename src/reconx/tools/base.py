"""Tool adapter contract."""

from __future__ import annotations

import json
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path

from reconx.core.runner import Runner, RunOutcome, ToolSpec
from reconx.scope.models import Scope, extract_host


@dataclass
class AssetRecord:
    kind: str
    value: str
    data: dict = field(default_factory=dict)


@dataclass
class EndpointRecord:
    url: str
    method: str = "GET"
    status_code: int | None = None
    content_type: str | None = None
    data: dict = field(default_factory=dict)


@dataclass
class FindingRecord:
    source: str
    title: str
    target: str
    severity: str = "info"
    evidence: dict = field(default_factory=dict)


@dataclass
class ParseResult:
    assets: list[AssetRecord] = field(default_factory=list)
    endpoints: list[EndpointRecord] = field(default_factory=list)
    findings: list[FindingRecord] = field(default_factory=list)
    relations: list[tuple[str, str, str]] = field(default_factory=list)
    metrics: dict = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)


@dataclass
class ToolContext:
    scan_id: str
    target: str
    scope: Scope
    work_dir: Path
    timeout: int = 600
    options: dict = field(default_factory=dict)
    # Resolved binary name from the probe. The registry may map a tool to more
    # than one executable (for example httpx-toolkit on Kali).
    binary: str | None = None

    @property
    def inputs_dir(self) -> Path:
        path = self.work_dir / "inputs"
        path.mkdir(parents=True, exist_ok=True)
        return path

    def write_input(self, name: str, lines: list[str]) -> Path:
        path = self.inputs_dir / f"{name}.txt"
        path.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
        return path

    def input_file(self, name: str) -> Path:
        return self.inputs_dir / f"{name}.txt"

    def option(self, key: str, default: object = None) -> object:
        return self.options.get(key, default)


class ToolAdapter(ABC):
    """Independent adapter per external tool."""

    name: str
    stage: str
    spec: ToolSpec
    requires_approval: bool = False
    assessment: bool = False

    def __init__(self, runner: Runner) -> None:
        self.runner = runner

    @abstractmethod
    def build_argv(self, ctx: ToolContext) -> list[str]:
        """Build a safe argv list. argv[0] is the binary name from the spec."""

    @abstractmethod
    def parse(self, ctx: ToolContext, outcome: RunOutcome) -> ParseResult:
        """Parse tool output. Must tolerate partial output."""

    def validate(self, ctx: ToolContext) -> None:
        """Reject targets outside the authorized scope."""
        host = extract_host(ctx.target)
        if not ctx.scope.allows_host(host):
            from reconx.core.errors import ScopeError

            raise ScopeError(f"{self.name}: target is out of scope: {host}")

    # ------------------------------------------------------------------ utils

    @staticmethod
    def json_lines(text: str) -> list[dict]:
        records: list[dict] = []
        for line in text.splitlines():
            line = line.strip()
            if not line or not line.startswith("{"):
                continue
            try:
                value = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(value, dict):
                records.append(value)
        return records


def first_line(text: str, limit: int = 400) -> str:
    for line in text.splitlines():
        line = line.strip()
        if line:
            return line[:limit]
    return ""
