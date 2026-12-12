#!/usr/bin/env python3
"""Thin launcher for RECONX.

All application logic lives in the ``reconx`` package. This file only makes
``python run.py`` work from a source checkout that has not been installed.
"""

from __future__ import annotations

import sys
from pathlib import Path


def _bootstrap() -> None:
    """Put ``src`` on sys.path when the package is not installed."""
    try:
        import reconx  # noqa: F401
    except ModuleNotFoundError:
        src = Path(__file__).resolve().parent / "src"
        if not src.is_dir():
            raise SystemExit(
                "RECONX is not installed and the src/ directory is missing. "
                "Run: pip install -r requirements.txt"
            ) from None
        sys.path.insert(0, str(src))


def main() -> None:
    _bootstrap()
    from reconx.cli.app import main as cli_main

    cli_main()


if __name__ == "__main__":
    main()
