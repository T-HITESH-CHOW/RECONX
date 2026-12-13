"""Tests for the CI security guard."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]


def load_guard():
    spec = importlib.util.spec_from_file_location(
        "ci_security", REPO_ROOT / "tools" / "ci_security.py"
    )
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    sys.modules["ci_security"] = module
    spec.loader.exec_module(module)
    return module


def write(root: Path, name: str, text: str) -> Path:
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def test_clean_tree_passes(tmp_path):
    guard = load_guard()
    write(tmp_path, "src/reconx/app.py", "def run():\n    return 1\n")
    write(tmp_path, "README.md", "Example key: sk-or-v1-...\n")
    assert guard.run(tmp_path) == []


def test_openrouter_key_is_detected(tmp_path, monkeypatch):
    guard = load_guard()
    fake = "sk-or-v1-" + "a1b2c3d4" * 4
    write(tmp_path, "src/reconx/leak.py", f'KEY = "{fake}"\n')
    findings = guard.run(tmp_path)
    assert [finding.rule for finding in findings] == ["openrouter-key"]
    assert findings[0].path == "src/reconx/leak.py"


def test_github_and_aws_tokens_are_detected(tmp_path):
    guard = load_guard()
    write(tmp_path, "config/one.yaml", "token: ghp_" + "Z" * 36 + "\n")
    write(tmp_path, "config/two.yaml", "key: AKIA" + "Q" * 16 + "\n")
    rules = sorted(finding.rule for finding in guard.run(tmp_path))
    assert rules == ["aws-access-key", "github-token"]


def test_private_key_block_is_detected(tmp_path):
    guard = load_guard()
    # Build the header at run time so this file is not itself a finding.
    header = "-----BEGIN " + "OPENSSH PRIVATE KEY" + "-----"
    write(tmp_path, "deploy/id_rsa", header + "\nabc\n")
    rules = [finding.rule for finding in guard.run(tmp_path)]
    assert rules == ["private-key"]


def test_untracked_files_are_scanned(tmp_path):
    guard = load_guard()
    git(tmp_path, "init", "-q")
    fake = "ghp_" + "Y" * 36
    write(tmp_path, "new_module.py", f'TOKEN = "{fake}"\n')
    rules = [finding.rule for finding in guard.run(tmp_path)]
    assert rules == ["github-token"]


def test_allowlisted_placeholder_is_ignored(tmp_path):
    guard = load_guard()
    fake = "sk-or-v1-" + "b" * 32
    write(tmp_path, ".env.example", f"OPENROUTER_API_KEY={fake}\n")
    write(tmp_path, "src/reconx/key.py", f'KEY = "{fake}"\n')
    findings = guard.run(tmp_path)
    assert [finding.path for finding in findings] == ["src/reconx/key.py"]


def test_unsafe_shell_constructs_are_detected(tmp_path):
    guard = load_guard()
    write(tmp_path, "src/reconx/bad.py", "import subprocess\nsubprocess.run(cmd, shell=True)\n")
    files = list(tmp_path.rglob("*.py"))
    assert [finding.rule for finding in guard.scan_unsafe_shell(files, tmp_path)] == ["shell-true"]
    assert guard.scan_secrets(files, tmp_path) == []


def test_cli_fails_on_secret_and_hides_value(tmp_path, capsys):
    guard = load_guard()
    fake = "sk-or-v1-" + "c" * 40
    write(tmp_path, "src/reconx/leak.py", f'KEY = "{fake}"\n')
    code = guard.main(["--root", str(tmp_path)])
    captured = capsys.readouterr()
    assert code == 1
    assert "openrouter-key" in captured.out
    assert fake not in captured.out
    assert fake not in captured.err


def test_cli_passes_on_clean_tree(tmp_path, capsys):
    guard = load_guard()
    write(tmp_path, "src/reconx/app.py", "VALUE = 1\n")
    code = guard.main(["--root", str(tmp_path)])
    captured = capsys.readouterr()
    assert code == 0
    assert "no secrets" in captured.out


def git(root: Path, *args: str) -> None:
    import subprocess

    subprocess.run(["git", *args], cwd=root, check=True, capture_output=True)


def test_cli_rejects_tracked_env_file(tmp_path, capsys):
    guard = load_guard()
    write(tmp_path, ".env", "OPENROUTER_API_KEY=\n")
    git(tmp_path, "init", "-q")
    git(tmp_path, "add", "-f", ".env")
    code = guard.main(["--root", str(tmp_path)])
    captured = capsys.readouterr()
    assert code == 1
    assert "tracked by git" in captured.out


def test_cli_allows_local_untracked_env_file(tmp_path, capsys):
    guard = load_guard()
    write(tmp_path, ".env", "OPENROUTER_API_KEY=\n")
    write(tmp_path, ".gitignore", ".env\n")
    git(tmp_path, "init", "-q")
    git(tmp_path, "add", ".gitignore")
    code = guard.main(["--root", str(tmp_path)])
    captured = capsys.readouterr()
    assert code == 0, captured.out


def test_repository_itself_passes():
    guard = load_guard()
    assert guard.run(REPO_ROOT) == []


def test_untracked_directory_is_walked_without_git(tmp_path):
    guard = load_guard()
    write(tmp_path, "notes/todo.txt", "nothing\n")
    assert [p.name for p in guard.tracked_files(tmp_path)] == ["todo.txt"]
