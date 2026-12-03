"""Workspace screen: open databases, recent files and sample data."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ...core.models import DbWorkspace
from .. import theme
from ..context import AppContext
from ..widgets.panels import Chip, EmptyState, make_button

WELCOME_SQL = """-- Welcome to NEXUS. Open a database to begin.
-- Every query runs through a read-only guard: no writes, no ATTACH,
-- no extension loading, a row cap and a timeout.
SELECT 'open a database to get started' AS status;"""


class DatabaseCard(QFrame):
    """Card describing one open database."""

    def __init__(self, workspace: DbWorkspace, active: bool, ctx: AppContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.workspace = workspace
        self._ctx = ctx
        self.setObjectName("Panel")
        self.setMinimumHeight(110)
        self.setMaximumHeight(172)
        if active:
            self.setStyleSheet(
                "QFrame#Panel { border: 1px solid #6554C0; background-color: #FCFBFF; border-radius: 6px; }"
            )
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(6)

        top = QHBoxLayout()
        name = QLabel(workspace.name)
        name.setStyleSheet(f"color: {theme.INK}; font-size: 15px; font-weight: 600; background: transparent;")
        top.addWidget(name)
        top.addStretch(1)
        chip = Chip("active", "indigo") if active else Chip("open", "neutral")
        top.addWidget(chip)
        layout.addLayout(top)

        path_label = QLabel(workspace.path)
        path_label.setObjectName("Mono")
        path_label.setWordWrap(True)
        layout.addWidget(path_label)

        stats = QHBoxLayout()
        stats.setSpacing(16)
        for label, value in (
            ("tables", str(len(workspace.schema.tables))),
            ("views", str(len(workspace.schema.views))),
            ("rows", f"{workspace.schema.total_rows():,}"),
            ("size", f"{workspace.size / 1024 / 1024:.1f} MB"),
        ):
            block = QVBoxLayout()
            block.setSpacing(0)
            key = QLabel(label.upper())
            key.setObjectName("SectionTitle")
            val = QLabel(value)
            val.setObjectName("Mono")
            block.addWidget(key)
            block.addWidget(val)
            stats.addLayout(block)
        stats.addStretch(1)
        layout.addLayout(stats)

        actions = QHBoxLayout()
        open_button = make_button("Open studio", quiet=True, icon="query")
        preview_button = make_button("Schema", quiet=True, icon="schema")
        close_button = make_button("Close", quiet=True)
        actions.addWidget(open_button)
        actions.addWidget(preview_button)
        actions.addStretch(1)
        actions.addWidget(close_button)
        layout.addLayout(actions)

        open_button.clicked.connect(lambda: self._activate("studio"))
        preview_button.clicked.connect(lambda: self._activate("schema"))
        close_button.clicked.connect(lambda: ctx.workspaces.close(workspace.path))

    def _activate(self, target: str) -> None:
        self._ctx.workspaces.set_active(self.workspace.path)
        self._ctx.navigate(target)


class WorkspaceView(QWidget):
    title = "Workspace"
    subtitle = "Open SQLite databases, manage multiple sessions and start from sample data"
    key = "workspace"

    def __init__(self, ctx: AppContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.ctx = ctx
        self._cards: list[DatabaseCard] = []

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)

        header = QHBoxLayout()
        intro = QVBoxLayout()
        intro.setSpacing(2)
        title = QLabel("Workspace")
        title.setObjectName("PageTitle")
        hint = QLabel(
            "Databases are opened read-only. NEXUS validates each file, runs a quick integrity check "
            "and never modifies it."
        )
        hint.setObjectName("PageHint")
        hint.setWordWrap(True)
        intro.addWidget(title)
        intro.addWidget(hint)
        header.addLayout(intro, 1)
        self.open_button = make_button("Open database…", primary=True, icon="database")
        self.sample_button = make_button("Load sample database", quiet=True)
        self.refresh_button = make_button("Refresh", quiet=True, icon="refresh")
        header.addWidget(self.sample_button)
        header.addWidget(self.refresh_button)
        header.addWidget(self.open_button)
        layout.addLayout(header)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        body = QWidget()
        self.grid = QGridLayout(body)
        self.grid.setContentsMargins(0, 0, 6, 0)
        self.grid.setSpacing(12)
        self.grid.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.scroll.setWidget(body)
        layout.addWidget(self.scroll, 1)

        self.empty = EmptyState(
            "No databases open",
            "Open a SQLite file from disk, or load the bundled sample retail database to explore NEXUS.",
            "▤",
            action=make_button("Open database…", primary=True, icon="database"),
        )
        self.empty.findChildren(QPushButton)[0].clicked.connect(self.open_database_dialog)
        layout.addWidget(self.empty, 1)

        recent_panel = QFrame()
        recent_panel.setObjectName("Panel")
        recent_layout = QVBoxLayout(recent_panel)
        recent_layout.setContentsMargins(14, 12, 14, 12)
        recent_layout.setSpacing(6)
        recent_title = QLabel("RECENT DATABASES")
        recent_title.setObjectName("SectionTitle")
        recent_layout.addWidget(recent_title)
        self.recent_container = QWidget()
        self.recent_layout = QVBoxLayout(self.recent_container)
        self.recent_layout.setContentsMargins(0, 0, 0, 0)
        self.recent_layout.setSpacing(2)
        recent_layout.addWidget(self.recent_container)
        layout.addWidget(recent_panel)

        self.open_button.clicked.connect(self.open_database_dialog)
        self.sample_button.clicked.connect(self.load_sample)
        self.refresh_button.clicked.connect(self._refresh_workspaces)
        self.ctx.workspaces.changed.connect(self.refresh)
        self.ctx.workspaces.errorOccurred.connect(lambda message: self.ctx.notify(message, "red"))
        self.refresh()

    # --------------------------------------------------------------- actions
    def open_database_dialog(self) -> None:
        path, _filter = QFileDialog.getOpenFileName(
            self,
            "Open SQLite database",
            str(Path.home()),
            "SQLite databases (*.db *.sqlite *.sqlite3 *.db3);;All files (*)",
        )
        if not path:
            return
        try:
            self.ctx.workspaces.open(path)
            self.ctx.notify(f"Opened {Path(path).name}", "green")
            self.ctx.navigate("studio")
        except Exception as exc:
            self.ctx.notify(f"Could not open database: {exc}", "red")

    def load_sample(self) -> None:
        try:
            workspace = self.ctx.workspaces.open_sample()
        except Exception as exc:
            self.ctx.notify(f"Sample database failed: {exc}", "red")
            return
        self.ctx.notify(f"Sample database ready: {workspace.name}", "green")
        self.ctx.navigate("studio")

    # ---------------------------------------------------------------- render
    def on_show(self) -> None:
        self.refresh()

    def refresh(self) -> None:
        workspaces = self.ctx.workspaces.all()
        active = self.ctx.workspaces.active
        self.empty.setVisible(not workspaces)
        self.scroll.setVisible(bool(workspaces))
        while self.grid.count():
            item = self.grid.takeAt(0)
            widget = item.widget() if item else None
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()
        for index, workspace in enumerate(workspaces):
            card = DatabaseCard(workspace, active is not None and workspace.path == active.path, self.ctx)
            self.grid.addWidget(card, index // 2, index % 2)
        self._refresh_recent()

    def _refresh_workspaces(self) -> None:
        self.ctx.workspaces.refresh()
        self.refresh()
        self.ctx.notify("Schema metadata refreshed", "indigo")

    def _refresh_recent(self) -> None:
        while self.recent_layout.count():
            item = self.recent_layout.takeAt(0)
            widget = item.widget() if item else None
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()
        recent = [item for item in self.ctx.settings.get("recent_databases", []) if Path(item).exists()]
        if not recent:
            label = QLabel("No recent files yet.")
            label.setObjectName("Small")
            self.recent_layout.addWidget(label)
            return
        for path in recent[:6]:
            row = QWidget()
            row_layout = QHBoxLayout(row)
            row_layout.setContentsMargins(0, 2, 0, 2)
            name = QLabel(Path(path).name)
            name.setStyleSheet(f"color: {theme.INK}; font-size: 12px; background: transparent;")
            detail = QLabel(str(Path(path).parent))
            detail.setObjectName("Small")
            open_button = make_button("Open", quiet=True)
            open_button.clicked.connect(lambda _=False, p=path: self._open_recent(p))
            row_layout.addWidget(name)
            row_layout.addWidget(detail, 1)
            row_layout.addWidget(open_button)
            self.recent_layout.addWidget(row)

    def _open_recent(self, path: str) -> None:
        try:
            self.ctx.workspaces.open(path)
            self.ctx.navigate("studio")
        except Exception as exc:
            self.ctx.notify(f"Could not open {path}: {exc}", "red")


def default_sql() -> str:
    return WELCOME_SQL
