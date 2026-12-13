"""Nuclei adapter (template-based checks). Active tool: needs approval.

Findings are recorded as "observed". RECONX never marks a finding confirmed
automatically: an operator must review the evidence.
"""

from __future__ import annotations

from reconx.core.runner import RunOutcome
from reconx.tools.base import FindingRecord, ParseResult, ToolAdapter, ToolContext
from reconx.tools.specs import NUCLEI


class NucleiAdapter(ToolAdapter):
    name = "nuclei"
    stage = "assessment"
    spec = NUCLEI
    requires_approval = True
    assessment = True

    def _targets(self, ctx: ToolContext) -> list[str]:
        targets = ctx.option("targets") or []
        if isinstance(targets, str):
            targets = [t for t in targets.splitlines() if t.strip()]
        if not targets:
            targets = [ctx.target]
        return [str(t) for t in targets if str(t).strip()][:200]

    def build_argv(self, ctx: ToolContext) -> list[str]:
        input_path = ctx.write_input("nuclei", self._targets(ctx))
        severity = str(ctx.option("severity", "low,medium,high,critical"))
        return [
            ctx.binary or NUCLEI.binaries[0],
            "-l",
            str(input_path),
            "-jsonl",
            "-silent",
            "-no-color",
            "-severity",
            severity,
            "-stats=false",
            "-nc",
        ]

    def parse(self, ctx: ToolContext, outcome: RunOutcome) -> ParseResult:
        result = ParseResult()
        seen: set[tuple[str, str]] = set()
        for record in self.json_lines(outcome.stdout):
            template = str(record.get("template-id") or line_template(record) or "").strip()
            matched = str(record.get("matched-at") or record.get("host") or "").strip()
            if not template or not matched:
                continue
            if not ctx.scope.allows(matched):
                result.warnings.append(f"nuclei: dropped out-of-scope result {matched}")
                continue
            key = (template, matched)
            if key in seen:
                continue
            seen.add(key)
            info = record.get("info") or {}
            severity = str(info.get("severity") or "info").lower()
            title = str(info.get("name") or template)
            result.findings.append(
                FindingRecord(
                    source="nuclei",
                    title=f"{title} ({template})",
                    target=matched,
                    severity=severity,
                    evidence={
                        "template_id": template,
                        "matched_at": matched,
                        "type": record.get("type"),
                        "matcher": record.get("matcher-name"),
                        "extracted": record.get("extracted-results") or [],
                        "reference": info.get("reference") or [],
                        "tags": info.get("tags") or [],
                        "curl_command": record.get("curl-command"),
                    },
                )
            )
        result.metrics = {"findings": len(result.findings)}
        if outcome.exit_code not in (0, None) and not result.findings:
            result.warnings.append("nuclei: run failed before any finding was produced")
        return result


def line_template(record: dict) -> str:
    info = record.get("info") or {}
    return str(info.get("template-id") or "")
