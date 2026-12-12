"""Security invariants enforced by the test suite."""

from __future__ import annotations

import re
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
SRC = PROJECT_ROOT / "src" / "reconx"


def source_files() -> list[Path]:
    return sorted(SRC.rglob("*.py"))


def test_no_shell_true():
    for path in source_files():
        text = path.read_text(encoding="utf-8")
        assert "shell=True" not in text, path


def test_no_os_system_or_popen():
    for path in source_files():
        text = path.read_text(encoding="utf-8")
        assert "os.system(" not in text, path
        assert "os.popen" not in text, path


def test_no_eval_or_exec_of_strings():
    for path in source_files():
        text = path.read_text(encoding="utf-8")
        assert not re.search(r"(?<![\w.])eval\(", text), path
        assert not re.search(r"(?<![\w.])exec\(", text), path


def test_no_hardcoded_api_keys():
    pattern = re.compile(r"sk-or-v1-[A-Za-z0-9]{16,}")
    for path in list(source_files()) + list((PROJECT_ROOT / "config").rglob("*.yaml")):
        assert not pattern.search(path.read_text(encoding="utf-8")), path


def test_env_is_gitignored():
    gitignore = (PROJECT_ROOT / ".gitignore").read_text(encoding="utf-8")
    assert ".env" in gitignore.splitlines()


def test_run_py_stays_thin():
    lines = (PROJECT_ROOT / "run.py").read_text(encoding="utf-8").splitlines()
    assert len(lines) < 60
    assert "def main" in "\n".join(lines)


def test_active_tools_are_marked_requires_approval():
    from reconx.tools.specs import FFUF, NUCLEI

    assert FFUF.requires_approval and NUCLEI.requires_approval


def test_private_targets_blocked_by_default():
    from reconx.core.errors import ScopeError
    from reconx.scope.models import Scope

    scope = Scope.from_rules(["example.com"])
    assert scope.rules.allow_private is False
    for target in ("127.0.0.1", "10.0.0.1", "169.254.169.254"):
        try:
            scope.check_target(target)
        except ScopeError:
            continue
        raise AssertionError(f"{target} should be rejected")
