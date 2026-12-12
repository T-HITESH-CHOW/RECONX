"""Controlled vocabulary used across the database and the event system."""

from __future__ import annotations

from enum import StrEnum


class ScanStatus(StrEnum):
    INITIALIZED = "initialized"
    RUNNING = "running"
    PAUSED = "paused"
    AWAITING_APPROVAL = "awaiting_approval"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"

    @property
    def terminal(self) -> bool:
        return self in {ScanStatus.COMPLETED, ScanStatus.FAILED, ScanStatus.CANCELLED}


class ExecutionStatus(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    TIMED_OUT = "timed_out"
    SKIPPED = "skipped"
    CANCELLED = "cancelled"
    AWAITING_APPROVAL = "awaiting_approval"


class AttemptStatus(StrEnum):
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    TIMED_OUT = "timed_out"
    CANCELLED = "cancelled"


class ApprovalStatus(StrEnum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    MODIFIED = "modified"


class ApprovalKind(StrEnum):
    INTENSE_TOOL = "intense_tool"
    AI_PROPOSAL = "ai_proposal"
    RETRY = "retry"


class FindingStatus(StrEnum):
    OBSERVED = "observed"
    SUSPECTED = "suspected"
    CONFIRMED = "confirmed"
    FALSE_POSITIVE = "false_positive"
    ACCEPTED_RISK = "accepted_risk"


class AssetKind(StrEnum):
    DOMAIN = "domain"
    SUBDOMAIN = "subdomain"
    IP = "ip"
    SERVICE = "service"
    TECHNOLOGY = "technology"
    CERTIFICATE = "certificate"


class EventType(StrEnum):
    SCAN_CREATED = "SCAN_CREATED"
    SCAN_STARTED = "SCAN_STARTED"
    SCAN_PAUSED = "SCAN_PAUSED"
    SCAN_RESUMED = "SCAN_RESUMED"
    SCAN_CANCELLED = "SCAN_CANCELLED"
    SCAN_COMPLETED = "SCAN_COMPLETED"
    SCAN_FAILED = "SCAN_FAILED"
    TOOL_QUEUED = "TOOL_QUEUED"
    TOOL_STARTED = "TOOL_STARTED"
    TOOL_PROGRESS = "TOOL_PROGRESS"
    TOOL_WARNING = "TOOL_WARNING"
    TOOL_COMPLETED = "TOOL_COMPLETED"
    TOOL_FAILED = "TOOL_FAILED"
    TOOL_SKIPPED = "TOOL_SKIPPED"
    TOOL_TIMED_OUT = "TOOL_TIMED_OUT"
    ASSET_DISCOVERED = "ASSET_DISCOVERED"
    ENDPOINT_DISCOVERED = "ENDPOINT_DISCOVERED"
    EVIDENCE_WRITTEN = "EVIDENCE_WRITTEN"
    AI_ANALYSIS_STARTED = "AI_ANALYSIS_STARTED"
    AI_ANALYSIS_COMPLETED = "AI_ANALYSIS_COMPLETED"
    AI_PROPOSAL_CREATED = "AI_PROPOSAL_CREATED"
    APPROVAL_REQUIRED = "APPROVAL_REQUIRED"
    APPROVAL_GRANTED = "APPROVAL_GRANTED"
    APPROVAL_REJECTED = "APPROVAL_REJECTED"
    APPROVAL_MODIFIED = "APPROVAL_MODIFIED"
    RETRY_STARTED = "RETRY_STARTED"
