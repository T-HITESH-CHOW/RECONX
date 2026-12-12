from __future__ import annotations

import logging

from reconx.utils.logging import RedactionFilter, configure_logging
from reconx.utils.redact import is_sensitive_key, mask_secret, redact_text

# Built at runtime so the repository contains no key-shaped literal.
SECRET = "sk-or-" + "v1-" + "abcdef1234567890abcdef1234567890"


def test_redacts_openrouter_key():
    text = f"key is {SECRET}"
    assert SECRET not in redact_text(text)
    assert "REDACTED" in redact_text(text)


def test_redacts_bearer_and_header():
    assert "abc123def456" not in redact_text("Authorization: Bearer abc123def456ghi")
    assert "REDACTED" in redact_text("Authorization: Bearer abc123def456ghi")


def test_redacts_key_value_forms():
    for text in (
        'api_key="supersecretvalue"',
        "OPENROUTER_API_KEY=supersecretvalue",
        "token: supersecretvalue",
        "password=supersecretvalue",
    ):
        assert "supersecretvalue" not in redact_text(text), text


def test_mask_secret_keeps_only_edges():
    masked = mask_secret(SECRET)
    assert masked.startswith("sk-")
    assert masked.endswith(SECRET[-4:])
    assert len(masked) < len(SECRET)
    assert mask_secret("short") == "***REDACTED***"


def test_sensitive_key_detection():
    assert is_sensitive_key("api_key")
    assert is_sensitive_key("OPENROUTER_API_KEY")
    assert not is_sensitive_key("workspace")


def test_log_record_is_redacted():
    record = logging.LogRecord("test", logging.INFO, __file__, 1, "using %s", (SECRET,), None)
    RedactionFilter().filter(record)
    assert SECRET not in record.getMessage()


def test_configure_logging_handlers_have_filter():
    configure_logging("DEBUG")
    root = logging.getLogger()
    assert root.handlers
    assert any(any(isinstance(f, RedactionFilter) for f in h.filters) for h in root.handlers)
