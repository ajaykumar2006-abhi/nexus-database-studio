"""Open-database workspace management shared by every NEXUS screen."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QObject, Signal

from ..core.config import AppPaths, SettingsManager
from ..core.logging_setup import get_logger
from ..core.models import DbWorkspace
from ..database.introspection import read_schema
from ..security.guard import DatabaseValidationError, validate_database_file
from .sample_db import create_sample_database

log = get_logger("workspace")


class WorkspaceManager(QObject):
    """Owns the set of open databases and the active selection."""

    changed = Signal()
    activeChanged = Signal(object)
    errorOccurred = Signal(str)

    def __init__(self, settings: SettingsManager, paths: AppPaths, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._settings = settings
        self._paths = paths
        self._workspaces: list[DbWorkspace] = []
        self._active_path: str | None = None

    # ------------------------------------------------------------------ state
    @property
    def active(self) -> DbWorkspace | None:
        if self._active_path is None:
            return None
        for workspace in self._workspaces:
            if workspace.path == self._active_path:
                return workspace
        return None

    def all(self) -> list[DbWorkspace]:
        return list(self._workspaces)

    def find(self, path: str) -> DbWorkspace | None:
        resolved = str(Path(path).resolve())
        for workspace in self._workspaces:
            if workspace.path == resolved:
                return workspace
        return None

    # -------------------------------------------------------------------- open
    def open(self, path: str | Path, *, activate: bool = True) -> DbWorkspace:
        file_path = Path(path).expanduser().resolve()
        existing = self.find(str(file_path))
        if existing is not None:
            if activate:
                self.set_active(existing.path)
            return existing
        try:
            validate_database_file(file_path)
            schema = read_schema(str(file_path))
        except DatabaseValidationError as exc:
            self.errorOccurred.emit(str(exc))
            raise
        workspace = DbWorkspace(path=str(file_path), schema=schema)
        self._workspaces.append(workspace)
        self._settings.add_recent(str(file_path))
        log.info("opened %s (%s tables)", workspace.path, schema.table_count)
        if activate or self._active_path is None:
            self._active_path = workspace.path
            self.activeChanged.emit(workspace)
        self.changed.emit()
        return workspace

    def open_sample(self) -> DbWorkspace:
        target = self._paths.samples_dir / "nexus-sample-retail.db"
        create_sample_database(target)
        return self.open(target, activate=True)

    def close(self, path: str) -> None:
        resolved = str(Path(path).resolve())
        self._workspaces = [workspace for workspace in self._workspaces if workspace.path != resolved]
        if self._active_path == resolved:
            self._active_path = self._workspaces[0].path if self._workspaces else None
            self.activeChanged.emit(self.active)
        self.changed.emit()

    def close_all(self) -> None:
        self._workspaces.clear()
        self._active_path = None
        self.activeChanged.emit(None)
        self.changed.emit()

    def set_active(self, path: str) -> None:
        resolved = str(Path(path).resolve())
        if self.find(resolved) is None:
            return
        self._active_path = resolved
        self.activeChanged.emit(self.active)
        self.changed.emit()

    def refresh(self, path: str | None = None) -> None:
        targets = [path] if path else [workspace.path for workspace in self._workspaces]
        for target in targets:
            workspace = self.find(target)
            if workspace is None:
                continue
            try:
                workspace.schema = read_schema(workspace.path)
            except Exception as exc:  # pragma: no cover - file may have vanished
                log.warning("refresh failed for %s: %s", target, exc)
                self.errorOccurred.emit(f"Could not refresh {target}: {exc}")
        self.changed.emit()
