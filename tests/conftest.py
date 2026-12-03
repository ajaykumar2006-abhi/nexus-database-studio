"""Shared fixtures for the NEXUS test-suite."""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import pytest  # noqa: E402

from src.core.config import SettingsManager, build_paths  # noqa: E402
from src.database.introspection import read_schema  # noqa: E402
from src.database.metadata_store import MetadataStore  # noqa: E402
from src.services.sample_db import create_sample_database  # noqa: E402


@pytest.fixture(scope="session")
def application():
    """One offscreen QApplication for the whole session."""

    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    yield app


@pytest.fixture()
def paths(tmp_path: Path):
    return build_paths(tmp_path / "data")


@pytest.fixture()
def settings(paths) -> SettingsManager:
    return SettingsManager(paths)


@pytest.fixture()
def metadata(paths):
    store = MetadataStore(paths.metadata_db)
    yield store
    store.close()


@pytest.fixture()
def sample_db(paths) -> Path:
    return create_sample_database(paths.samples_dir / "nexus-sample.db")


@pytest.fixture()
def schema(sample_db):
    return read_schema(str(sample_db))


@pytest.fixture()
def ctx(paths, settings, metadata):
    from src.app import create_context

    return create_context(paths, settings, metadata)


@pytest.fixture()
def pump(application):
    """Process Qt events until ``predicate`` is true (or the timeout elapses)."""

    def _pump(predicate=None, timeout: float = 8.0) -> bool:
        deadline = time.time() + timeout
        while time.time() < deadline:
            application.processEvents()
            if predicate is None:
                return True
            if predicate():
                return True
            time.sleep(0.02)
        return predicate is None

    return _pump


@pytest.fixture()
def window(application, ctx):
    from src.app import APP_ROOT
    from src.ui import theme
    from src.ui.main_window import MainWindow

    theme.load_fonts(APP_ROOT / "assets")
    theme.apply_theme(application)
    win = MainWindow(ctx)
    win.resize(1400, 900)
    win.show()
    yield win
    win.close()
