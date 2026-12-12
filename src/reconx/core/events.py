"""Event system: typed events, an in-process bus and a DB-backed emitter."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime

from reconx.core.enums import EventType
from reconx.database.models import utcnow
from reconx.database.repositories import append_event


@dataclass(slots=True)
class Event:
    scan_id: str
    type: str
    seq: int
    ts: datetime
    execution_id: str | None = None
    attempt_id: int | None = None
    payload: dict = field(default_factory=dict)

    def as_dict(self) -> dict:
        return {
            "scan_id": self.scan_id,
            "type": self.type,
            "seq": self.seq,
            "ts": self.ts.isoformat() + "Z",
            "execution_id": self.execution_id,
            "attempt_id": self.attempt_id,
            "payload": self.payload,
        }


class EventBus:
    """Fan-out to async subscribers and sync callbacks.

    ``publish`` never blocks and never raises: a slow or broken consumer
    must not stop a scan.
    """

    def __init__(self) -> None:
        self._queues: set[asyncio.Queue[Event]] = set()
        self._listeners: list[Callable[[Event], None]] = []
        self._history: list[Event] = []
        self._history_limit = 500

    def subscribe(self, maxsize: int = 1000) -> asyncio.Queue[Event]:
        queue: asyncio.Queue[Event] = asyncio.Queue(maxsize=maxsize)
        self._queues.add(queue)
        return queue

    def unsubscribe(self, queue: asyncio.Queue[Event]) -> None:
        self._queues.discard(queue)

    def add_listener(self, callback: Callable[[Event], None]) -> None:
        self._listeners.append(callback)

    def publish(self, event: Event) -> None:
        self._history.append(event)
        if len(self._history) > self._history_limit:
            self._history = self._history[-self._history_limit :]
        for queue in list(self._queues):
            try:
                queue.put_nowait(event)
            except asyncio.QueueFull:
                pass
        for callback in list(self._listeners):
            try:
                callback(event)
            except Exception:  # noqa: BLE001 - listeners must not break scans
                continue

    @property
    def history(self) -> list[Event]:
        return list(self._history)


class Emitter:
    """Persists an event first, then publishes it. Ordering is guaranteed."""

    def __init__(self, database_url: str, scan_id: str, bus: EventBus | None = None) -> None:
        self.database_url = database_url
        self.scan_id = scan_id
        self.bus = bus or EventBus()

    def emit(
        self,
        event_type: EventType | str,
        *,
        execution_id: str | None = None,
        attempt_id: int | None = None,
        **payload: object,
    ) -> Event:
        row = append_event(
            self.database_url,
            self.scan_id,
            str(event_type),
            payload=dict(payload),
            execution_id=execution_id,
            attempt_id=attempt_id,
        )
        event = Event(
            scan_id=self.scan_id,
            type=row.type,
            seq=row.seq,
            ts=row.ts or utcnow(),
            execution_id=row.execution_id,
            attempt_id=row.attempt_id,
            payload=dict(payload),
        )
        self.bus.publish(event)
        return event
