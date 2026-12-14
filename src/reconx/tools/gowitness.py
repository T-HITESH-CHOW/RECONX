"""GoWitness adapter (website screenshots).

GoWitness writes screenshots and an optional JSONL sidecar. Only screenshots
that were actually produced are reported. GoWitness is GPL-3.0; RECONX calls
it as an external program and does not link or vendor its code.
"""

from __future__ import annotations

import shutil

from reconx.core.enums import AssetKind
from reconx.core.errors import ConfigError
from reconx.core.runner import RunOutcome
from reconx.tools.base import AssetRecord, ParseResult, ToolAdapter, ToolContext
from reconx.tools.specs import GOWITNESS

CHROME_NAMES = ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser")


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

    def chrome_path(self, ctx: ToolContext) -> str | None:
        configured = ctx.option("chrome_path")
        if configured:
            return str(configured)
        for name in CHROME_NAMES:
            found = shutil.which(name)
            if found:
                return found
        return None

    def validate(self, ctx: ToolContext) -> None:
        super().validate(ctx)
        # gowitness needs a Chrome/Chromium binary. Fail with a clear message
        # before the run instead of a confusing exit code and empty results.
        if self.chrome_path(ctx) is None:
            raise ConfigError(
                "gowitness needs Chrome or Chromium. Install one, or set the "
                "chrome_path option in config/tools.yaml"
            )

    def build_argv(self, ctx: ToolContext) -> list[str]:
        input_path = ctx.write_input("gowitness", self._targets(ctx))
        screenshots = ctx.option("screenshot_dir") or (ctx.work_dir / "screenshots")
        screenshots = str(screenshots)
        argv = [
            ctx.binary or GOWITNESS.binaries[0],
            "scan",
            "file",
            "-f",
            str(input_path),
            "-s",
            screenshots,
            # The writer is off by default. Enable it and set its file, or the
            # JSONL sidecar is never written and no screenshot can be linked.
            "--write-jsonl",
            "--write-jsonl-file",
            str(self.jsonl_path(ctx)),
            "-q",
            "--no-log-color",
        ]
        chrome = self.chrome_path(ctx)
        if chrome:
            argv.extend(["--chrome-path", chrome])
        return argv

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
            # gowitness 3.2.2 writes the path in "file_name"; older records
            # used "filename" and the screenshot field can be empty.
            filename = (
                record.get("filename") or record.get("file_name") or record.get("screenshot") or ""
            )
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
