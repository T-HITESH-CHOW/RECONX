"""FFUF adapter (content discovery). Active tool: needs approval."""

from __future__ import annotations

import json

from reconx.core.runner import RunOutcome
from reconx.tools.base import EndpointRecord, ParseResult, ToolAdapter, ToolContext
from reconx.tools.specs import FFUF


class FfufAdapter(ToolAdapter):
    name = "ffuf"
    stage = "content_discovery"
    spec = FFUF
    requires_approval = True
    assessment = True

    def output_path(self, ctx: ToolContext):
        return ctx.inputs_dir / "ffuf.json"

    def build_argv(self, ctx: ToolContext) -> list[str]:
        wordlist = ctx.option("wordlist")
        if not wordlist:
            raise ValueError("ffuf needs a wordlist; pass --wordlist <path>")
        base = ctx.option("url") or ctx.target
        if "://" not in base:
            base = f"https://{base}"
        url = base.rstrip("/") + "/FUZZ"
        return [
            ctx.binary or FFUF.binaries[0],
            "-u",
            url,
            "-w",
            str(wordlist),
            "-mc",
            "200,204,301,302,307,401,403",
            "-of",
            "json",
            "-o",
            str(self.output_path(ctx)),
            "-s",
        ]

    def parse(self, ctx: ToolContext, outcome: RunOutcome) -> ParseResult:
        result = ParseResult()
        path = self.output_path(ctx)
        payload: dict = {}
        if path.is_file():
            try:
                payload = json.loads(path.read_text(encoding="utf-8", errors="replace") or "{}")
            except json.JSONDecodeError:
                result.warnings.append("ffuf: result file was not valid JSON")
        else:
            payload = {"results": self.json_lines(outcome.stdout)}
        base = str(ctx.option("url") or ctx.target).rstrip("/")
        if "://" not in base:
            base = f"https://{base}"
        for entry in payload.get("results", []):
            if not isinstance(entry, dict):
                continue
            discovered = str(entry.get("input", {}).get("FUZZ") or "").strip()
            if not discovered:
                continue
            url = f"{base}/{discovered.lstrip('/')}"
            if not ctx.scope.allows(url):
                continue
            result.endpoints.append(
                EndpointRecord(
                    url=url,
                    method="GET",
                    status_code=entry.get("status")
                    if isinstance(entry.get("status"), int)
                    else None,
                    content_type=entry.get("content-type"),
                    data={
                        "length": entry.get("length"),
                        "words": entry.get("words"),
                        "lines": entry.get("lines"),
                        "redirect": entry.get("redirectlocation"),
                        "source": "ffuf",
                    },
                )
            )
        result.metrics = {"matches": len(result.endpoints)}
        return result
