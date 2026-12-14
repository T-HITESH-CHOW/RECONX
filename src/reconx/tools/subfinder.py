"""Subfinder adapter (passive subdomain enumeration)."""

from __future__ import annotations

from reconx.core.enums import AssetKind
from reconx.core.runner import RunOutcome
from reconx.scope.models import extract_host
from reconx.tools.base import AssetRecord, ParseResult, ToolAdapter, ToolContext
from reconx.tools.specs import SUBFINDER


class SubfinderAdapter(ToolAdapter):
    name = "subfinder"
    stage = "enumerate"
    spec = SUBFINDER

    def build_argv(self, ctx: ToolContext) -> list[str]:
        return [
            ctx.binary or SUBFINDER.binaries[0],
            "-d",
            extract_host(ctx.target),
            "-json",
            "-silent",
            "-nc",
            "-duc",
        ]

    def parse(self, ctx: ToolContext, outcome: RunOutcome) -> ParseResult:
        result = ParseResult()
        seen: set[str] = set()
        for record in self.json_lines(outcome.stdout):
            host = str(record.get("host") or "").strip().lower().rstrip(".")
            if not host or host in seen:
                continue
            if not ctx.scope.allows_host(host):
                result.warnings.append(f"subfinder: dropped out-of-scope host {host}")
                continue
            seen.add(host)
            result.assets.append(
                AssetRecord(
                    kind=AssetKind.SUBDOMAIN,
                    value=host,
                    data={"sources": record.get("source") or record.get("sources") or []},
                )
            )
            result.relations.append((ctx.target, host, "has_subdomain"))
        result.metrics = {"hosts": len(seen)}
        if not seen and outcome.stdout.strip():
            result.warnings.append("subfinder: output contained no parseable hosts")
        return result
