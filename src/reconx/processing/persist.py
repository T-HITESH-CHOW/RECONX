"""Persist parsed tool results and emit discovery events."""

from __future__ import annotations

from reconx.core.enums import EventType
from reconx.database import repositories as repo
from reconx.scope.models import Scope
from reconx.tools.base import ParseResult

MAX_DISCOVERY_EVENTS = 400


def persist_result(
    database_url: str,
    scan_id: str,
    result: ParseResult,
    *,
    adapter: str,
    emitter,
    scope: Scope,
) -> dict[str, int]:
    """Write assets, relations, endpoints and findings. Returns counters."""
    counters = {"assets": 0, "new_assets": 0, "endpoints": 0, "new_endpoints": 0, "findings": 0}
    discovery_events = 0

    for record in result.assets:
        value = str(record.value).strip()
        if not value:
            continue
        # Addresses, technologies and certificates are attributes of an already
        # in-scope host; only host-like assets are re-checked here.
        if record.kind in {"subdomain", "domain", "service"} and not scope.allows(value):
            continue
        existing = repo.find_asset_by_value(database_url, scan_id, value)
        repo.upsert_asset(
            database_url, scan_id, record.kind, value, data=record.data, source=adapter
        )
        counters["assets"] += 1
        if existing is None:
            counters["new_assets"] += 1
            if discovery_events < MAX_DISCOVERY_EVENTS:
                discovery_events += 1
                emitter.emit(
                    EventType.ASSET_DISCOVERED,
                    kind=record.kind,
                    value=value,
                    source=adapter,
                    data=record.data,
                )

    for src_value, dst_value, relation in result.relations:
        src = repo.find_asset_by_value(database_url, scan_id, src_value)
        dst = repo.find_asset_by_value(database_url, scan_id, dst_value)
        if src is not None and dst is not None:
            repo.add_relation(database_url, scan_id, src.id, dst.id, relation)

    for endpoint in result.endpoints:
        if not scope.allows(endpoint.url):
            continue
        existing = repo.find_endpoint(database_url, scan_id, endpoint.url, endpoint.method)
        row = repo.upsert_endpoint(
            database_url,
            scan_id,
            endpoint.url,
            method=endpoint.method,
            status_code=endpoint.status_code,
            content_type=endpoint.content_type,
            source=adapter,
            data=endpoint.data,
        )
        counters["endpoints"] += 1
        if existing is None:
            counters["new_endpoints"] += 1
            if discovery_events < MAX_DISCOVERY_EVENTS:
                discovery_events += 1
                emitter.emit(
                    EventType.ENDPOINT_DISCOVERED,
                    value=endpoint.url,
                    status_code=endpoint.status_code,
                    source=adapter,
                    endpoint_id=row.id,
                )

    for finding in result.findings:
        if not scope.allows(finding.target):
            continue
        repo.upsert_finding(
            database_url,
            scan_id,
            source=finding.source,
            title=finding.title,
            target=finding.target,
            severity=finding.severity,
            evidence=finding.evidence,
            status="observed",
        )
        counters["findings"] += 1

    if discovery_events >= MAX_DISCOVERY_EVENTS:
        emitter.emit(
            EventType.TOOL_WARNING,
            adapter=adapter,
            warning=f"discovery events capped at {MAX_DISCOVERY_EVENTS}; all rows are still stored",
        )

    return counters
