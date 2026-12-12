"""Cross-platform workspace path handling."""

from __future__ import annotations

import os
import sys
from pathlib import Path

APP_NAME = "reconx"


def is_windows() -> bool:
    return os.name == "nt"


def default_data_dir() -> Path:
    """Return the platform data directory for RECONX."""
    if is_windows():
        base = os.environ.get("APPDATA")
        root = Path(base) if base else Path.home() / "AppData" / "Roaming"
        return root / APP_NAME
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / APP_NAME
    base = os.environ.get("XDG_DATA_HOME")
    root = Path(base) if base else Path.home() / ".local" / "share"
    return root / APP_NAME


def project_root() -> Path:
    """Return the source checkout root (the directory that holds config/)."""
    return Path(__file__).resolve().parents[3]


def package_config_dir() -> Path:
    """Return the bundled default config directory."""
    return Path(__file__).resolve().parent


class Workspace:
    """Owns the directory layout for scans, artifacts, reports and logs."""

    SUBDIRS = ("artifacts", "screenshots", "reports", "logs", "tmp")

    def __init__(self, root: Path | str) -> None:
        self.root = Path(root).expanduser().resolve()

    def ensure(self) -> Workspace:
        self.root.mkdir(parents=True, exist_ok=True)
        for name in self.SUBDIRS:
            (self.root / name).mkdir(parents=True, exist_ok=True)
        return self

    @property
    def db_path(self) -> Path:
        return self.root / "reconx.db"

    @property
    def artifacts_dir(self) -> Path:
        return self.root / "artifacts"

    @property
    def screenshots_dir(self) -> Path:
        return self.root / "screenshots"

    @property
    def reports_dir(self) -> Path:
        return self.root / "reports"

    @property
    def logs_dir(self) -> Path:
        return self.root / "logs"

    @property
    def tmp_dir(self) -> Path:
        return self.root / "tmp"

    def is_writable(self) -> bool:
        try:
            self.ensure()
            probe = self.tmp_dir / ".write_probe"
            probe.write_text("ok", encoding="utf-8")
            probe.unlink()
            return True
        except OSError:
            return False

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"Workspace({self.root})"
