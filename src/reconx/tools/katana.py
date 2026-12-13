"""Katana adapter (web crawling)."""

from __future__ import annotations

from reconx.core.runner import RunOutcome
from reconx.tools.base import EndpointRecord, ParseResult, ToolAdapter, ToolContext
from reconx.tools.specs import KATANA


class KatanaAdapter(ToolAdapter):
    name = "katana"
    stage = "crawl"
    spec = KATANA

    def _targets(self, ctx: ToolContext) -> list[str]:
        targets = ctx.option("targets") or []
        if isinstance(targets, str):
            targets = [t for t in targets.splitlines() if t.strip()]
        if not targets:
            targets = [ctx.target if "://" in ctx.target else f"https://{ctx.target}"]
        return [str(t) for t in targets if str(t).strip()][:50]

    def build_argv(self, ctx: ToolContext) -> list[str]:
        input_path = ctx.write_input("katana", self._targets(ctx))
        depth = str(ctx.option("depth", 2))
        return [
            ctx.binary or KATANA.binaries[0],
            "-list",
            str(input_path),
            "-jsonl",
            "-silent",
            "-no-color",
            "-d",
            depth,
            "-jc",
            "-ct",
            "120s",
        ]

    def parse(self, ctx: ToolContext, outcome: RunOutcome) -> ParseResult:
        result = ParseResult()
        seen: set[str] = set()
        for record in self.json_lines(outcome.stdout):
            request = record.get("request") or {}
            url = str(request.get("endpoint") or record.get("endpoint") or "").strip()
            if not url or url in seen:
                continue
            if not ctx.scope.allows(url):
                result.warnings.append(f"katana: dropped out-of-scope URL {url}")
                continue
            seen.add(url)
            response = record.get("response") or {}
            status = response.get("status_code")
            result.endpoints.append(
                EndpointRecord(
                    url=url,
                    method=str(request.get("method") or "GET").upper(),
                    status_code=int(status) if isinstance(status, int) else None,
                    data={"source": record.get("source") or "crawl"},
                )
            )
        result.metrics = {"endpoints": len(seen)}
        return result
