from __future__ import annotations

import json

import pytest
from sqlalchemy.exc import IntegrityError

from reconx.core.enums import AttemptStatus, ScanStatus
from reconx.database import repositories as repo
from reconx.database.models import ExecutionAttempt
from reconx.database.session import init_db, migration_state, session_scope


def test_migrations_create_all_tables(settings):
    current, head = migration_state(settings.database_url)
    assert current is not None
    assert current == head
    assert settings.workspace.db_path.is_file()


def test_init_is_idempotent(settings):
    init_db(settings.database_url)
    init_db(settings.database_url)
    current, head = migration_state(settings.database_url)
    assert current == head


def test_scan_and_events_persist(settings):
    scan = repo.create_scan(
        settings.database_url,
        target="example.com",
        target_type="domain",
        scope={"includes": ["example.com"], "excludes": []},
        authorization_note="ticket-1",
    )
    assert scan.id.startswith("scan_")
    assert repo.get_scan(settings.database_url, scan.id).target == "example.com"
    first = repo.append_event(settings.database_url, scan.id, "SCAN_CREATED", payload={"a": 1})
    second = repo.append_event(settings.database_url, scan.id, "TOOL_STARTED", payload={"b": 2})
    assert first.seq == 1 and second.seq == 2
    events = repo.list_events(settings.database_url, scan.id)
    assert [e.type for e in events] == ["SCAN_CREATED", "TOOL_STARTED"]
    assert json.loads(events[1].payload_json) == {"b": 2}


def test_retry_creates_new_attempt_and_keeps_history(settings):
    scan = repo.create_scan(
        settings.database_url, "example.com", "domain", {"includes": ["example.com"]}
    )
    execution = repo.create_execution(
        settings.database_url, scan.id, "nuclei", "example.com", "assessment", ["nuclei", "-v"]
    )
    first = repo.create_attempt(settings.database_url, execution.id, 1, 60)
    repo.finish_attempt(
        settings.database_url,
        first.id,
        status=AttemptStatus.FAILED,
        exit_code=1,
        stdout_path=None,
        stderr_path=None,
        command_path=None,
        output_bytes=0,
        output_lines=0,
        truncated=False,
        error="boom",
    )
    repo.create_attempt(settings.database_url, execution.id, 2, 60)
    attempts = repo.list_attempts(settings.database_url, execution.id)
    assert [a.attempt_no for a in attempts] == [1, 2]
    assert attempts[0].error == "boom"
    assert attempts[1].status == AttemptStatus.RUNNING
    with pytest.raises(IntegrityError):
        with session_scope(settings.database_url) as session:
            session.add(ExecutionAttempt(execution_id=execution.id, attempt_no=2, timeout_s=1))


def test_asset_upsert_is_idempotent(settings):
    scan = repo.create_scan(
        settings.database_url, "example.com", "domain", {"includes": ["example.com"]}
    )
    repo.upsert_asset(settings.database_url, scan.id, "subdomain", "www.example.com", data={"a": 1})
    repo.upsert_asset(settings.database_url, scan.id, "subdomain", "www.example.com", data={"b": 2})
    assets = repo.list_assets(settings.database_url, scan.id)
    assert len(assets) == 1
    assert json.loads(assets[0].data_json) == {"a": 1, "b": 2}


def test_endpoint_fingerprint_dedupes(settings):
    scan = repo.create_scan(
        settings.database_url, "example.com", "domain", {"includes": ["example.com"]}
    )
    repo.upsert_endpoint(settings.database_url, scan.id, "https://example.com/a", method="GET")
    repo.upsert_endpoint(settings.database_url, scan.id, "https://example.com/a", method="GET")
    assert len(repo.list_endpoints(settings.database_url, scan.id)) == 1


def test_findings_require_review_status(settings):
    scan = repo.create_scan(
        settings.database_url, "example.com", "domain", {"includes": ["example.com"]}
    )
    finding = repo.upsert_finding(
        settings.database_url,
        scan.id,
        source="nuclei",
        title="x",
        target="https://example.com",
        severity="high",
    )
    assert finding.status == "observed"


def test_approval_decision_is_final(settings):
    scan = repo.create_scan(
        settings.database_url, "example.com", "domain", {"includes": ["example.com"]}
    )
    approval = repo.create_approval(
        settings.database_url,
        scan.id,
        kind="intense_tool",
        title="nuclei",
        proposal={"tool": "nuclei"},
    )
    assert repo.decide_approval(settings.database_url, approval.id, "approved")
    assert not repo.decide_approval(settings.database_url, approval.id, "rejected")


def test_scan_status_and_counts(settings):
    scan = repo.create_scan(
        settings.database_url, "example.com", "domain", {"includes": ["example.com"]}
    )
    repo.set_scan_status(settings.database_url, scan.id, ScanStatus.RUNNING, started=True)
    counts = repo.scan_counts(settings.database_url, scan.id)
    assert counts["assets"] == 0
    assert counts["events"] == 0
    assert repo.get_scan_status(settings.database_url, scan.id) == "running"
