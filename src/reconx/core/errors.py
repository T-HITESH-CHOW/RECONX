"""Exception types shared across RECONX modules."""

from __future__ import annotations


class ReconxError(Exception):
    """Base class for all RECONX errors."""


class ConfigError(ReconxError):
    """Configuration is missing, unreadable or invalid."""


class ScopeError(ReconxError):
    """A target or asset violates the authorized scope."""


class ToolNotFoundError(ReconxError):
    """An external tool binary is not installed."""


class ToolExecutionError(ReconxError):
    """An external tool failed, timed out or produced unusable output."""


class DatabaseError(ReconxError):
    """Database connection or migration problem."""


class ApprovalRequired(ReconxError):
    """An operation needs explicit operator approval before it may run."""
