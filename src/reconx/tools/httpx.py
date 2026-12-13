"""ProjectDiscovery HTTPx adapter (live hosts and HTTP services)."""

from __future__ import annotations

from reconx.core.enums import AssetKind
from reconx.core.runner import RunOutcome
from reconx.tools.base import AssetRecord, EndpointRecord, ParseResult, ToolAdapter, ToolContext
from reconx.tools.specs import HTTPX


class HttpxAdapter(ToolAdapter):
    name = "httpx"
    stage = "probe"
    spec = HTTPX

    def _targets(self, ctx: ToolContext) -> list[str]:
        targets = ctx.option("targets") or []
        if isinstance(targets, str):
            targets = [t for t in targets.splitlines() if t.strip()]
        if not targets:
            targets = [ctx.target]
        return [str(t) for t in targets if str(t).strip()]

    def build_argv(self, ctx: ToolContext) -> list[str]:
        input_path = ctx.write_input("httpx", self._targets(ctx))
        return [
            ctx.binary or HTTPX.binaries[0],
            "-l",
            str(input_path),
            "-json",
            "-silent",
            "-sc",
            "-title",
            "-td",
            "-location",
            "-no-color",
            "-timeout",
            "10",
            "-retries",
            "1",
        ]

    def parse(self, ctx: ToolContext, outcome: RunOutcome) -> ParseResult:
        result = ParseResult()
        live = 0
        for record in self.json_lines(outcome.stdout):
            url = str(record.get("url") or "").strip()
            if not url:
                continue
            host = str(record.get("host") or record.get("input") or "").strip().lower()
            if host and not ctx.scope.allows_host(host):
                result.warnings.append(f"httpx: dropped out-of-scope host {host}")
                continue
            status = record.get("status_code")
            content_type = record.get("content_type")
            title = record.get("title") or ""
            live += 1
            result.assets.append(
                AssetRecord(
                    kind=AssetKind.SERVICE,
                    value=f"{record.get('scheme', 'http')}://{host}:{record.get('port', '')}",
                    data={
                        "url": url,
                        "status_code": status,
                        "title": title,
                        "webserver": record.get("webserver"),
                        "host_ip": record.get("host_ip"),
                        "cdn_name": record.get("cdn_name"),
                        "content_length": record.get("content_length"),
                    },
                )
            )
            if host:
                result.relations.append((ctx.target, host, "has_subdomain"))
                for technology in record.get("tech") or []:
                    name = str(technology).strip()
                    if not name:
                        continue
                    result.assets.append(
                        AssetRecord(kind=AssetKind.TECHNOLOGY, value=name, data={"host": host})
                    )
                    result.relations.append((host, name, "uses_technology"))
            result.endpoints.append(
                EndpointRecord(
                    url=url,
                    method=str(record.get("method") or "GET").upper(),
                    status_code=int(status) if isinstance(status, int) else None,
                    content_type=str(content_type) if content_type else None,
                    data={
                        "title": title,
                        "webserver": record.get("webserver"),
                        "tech": record.get("tech") or [],
                        "final_url": record.get("final_url"),
                    },
                )
            )
        result.metrics = {"live": live}
        return result
