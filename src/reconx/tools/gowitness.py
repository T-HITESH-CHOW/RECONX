"""GoWitness adapter (website screenshots).

GoWitness writes screenshots and an optional JSONL sidecar. Only screenshots
that were actually produced are reported. GoWitness is GPL-3.0; RECONX calls
it as an external program and does not link or vendor its code.
"""

from __future__ import annotations

from reconx.core.enums import AssetKind
from reconx.core.runner import RunOutcome
from reconx.tools.base import AssetRecord, ParseResult, ToolAdapter, ToolContext
from reconx.tools.specs import GOWITNESS


class GowitnessAdapter(ToolAdapter):
    name = "gowitness"
    stage = "screenshot"
    spec = GOWITNESS

    def _targets(self, ctx: ToolContext) -> list[str]:
        targets = ctx.option("targets") or []
        if isinstance(targets, str):
            targets = [t for t in targets.splitlines() if t.strip()]
        if not targets:
            targets = [ctx.target if "://" in ctx.target else f"https://{ctx.target}"]
        return [str(t) for t in targets if str(t).strip()][:100]

    def jsonl_path(self, ctx: ToolContext):
        return ctx.inputs_dir / "gowitness.jsonl"

    def build_argv(self, ctx: ToolContext) -> list[str]:
        input_path = ctx.write_input("gowitness", self._targets(ctx))
        screenshots = ctx.option("screenshot_dir") or (ctx.work_dir / "screenshots")
        screenshots = str(screenshots)
        return [
            GOWITNESS.binaries[0],
            "scan",
            "file",
            "-f",
            str(input_path),
            "-s",
            screenshots,
            "--write-jsonl",
            "--write-jsonl-file",
            str(self.jsonl_path(ctx)),
            "-q",
        ]

    def parse(self, ctx: ToolContext, outcome: RunOutcome) -> ParseResult:
        result = ParseResult()
        shots = 0
        records = self.json_lines(outcome.stdout)
        sidecar = self.jsonl_path(ctx)
        if sidecar.is_file():
            try:
                records.extend(
                    self.json_lines(sidecar.read_text(encoding="utf-8", errors="replace"))
                )
            except OSError:
                result.warnings.append("gowitness: could not read the JSONL sidecar")
        for record in records:
            url = str(record.get("url") or record.get("final_url") or "").strip()
            if not url:
                continue
            filename = record.get("filename") or record.get("screenshot") or ""
            if not filename:
                continue
            shots += 1
            result.assets.append(
                AssetRecord(
                    kind=AssetKind.SERVICE,
                    value=url,
                    data={
                        "screenshot": str(filename),
                        "title": record.get("title"),
                        "response_code": record.get("response_code"),
                        "perception_hash": record.get("perception_hash"),
                        "dom_hash": record.get("dom_hash"),
                    },
                )
            )
        result.metrics = {"screenshots": shots}
        if shots == 0:
            result.warnings.append(
                "gowitness: no screenshots were recorded (check Chrome/Chromium and the JSONL path)"
            )
        return result
