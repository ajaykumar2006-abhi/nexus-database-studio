"""Application bootstrap for NEXUS."""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

APP_ROOT = Path(__file__).resolve().parent.parent


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="nexus", description="NEXUS — SQLite management & SQL intelligence studio")
    parser.add_argument("--data-dir", type=Path, default=None, help="override the per-user data directory")
    parser.add_argument("--open", dest="database", type=Path, default=None, help="open a SQLite database on launch")
    parser.add_argument("--sample", action="store_true", help="open the bundled sample database on launch")
    parser.add_argument("--reset-settings", action="store_true", help="restore defaults before starting")
    parser.add_argument("--benchmark", action="store_true", help="measure real startup/query timings and exit")
    parser.add_argument("--version", action="store_true", help="print the version and exit")
    return parser.parse_args(argv)


def bootstrap(paths_override: Path | None = None):
    """Create paths, logging, settings and the metadata database."""

    from .core.config import SettingsManager, build_paths
    from .core.logging_setup import configure_logging
    from .database.metadata_store import MetadataStore

    started = time.perf_counter()
    paths = build_paths(paths_override)
    configure_logging(paths.log_dir)
    settings = SettingsManager(paths)
    metadata = MetadataStore(paths.metadata_db)
    return paths, settings, metadata, started


def create_context(paths, settings, metadata):
    """Wire services and callbacks into an :class:`AppContext`."""

    from .services.nl_assist import NaturalLanguageAssistant
    from .services.query_service import QueryService
    from .services.workspace import WorkspaceManager
    from .ui.context import AppContext

    workspaces = WorkspaceManager(settings, paths)
    queries = QueryService(settings)
    assistant = NaturalLanguageAssistant()
    workspaces.activeChanged.connect(lambda workspace: assistant.set_schema(workspace.schema if workspace else None))
    return AppContext(
        settings=settings,
        paths=paths,
        workspaces=workspaces,
        metadata=metadata,
        queries=queries,
        assistant=assistant,
        notify=lambda message, tone="indigo": None,
        navigate=lambda key: None,
        studio_open_sql=lambda sql, title=None: None,
    )


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)

    from .core.config import APP_NAME, APP_SUBTITLE, APP_VERSION

    if args.version:
        print(APP_VERSION)
        return 0

    paths, settings, metadata, started = bootstrap(args.data_dir)
    if args.reset_settings:
        settings.reset()

    from PySide6.QtCore import Qt
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtWidgets import QApplication, QMessageBox

    QGuiApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication.instance() or QApplication(sys.argv[:1])
    app.setApplicationName(APP_NAME)
    app.setApplicationDisplayName(f"{APP_NAME} — {APP_SUBTITLE}")
    app.setOrganizationName("NEXUS Studio")
    app.setApplicationVersion(APP_VERSION)

    from .ui import theme
    from .ui.main_window import MainWindow

    theme.load_fonts(APP_ROOT / "assets")
    theme.apply_theme(app)
    app.setWindowIcon(theme.app_icon())

    ctx = create_context(paths, settings, metadata)
    try:
        window = MainWindow(ctx)
    except Exception as exc:  # pragma: no cover - fatal startup guard
        import traceback

        traceback.print_exc()
        QMessageBox.critical(None, f"{APP_NAME} failed to start", f"Unexpected startup error:\n{exc}")
        return 1

    if args.database is not None:
        try:
            ctx.workspaces.open(args.database)
        except Exception as exc:
            QMessageBox.warning(window, "Could not open database", str(exc))
    elif args.sample:
        try:
            ctx.workspaces.open_sample()
        except Exception as exc:  # pragma: no cover - sample generation failure
            QMessageBox.warning(window, "Sample database failed", str(exc))
    elif settings.get("reopen_last_workspace") and ctx.workspaces.active is None:
        recent = [item for item in settings.get("recent_databases", []) if Path(item).exists()]
        if recent:
            try:
                ctx.workspaces.open(recent[0])
            except Exception:
                pass

    window.show()
    ready_ms = (time.perf_counter() - started) * 1000.0

    if args.benchmark:
        from .services.benchmarks import run_benchmark

        print(run_benchmark(window, ready_ms, paths, settings, metadata, ctx))
        window.close()
        return 0

    exit_code = app.exec()
    try:
        metadata.close()
    except Exception:
        pass
    return int(exit_code)


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
