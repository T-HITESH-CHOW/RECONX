from __future__ import annotations

from pathlib import Path

import pytest

from reconx.core.errors import ScopeError
from reconx.scope.file import load_scope_file


def write(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "scope.txt"
    path.write_text(text, encoding="utf-8")
    return path


def test_parses_includes_excludes_and_comments(tmp_path):
    path = write(
        tmp_path,
        "# comment\n\nexample.com\n*.example.org\n!admin.example.com  # inline\n10.10.0.0/24\n",
    )
    includes, excludes = load_scope_file(path)
    assert includes == ["example.com", "*.example.org", "10.10.0.0/24"]
    assert excludes == ["admin.example.com"]


def test_missing_file(tmp_path):
    with pytest.raises(ScopeError, match="not found"):
        load_scope_file(tmp_path / "nope.txt")


def test_empty_includes(tmp_path):
    with pytest.raises(ScopeError, match="no inclusion"):
        load_scope_file(write(tmp_path, "# only comments\n!x.example.com\n"))


def test_whitespace_rule_rejected(tmp_path):
    with pytest.raises(ScopeError, match="whitespace"):
        load_scope_file(write(tmp_path, "example.com evil.test\n"))


def test_blank_exclusion_rejected(tmp_path):
    with pytest.raises(ScopeError, match="empty exclusion"):
        load_scope_file(write(tmp_path, "example.com\n!\n"))


def test_shipped_example_file_is_valid():
    path = Path(__file__).resolve().parents[2] / "examples" / "scope.txt"
    includes, excludes = load_scope_file(path)
    assert "example.com" in includes
    assert "admin.example.com" in excludes
