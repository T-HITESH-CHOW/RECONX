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

    def _targets(self, ctx: ToolContext) -> list[str]:
        targets = ctx.option("targets") or []
        if isinstance(targets, str):
            targets = [item for item in targets.splitlines() if item.strip()]
        return [str(item) for item in targets if str(item).strip()]

    def build_argv(self, ctx: ToolContext) -> list[str]:
        # dnsx resolves hosts from -l and brute-forces names from -d. The
        # orchestrator passes discovered subdomains, so use -l. Never pass a
        # brute-force wordlist here: dnsx needs -w for that, and an empty
        # wordlist is a configuration error.
        targets = self._targets(ctx)
        argv = [ctx.binary or DNSX.binaries[0]]
        if targets:
            argv.extend(["-l", str(ctx.write_input("dnsx", targets))])
        else:
            argv.extend(["-d", ctx.target])
        argv.extend(
            [
                "-json",
                "-silent",
                "-a",
                "-aaaa",
                "-cname",
                "-mx",
                "-ns",
                "-txt",
                "-resp",
                "-duc",
                "-nc",
            ]
        )
        return argv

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
