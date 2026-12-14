from __future__ import annotations

import sys
from types import SimpleNamespace

from reconx.cli import app as app_module
from reconx.cli.app import root


def make_context():
    return SimpleNamespace(invoked_subcommand=None, obj={}, get_help=lambda: "help")


def test_first_launch_runs_setup_before_tui(monkeypatch):
    calls: list[str] = []
    monkeypatch.setattr(sys, "stdin", SimpleNamespace(isatty=lambda: True))
    monkeypatch.setattr("reconx.ai.onboarding.first_run_needed", lambda settings: True)
    monkeypatch.setattr(
        "reconx.cli.setup_wizard.run_setup",
        lambda settings, first_run=False: calls.append("setup") or 0,
    )
    monkeypatch.setattr(app_module, "_launch_tui", lambda settings: calls.append("tui"))
    root(make_context(), version=False, config=None)
    assert calls == ["setup", "tui"]


def test_later_launch_skips_setup(monkeypatch):
    calls: list[str] = []
    monkeypatch.setattr(sys, "stdin", SimpleNamespace(isatty=lambda: True))
    monkeypatch.setattr("reconx.ai.onboarding.first_run_needed", lambda settings: False)
    monkeypatch.setattr(
        "reconx.cli.setup_wizard.run_setup",
        lambda settings, first_run=False: calls.append("setup") or 0,
    )
    monkeypatch.setattr(app_module, "_launch_tui", lambda settings: calls.append("tui"))
    root(make_context(), version=False, config=None)
    assert calls == ["tui"]
