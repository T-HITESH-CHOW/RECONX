"""DNSx adapter (DNS records and resolution)."""

from __future__ import annotations

from reconx.core.enums import AssetKind
from reconx.core.runner import RunOutcome
from reconx.tools.base import AssetRecord, ParseResult, ToolAdapter, ToolContext
from reconx.tools.specs import DNSX

_RECORD_FIELDS = ("a", "aaaa", "cname", "mx", "ns", "txt", "soa", "ptr")


class DnsxAdapter(ToolAdapter):
    name = "dnsx"
    stage = "resolve"
    spec = DNSX

    def build_argv(self, ctx: ToolContext) -> list[str]:
        return [
            DNSX.binaries[0],
            "-d",
            ctx.target,
            "-json",
            "-silent",
            "-a",
            "-aaaa",
            "-cname",
            "-mx",
            "-ns",
            "-txt",
            "-resp",
            "-nc",
        ]

    def parse(self, ctx: ToolContext, outcome: RunOutcome) -> ParseResult:
        result = ParseResult()
        resolved = 0
        hosts: set[str] = set()
        for record in self.json_lines(outcome.stdout):
            host = str(record.get("host") or "").strip().lower().rstrip(".")
            if not host:
                continue
            if not ctx.scope.allows_host(host):
                result.warnings.append(f"dnsx: dropped out-of-scope host {host}")
                continue
            hosts.add(host)
            data = {field: record[field] for field in _RECORD_FIELDS if record.get(field)}
            if data:
                result.assets.append(AssetRecord(kind=AssetKind.SUBDOMAIN, value=host, data=data))
            for family in ("a", "aaaa"):
                values = record.get(family) or []
                if isinstance(values, str):
                    values = [values]
                for address in values:
                    address = str(address).strip()
                    if not address:
                        continue
                    result.assets.append(
                        AssetRecord(kind=AssetKind.IP, value=address, data={"host": host})
                    )
                    result.relations.append((host, address, "resolves_to"))
                    resolved += 1
        result.metrics = {"records": len(result.assets), "addresses": resolved, "hosts": len(hosts)}
        return result
