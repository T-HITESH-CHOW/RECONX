"""Execution timeline renderer."""

from __future__ import annotations

from reconx.database.models import ExecutionEvent
from reconx.visualization.render import render_event_payload


def render_timeline(events: list[ExecutionEvent], limit: int = 200) -> str:
    if not events:
        return "No events recorded."
    lines: list[str] = []
    for event in events[-limit:]:
        stamp = event.ts.strftime("%H:%M:%S") if event.ts else "--:--:--"
        payload = render_event_payload(event.payload_json)
        suffix = f"  {payload}" if payload else ""
        lines.append(f"{stamp}  {event.type:<22}{suffix}")
    return "\n".join(lines)
