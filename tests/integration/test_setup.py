from __future__ import annotations

import yaml

from reconx.cli.setup_wizard import detect_tools, run_setup
from reconx.database.models import Scan
from reconx.database.session import session_scope


def test_non_interactive_setup_creates_env_and_database(
    tmp_path, settings, isolated_env, monkeypatch
):
    env = tmp_path / ".env"
    tools_cfg = tmp_path / "tools.yaml"
    code = run_setup(settings, interactive=False, env_path=env, tools_config_path=tools_cfg)
    assert code == 0
    assert env.is_file()
    assert "AI_ENABLED=false" in env.read_text()
    assert settings.workspace.db_path.is_file()


def test_setup_preserves_existing_env_keys(tmp_path, settings, isolated_env):
    env = tmp_path / ".env"
    env.write_text("AI_ENABLED=false\nCUSTOM_KEEP=yes\n", encoding="utf-8")
    run_setup(settings, interactive=False, env_path=env, tools_config_path=tmp_path / "tools.yaml")
    content = env.read_text()
    assert "CUSTOM_KEEP=yes" in content


def test_setup_does_not_delete_existing_database(tmp_path, settings, isolated_env):
    with session_scope(settings.database_url) as session:
        session.add(
            Scan(
                id="scan_existing_1",
                target="example.com",
                target_type="domain",
                scope_json="{}",
            )
        )
    run_setup(
        settings,
        interactive=False,
        env_path=tmp_path / ".env",
        tools_config_path=tmp_path / "t.yaml",
    )
    from reconx.database import repositories as repo

    assert repo.get_scan(settings.database_url, "scan_existing_1") is not None


def test_detect_tools_with_fake_binaries(fake_bin):
    tools = detect_tools()
    assert set(tools) == {
        "subfinder",
        "dnsx",
        "httpx",
        "waymore",
        "katana",
        "gowitness",
        "ffuf",
        "nuclei",
    }
    assert all(info["available"] for info in tools.values())


def test_custom_tool_paths_are_written(tmp_path, settings, isolated_env, monkeypatch):
    tools_cfg = tmp_path / "config" / "tools.yaml"
    tools_cfg.parent.mkdir()
    tools_cfg.write_text(
        "tools:\n  subfinder:\n    binary: /opt/custom/subfinder\n", encoding="utf-8"
    )

    import typer

    answers = iter(["/usr/local/bin/nuclei", "/usr/local/bin/nuclei"])
    monkeypatch.setattr(typer, "prompt", lambda *a, **k: next(answers))

    from reconx.cli.setup_wizard import customise_tool_paths

    customise_tool_paths({"subfinder": {}, "nuclei": {}}, tools_cfg)
    data = yaml.safe_load(tools_cfg.read_text())
    assert data["tools"]["subfinder"]["binary"] == "/usr/local/bin/nuclei"
    assert data["tools"]["nuclei"]["binary"] == "/usr/local/bin/nuclei"
