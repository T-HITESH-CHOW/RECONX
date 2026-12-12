"""Terminal renderers for the execution graph, surface graph and timeline."""

from __future__ import annotations

import json

import networkx as nx

from reconx.graph.execution import execution_roots

_STATUS_GLYPH = {
    "pending": "[ ]",
    "running": "[>]",
    "completed": "[x]",
    "failed": "[!]",
    "skipped": "[-]",
    "cancelled": "[c]",
    "awaiting_approval": "[?]",
}


def _glyph(status: str) -> str:
    return _STATUS_GLYPH.get(status, "[?]")


def render_execution_graph(graph: nx.DiGraph) -> str:
    """Render a compact tree of workflow nodes."""
    if graph.number_of_nodes() == 0:
        return "No workflow state yet. Run: reconx scan start <scan-id>"

    lines: list[str] = []
    visited: set[str] = set()

    def describe(node_id: str) -> str:
        attrs = graph.nodes[node_id]
        label = str(attrs.get("label", node_id.split("@")[0]))
        status = str(attrs.get("status", "pending"))
        bits = [f"{_glyph(status)} {label}"]
        if attrs.get("status") == "running":
            bits.append("running")
        duration = float(attrs.get("duration") or 0)
        if duration:
            bits.append(f"{duration:.1f}s")
        attempts = int(attrs.get("attempts") or 0)
        if attempts > 1:
            bits.append(f"attempts={attempts}")
        metrics = attrs.get("metrics") or {}
        for key in ("new_assets", "new_endpoints", "findings", "hosts", "live", "matches"):
            if key in metrics and metrics[key]:
                bits.append(f"{key}={metrics[key]}")
        error = attrs.get("error")
        if error and status in {"failed", "cancelled"}:
            bits.append(f"-> {str(error)[:60]}")
        return "  ".join(bits)

    def walk(node_id: str, prefix: str, last: bool, depth: int) -> None:
        if node_id in visited:
            return
        visited.add(node_id)
        connector = "`- " if last else "|- "
        lines.append(f"{prefix}{connector}{describe(node_id)}")
        children = sorted(graph.successors(node_id))
        for index, child in enumerate(children):
            walk(child, prefix + ("   " if last else "|  "), index == len(children) - 1, depth + 1)

    roots = execution_roots(graph)
    for index, root in enumerate(roots):
        walk(root, "", index == len(roots) - 1, 0)
    orphans = [node for node in graph.nodes if node not in visited]
    for node in orphans:
        lines.append(f"   {describe(node)}")
    return "\n".join(lines)


def render_surface_tree(graph: nx.DiGraph, max_nodes: int = 120) -> str:
    """Render the attack surface as a nested tree."""
    if graph.number_of_nodes() <= 1:
        return "No assets discovered yet."

    lines: list[str] = []
    shown = 0
    visited: set[str] = set()

    roots = [node for node in graph.nodes if str(node).startswith("scan:")]
    roots = roots or [next(iter(graph.nodes))]

    def label(node_id: str) -> str:
        attrs = graph.nodes[node_id]
        kind = attrs.get("kind", "?")
        name = str(attrs.get("label", node_id))
        data = attrs.get("data") or {}
        extra = ""
        if kind == "endpoint":
            status = data.get("status")
            if status:
                extra = f" [{status}]"
        elif kind == "finding":
            extra = f" [{data.get('severity', '')}]"
        return f"{kind}: {name}{extra}"

    def walk(node_id: str, prefix: str, depth: int) -> None:
        nonlocal shown
        if node_id in visited or shown >= max_nodes or depth > 6:
            return
        visited.add(node_id)
        shown += 1
        lines.append(prefix + label(node_id))
        children = sorted(
            graph.successors(node_id), key=lambda n: (graph.nodes[n].get("kind", ""), n)
        )
        for child in children:
            walk(child, prefix + "  ", depth + 1)

    for root in roots:
        walk(root, "", 0)
    if shown >= max_nodes:
        lines.append(f"... truncated at {max_nodes} nodes")
    return "\n".join(lines)


def render_event_payload(payload: str, limit: int = 80) -> str:
    try:
        data = json.loads(payload or "{}")
    except json.JSONDecodeError:
        return ""
    parts = []
    for key in ("adapter", "tool", "value", "kind", "status_code", "warning", "error", "lines"):
        if key in data and data[key] not in (None, "", []):
            parts.append(f"{key}={str(data[key])[:limit]}")
    return "  ".join(parts)
