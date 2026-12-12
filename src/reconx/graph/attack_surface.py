"""Attack-surface graph built from persisted rows."""

from __future__ import annotations

import json

import networkx as nx

from reconx.database import repositories as repo


def build_attack_surface(database_url: str, scan_id: str, limit: int = 400) -> nx.DiGraph:
    """Return a directed graph of discovered assets and endpoints."""
    graph = nx.DiGraph()
    scan = repo.get_scan(database_url, scan_id)
    if scan is None:
        return graph

    graph.add_node(
        f"scan:{scan_id}",
        label=scan.target,
        kind="target",
        data={"status": scan.status},
    )

    assets = repo.list_assets(database_url, scan_id)
    for asset in assets[:limit]:
        node_id = f"asset:{asset.id}"
        try:
            data = json.loads(asset.data_json or "{}")
        except json.JSONDecodeError:
            data = {}
        graph.add_node(
            node_id,
            label=asset.value,
            kind=asset.kind,
            data=data,
            source=asset.source,
        )

    value_to_node = {asset.value: f"asset:{asset.id}" for asset in assets[:limit]}

    for asset in assets[:limit]:
        if asset.kind in {"subdomain", "ip", "service", "domain"}:
            graph.add_edge(f"scan:{scan_id}", f"asset:{asset.id}", relation="contains")

    for relation in repo.list_relations(database_url, scan_id):
        src = f"asset:{relation.src_id}"
        dst = f"asset:{relation.dst_id}"
        if graph.has_node(src) and graph.has_node(dst):
            graph.add_edge(src, dst, relation=relation.relation)

    for endpoint in repo.list_endpoints(database_url, scan_id, limit=limit * 2):
        node_id = f"endpoint:{endpoint.id}"
        graph.add_node(
            node_id,
            label=endpoint.url,
            kind="endpoint",
            data={"status": endpoint.status_code, "method": endpoint.method},
            source=endpoint.source,
        )
        host = endpoint.url.split("//", 1)[-1].split("/", 1)[0].split(":")[0]
        owner = value_to_node.get(host)
        if owner:
            graph.add_edge(owner, node_id, relation="has_endpoint")
        else:
            graph.add_edge(f"scan:{scan_id}", node_id, relation="has_endpoint")

    for finding in repo.list_findings(database_url, scan_id):
        node_id = f"finding:{finding.id}"
        graph.add_node(
            node_id,
            label=finding.title,
            kind="finding",
            data={"severity": finding.severity, "status": finding.status},
            source=finding.source,
        )
        host = finding.target.split("//", 1)[-1].split("/", 1)[0].split(":")[0]
        owner = value_to_node.get(host)
        if owner:
            graph.add_edge(owner, node_id, relation="has_finding")
        else:
            graph.add_edge(f"scan:{scan_id}", node_id, relation="has_finding")

    return graph


def surface_summary(graph: nx.DiGraph) -> dict[str, int]:
    counts: dict[str, int] = {}
    for _, attrs in graph.nodes(data=True):
        kind = str(attrs.get("kind", "unknown"))
        counts[kind] = counts.get(kind, 0) + 1
    counts["edges"] = graph.number_of_edges()
    return counts
