"""Execution graph reconstructed from persisted workflow state."""

from __future__ import annotations

import json

import networkx as nx

from reconx.database import repositories as repo


def build_execution_graph(database_url: str, scan_id: str) -> nx.DiGraph:
    graph = nx.DiGraph()
    nodes = repo.list_workflow_nodes(database_url, scan_id)
    executions = {
        execution.id: execution for execution in repo.list_executions(database_url, scan_id)
    }
    results_by_source: dict[str, dict[str, int]] = {}
    for asset in repo.list_assets(database_url, scan_id):
        row = results_by_source.setdefault(
            asset.source, {"assets": 0, "endpoints": 0, "findings": 0}
        )
        row["assets"] += 1
    for endpoint in repo.list_endpoints(database_url, scan_id):
        row = results_by_source.setdefault(
            endpoint.source, {"assets": 0, "endpoints": 0, "findings": 0}
        )
        row["endpoints"] += 1
    for finding in repo.list_findings(database_url, scan_id):
        row = results_by_source.setdefault(
            finding.source, {"assets": 0, "endpoints": 0, "findings": 0}
        )
        row["findings"] += 1
    attempts_by_execution: dict[str, list] = {}
    for execution in executions.values():
        attempts_by_execution[execution.id] = repo.list_attempts(database_url, execution.id)

    for node in nodes:
        attempts = attempts_by_execution.get(node.execution_id or "", [])
        duration = 0.0
        exit_code = None
        error = None
        metrics: dict = {}
        execution = executions.get(node.execution_id or "")
        if execution is not None:
            try:
                metrics = json.loads(execution.metrics_json or "{}")
            except json.JSONDecodeError:
                metrics = {}
            error = execution.error
        for attempt in attempts:
            if attempt.started_at and attempt.finished_at:
                duration += (attempt.finished_at - attempt.started_at).total_seconds()
            exit_code = attempt.exit_code if attempt.exit_code is not None else exit_code
            error = attempt.error or error
        graph.add_node(
            node.id,
            label=node.label,
            kind=node.kind,
            status=node.status,
            execution_id=node.execution_id,
            attempts=len(attempts),
            duration=round(duration, 2),
            exit_code=exit_code,
            error=error,
            metrics=metrics,
            results=results_by_source.get(node.label, {}),
            depends_on=json.loads(node.depends_on_json or "[]"),
        )

    for edge in repo.list_workflow_edges(database_url, scan_id):
        if graph.has_node(edge.src) and graph.has_node(edge.dst):
            graph.add_edge(edge.src, edge.dst)

    return graph


def execution_roots(graph: nx.DiGraph) -> list[str]:
    roots = [node for node in graph.nodes if graph.in_degree(node) == 0]
    if not roots and graph.number_of_nodes():
        roots = [next(iter(graph.nodes))]
    return roots
