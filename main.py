#!/usr/bin/env python3
"""NEXUS — Database Management & SQL Intelligence Studio.

Entry point used by the launchers and PyInstaller.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

os.environ.setdefault("QT_AUTO_SCREEN_SCALE_FACTOR", "1")

from src.app import main as app_main  # noqa: E402


def run() -> int:
    return app_main()


if __name__ == "__main__":
    raise SystemExit(run())
