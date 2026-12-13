"""Waymore adapter (historical URLs).

Waymore has no JSON mode: it writes a URL list to a file. The adapter reads
that file and parses URLs line by line.
"""

from __future__ import annotations

from reconx.core.runner import RunOutcome
from reconx.tools.base import EndpointRecord, ParseResult, ToolAdapter, ToolContext
from reconx.tools.specs import WAYMORE


class WaymoreAdapter(ToolAdapter):
    name = "waymore"
    stage = "history"
    spec = WAYMORE

    def output_path(self, ctx: ToolContext):
        return ctx.inputs_dir / "waymore-urls.txt"

    def build_argv(self, ctx: ToolContext) -> list[str]:
        return [
            ctx.binary or WAYMORE.binaries[0],
            "-i",
            ctx.target,
            "-mode",
            "U",
            "-oU",
            str(self.output_path(ctx)),
        ]

    def parse(self, ctx: ToolContext, outcome: RunOutcome) -> ParseResult:
        result = ParseResult()
        path = self.output_path(ctx)
        lines: list[str] = []
        if path.is_file():
            lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        else:
            lines = outcome.stdout.splitlines()
        seen: set[str] = set()
        for line in lines:
            url = line.strip()
            if not url.startswith(("http://", "https://")) or url in seen:
                continue
            if not ctx.scope.allows(url):
                continue
            seen.add(url)
            result.endpoints.append(
                EndpointRecord(url=url, method="GET", data={"source": "waymore"})
            )
        result.metrics = {"urls": len(seen)}
        if not seen:
            result.warnings.append("waymore: no historical URLs were returned")
        return result
