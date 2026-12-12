from __future__ import annotations

from reconx.core.enums import EventType
from reconx.core.events import Emitter, EventBus
from reconx.database import repositories as repo


def test_emit_persists_before_publishing(settings):
    scan = repo.create_scan(
        settings.database_url, "example.com", "domain", {"includes": ["example.com"]}
    )
    bus = EventBus()
    seen = []
    bus.add_listener(seen.append)
    emitter = Emitter(settings.database_url, scan.id, bus)
    emitter.emit(EventType.TOOL_STARTED, adapter="subfinder", target="example.com")
    assert len(seen) == 1
    stored = repo.list_events(settings.database_url, scan.id)
    assert len(stored) == 1
    assert stored[0].seq == 1
    assert stored[0].type == "TOOL_STARTED"


def test_sequence_is_monotonic(settings):
    scan = repo.create_scan(
        settings.database_url, "example.com", "domain", {"includes": ["example.com"]}
    )
    emitter = Emitter(settings.database_url, scan.id)
    for index in range(5):
        emitter.emit(EventType.TOOL_PROGRESS, lines=index)
    seqs = [event.seq for event in repo.list_events(settings.database_url, scan.id)]
    assert seqs == [1, 2, 3, 4, 5]


def test_subscriber_failure_does_not_break_publish(settings):
    scan = repo.create_scan(
        settings.database_url, "example.com", "domain", {"includes": ["example.com"]}
    )
    bus = EventBus()
    bus.add_listener(lambda event: (_ for _ in ()).throw(RuntimeError("boom")))
    emitter = Emitter(settings.database_url, scan.id, bus)
    event = emitter.emit(EventType.SCAN_STARTED)
    assert event.type == "SCAN_STARTED"


def test_event_payload_roundtrip(settings):
    scan = repo.create_scan(
        settings.database_url, "example.com", "domain", {"includes": ["example.com"]}
    )
    emitter = Emitter(settings.database_url, scan.id)
    emitter.emit(EventType.ASSET_DISCOVERED, kind="subdomain", value="www.example.com")
    stored = repo.list_events(settings.database_url, scan.id)[0]
    assert repo.event_payload(stored)["value"] == "www.example.com"
