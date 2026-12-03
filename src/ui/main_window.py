"""NEXUS main window: workspace shell, navigation, schema dock and command palette."""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QAction, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QMainWindow,
    QMessageBox,
    QSplitter,
    QStackedWidget,
    QStatusBar,
    QVBoxLayout,
    QWidget,
)

from ..core.config import APP_NAME, APP_SUBTITLE, APP_VERSION
from . import theme
from .context import AppContext
from .views.analytics import AnalyticsView
from .views.comparison import ComparisonView
from .views.history import HistoryView
from .views.results_explorer import ResultsExplorerView
from .views.schema_explorer import SchemaExplorerView
from .views.settings import SettingsView
from .views.studio import StudioView
from .views.workspace import WorkspaceView
from .widgets.panels import Chip, Panel, ToastHost, make_button
from .widgets.schema_tree import SchemaTree

VIEW_CLASSES = [
    WorkspaceView,
    StudioView,
    SchemaExplorerView,
    ResultsExplorerView,
    AnalyticsView,
    HistoryView,
    ComparisonView,
    SettingsView,
]

LEFT_PANEL_HIDDEN = {"settings", "history", "compare"}


class CommandPalette(QDialog):
    """Quick jump / action launcher (Ctrl+K)."""

    def __init__(self, window: MainWindow) -> None:
        super().__init__(window)
        self.window_ref = window
        self.setWindowFlag(Qt.WindowType.FramelessWindowHint, True)
        self.setModal(True)
        self.setFixedWidth(520)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)

        self.search = QLineEdit()
        self.search.setPlaceholderText("Jump to a screen or run a command…")
        layout.addWidget(self.search)
        self.list = QListWidget()
        self.list.setMinimumHeight(180)
        layout.addWidget(self.list)

        self._commands: list[tuple[str, str, object]] = []
        for index, view_class in enumerate(VIEW_CLASSES, start=1):
            self._commands.append(
                (f"Go to {view_class.title}", f"Ctrl+{index}", (lambda v=view_class: window.navigate(v.key)))
            )
        self._commands.extend(
            [
                ("Open database…", "Ctrl+O", window.open_database),
                ("Load sample database", "", window.load_sample),
                ("Refresh schema", "", window.refresh_schema),
                ("Run current query", "F5", window.run_query),
                ("Format current query", "Ctrl+Shift+F", window.format_query),
                ("New query tab", "Ctrl+T", window.new_query_tab),
                ("Save current query", "Ctrl+S", window.save_query),
                ("Toggle schema panel", "Ctrl+B", window.toggle_schema_panel),
                ("About NEXUS", "", window.show_about),
                ("Quit", "Ctrl+Q", window.close),
            ]
        )
        self.search.textChanged.connect(self._filter)
        self.list.itemActivated.connect(self._run)
        self.search.returnPressed.connect(self._run_current)
        self._filter("")
        self.search.setFocus()

    def _filter(self, text: str) -> None:
        needle = text.strip().lower()
        self.list.clear()
        for label, shortcut, callback in self._commands:
            if needle and needle not in label.lower():
                continue
            prefix = f"{shortcut}   " if shortcut else "        "
            item_text = f"{prefix}{label}"
            self.list.addItem(item_text)
            self.list.item(self.list.count() - 1).setData(Qt.ItemDataRole.UserRole, callback)
        if self.list.count():
            self.list.setCurrentRow(0)

    def _run_current(self) -> None:
        item = self.list.currentItem()
        if item is not None:
            self._run(item)

    def _run(self, item) -> None:
        callback = item.data(Qt.ItemDataRole.UserRole)
        self.accept()
        if callable(callback):
            callback()


class MainWindow(QMainWindow):
    def __init__(self, ctx: AppContext) -> None:
        super().__init__()
        self.ctx = ctx
        self.toasts = ToastHost(self)
        self.views: dict[str, QWidget] = {}
        self.nav_buttons: dict[str, object] = {}

        ctx.notify = self.notify
        ctx.navigate = self.navigate
        ctx.studio_open_sql = self.open_sql

        self.setWindowTitle(f"{APP_NAME} — {APP_SUBTITLE}")
        self.setMinimumSize(1024, 640)
        self._restore_window()

        central = QWidget()
        central_layout = QVBoxLayout(central)
        central_layout.setContentsMargins(0, 0, 0, 0)
        central_layout.setSpacing(0)

        central_layout.addWidget(self._build_top_bar())
        central_layout.addWidget(self._build_nav_bar())

        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        self.splitter.setChildrenCollapsible(False)
        self.splitter.addWidget(self._build_schema_panel())
        self.stack = QStackedWidget()
        for view_class in VIEW_CLASSES:
            view = view_class(ctx)
            view.setObjectName("ViewPage")
            self.views[view.key] = view
            self.stack.addWidget(view)
        container = QWidget()
        container_layout = QVBoxLayout(container)
        container_layout.setContentsMargins(16, 12, 16, 8)
        container_layout.addWidget(self.stack)
        self.splitter.addWidget(container)
        self.splitter.setStretchFactor(0, 0)
        self.splitter.setStretchFactor(1, 1)
        self.splitter.setSizes([270, 1100])
        central_layout.addWidget(self.splitter, 1)

        self.setCentralWidget(central)
        self._build_status_bar()
        self._build_menus()

        self.ctx.workspaces.changed.connect(self._sync_workspace_ui)
        self.ctx.workspaces.activeChanged.connect(lambda _ws: self._sync_workspace_ui())
        self.ctx.workspaces.errorOccurred.connect(lambda message: self.notify(message, "red"))
        self.ctx.settings.on_change(lambda _snapshot: self._after_settings())

        settings_view = self.views.get("settings")
        if isinstance(settings_view, SettingsView):
            settings_view.settingsApplied.connect(self._apply_settings)

        self._label_table_headers()
        self.navigate("workspace" if self.ctx.workspaces.active is None else "studio")
        self._sync_workspace_ui()

    # ------------------------------------------------------------------ chrome
    def _build_top_bar(self) -> QWidget:
        bar = QFrame()
        bar.setObjectName("TopBar")
        bar.setFixedHeight(52)
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(16, 0, 16, 0)
        layout.setSpacing(10)

        logo = QLabel()
        logo.setPixmap(theme.app_logo(34))
        layout.addWidget(logo)

        titles = QVBoxLayout()
        titles.setSpacing(0)
        name = QLabel(APP_NAME)
        name.setStyleSheet(f"color: {theme.INK}; font-size: 16px; font-weight: 700; letter-spacing: 2px;")
        subtitle = QLabel(APP_SUBTITLE)
        subtitle.setObjectName("Small")
        titles.addWidget(name)
        titles.addWidget(subtitle)
        layout.addLayout(titles)
        layout.addSpacing(14)
        self.active_chip = Chip("no database", "neutral")
        layout.addWidget(self.active_chip)
        layout.addStretch(1)

        self.palette_button = make_button("Search or jump  Ctrl+K", quiet=True, icon="search")
        self.palette_button.clicked.connect(self.open_palette)
        self.top_open_button = make_button("Open database", primary=True, icon="database")
        self.top_open_button.clicked.connect(self.open_database)
        layout.addWidget(self.palette_button)
        layout.addWidget(self.top_open_button)
        return bar

    def _build_nav_bar(self) -> QWidget:
        bar = QFrame()
        bar.setObjectName("NavBar")
        bar.setFixedHeight(44)
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(16, 6, 16, 6)
        layout.setSpacing(4)
        from PySide6.QtWidgets import QPushButton

        for index, view_class in enumerate(VIEW_CLASSES, start=1):
            button = QPushButton(view_class.title)
            button.setCheckable(True)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setToolTip(f"{view_class.subtitle}  (Ctrl+{index})")
            button.setStyleSheet(
                f"QPushButton {{ border: none; border-radius: 4px; padding: 6px 12px; background: transparent;"
                f" color: {theme.INK_SOFT}; font-size: 12px; font-weight: 500; }}"
                f"QPushButton:hover {{ background-color: {theme.INDIGO_SOFT}; color: {theme.INDIGO_DARK}; }}"
                f"QPushButton:checked {{ background-color: {theme.INDIGO_SOFT}; color: {theme.INDIGO_DARK};"
                " font-weight: 600; }"
            )
            button.clicked.connect(lambda _checked=False, key=view_class.key: self.navigate(key))
            layout.addWidget(button)
            self.nav_buttons[view_class.key] = button
        layout.addStretch(1)
        guard = Chip("read-only guard active", "green")
        guard.setToolTip("Every query runs through the SQLite read-only authorizer")
        layout.addWidget(guard)
        return bar

    def _build_schema_panel(self) -> QWidget:
        wrapper = QWidget()
        wrapper.setMinimumWidth(210)
        wrapper.setMaximumWidth(420)
        layout = QVBoxLayout(wrapper)
        layout.setContentsMargins(16, 12, 4, 8)
        layout.setSpacing(6)
        panel = Panel()
        heading_row = QHBoxLayout()
        heading = QLabel("SCHEMA")
        heading.setObjectName("SectionTitle")
        heading_row.addWidget(heading)
        heading_row.addStretch(1)
        self.schema_refresh = make_button("Refresh", quiet=True, icon="refresh")
        self.schema_refresh.setToolTip("Re-read the schema from disk (F6)")
        self.schema_refresh.clicked.connect(self.refresh_schema)
        heading_row.addWidget(self.schema_refresh)
        panel.layout().addLayout(heading_row)
        self.schema_tree = SchemaTree()
        self.schema_tree.previewRequested.connect(self._preview_table)
        self.schema_tree.queryRequested.connect(self._schema_query)
        self.schema_tree.tableSelected.connect(self._focus_table)
        panel.layout().addWidget(self.schema_tree, 1)
        layout.addWidget(panel, 1)
        self.schema_panel = wrapper
        return wrapper

    def _build_status_bar(self) -> None:
        bar = QStatusBar()
        bar.setSizeGripEnabled(False)
        self.status_db = QLabel("No database open")
        self.status_db.setObjectName("Small")
        self.status_limits = QLabel("")
        self.status_limits.setObjectName("Small")
        self.status_location = QLabel(f"{APP_NAME} {APP_VERSION} · local SQLite")
        self.status_location.setObjectName("Small")
        bar.addWidget(self.status_db)
        bar.addPermanentWidget(self.status_limits)
        bar.addPermanentWidget(self.status_location)
        self.setStatusBar(bar)

    def _build_menus(self) -> None:
        file_menu = self.menuBar().addMenu("&File")
        self._action(file_menu, "Open database…", "Ctrl+O", self.open_database)
        self._action(file_menu, "Load sample database", "", self.load_sample)
        self._action(file_menu, "Refresh schema", "F6", self.refresh_schema)
        file_menu.addSeparator()
        self._action(file_menu, "Close active database", "", self.close_database)
        self._action(file_menu, "Quit", "Ctrl+Q", self.close)

        query_menu = self.menuBar().addMenu("&Query")
        self._action(query_menu, "Run", "F5", self.run_query)
        self._action(query_menu, "Cancel running query", "Shift+F5", self.cancel_query)
        self._action(query_menu, "Format SQL", "Ctrl+Shift+F", self.format_query)
        query_menu.addSeparator()
        self._action(query_menu, "New tab", "Ctrl+T", self.new_query_tab)
        self._action(query_menu, "Save query…", "Ctrl+S", self.save_query)
        self._action(query_menu, "Ask offline assistant", "Ctrl+Shift+A", self.ask_assistant)

        view_menu = self.menuBar().addMenu("&View")
        for index, view_class in enumerate(VIEW_CLASSES, start=1):
            self._action(view_menu, view_class.title, f"Ctrl+{index}", lambda key=view_class.key: self.navigate(key))
        view_menu.addSeparator()
        self._action(view_menu, "Toggle schema panel", "Ctrl+B", self.toggle_schema_panel)
        self._action(view_menu, "Command palette", "Ctrl+K", self.open_palette)

        help_menu = self.menuBar().addMenu("&Help")
        self._action(help_menu, "About NEXUS", "", self.show_about)
        self._action(help_menu, "Security guard details", "", self.show_guard)

        QShortcut(QKeySequence("Ctrl+K"), self, self.open_palette)

    def _action(self, menu, text: str, shortcut: str, handler) -> QAction:
        action = QAction(text, self)
        if shortcut:
            action.setShortcut(QKeySequence(shortcut))
        action.triggered.connect(lambda _checked=False: handler())
        menu.addAction(action)
        return action

    # ------------------------------------------------------------- navigation
    def _label_table_headers(self) -> None:
        """Give tables, their headers and tab bars accessible names.

        Qt exposes header views and internal tab-bar buttons as separate
        accessible objects; without a name a screen reader announces only
        "table" or "button".
        """

        from PySide6.QtWidgets import QAbstractButton, QTableView, QTabWidget

        for view in self.findChildren(QTableView):
            header = view.horizontalHeader()
            if header is not None and not header.accessibleName():
                header.setAccessibleName(f"{view.accessibleName() or 'Data'} columns")
            vertical = view.verticalHeader()
            if vertical is not None and not vertical.accessibleName():
                vertical.setAccessibleName("Row numbers")
        for tabs in self.findChildren(QTabWidget):
            bar = tabs.tabBar()
            if bar is not None and not bar.accessibleName():
                bar.setAccessibleName(tabs.accessibleName() or "Tabs")
            for button in tabs.findChildren(QAbstractButton):
                if not button.accessibleName():
                    button.setAccessibleName("Close tab")
                    button.setToolTip("Close this tab")

    def navigate(self, key: str) -> None:
        view = self.views.get(key)
        if view is None:
            return
        self.stack.setCurrentWidget(view)
        for button_key, button in self.nav_buttons.items():
            button.setChecked(button_key == key)
        self.schema_panel.setVisible(key not in LEFT_PANEL_HIDDEN)
        if hasattr(view, "on_show"):
            view.on_show()
        self._sync_workspace_ui()

    def current_view(self) -> QWidget | None:
        return self.stack.currentWidget()

    def open_sql(self, sql: str, title: str | None = None) -> None:
        studio = self.views.get("studio")
        if isinstance(studio, StudioView):
            studio.open_sql(sql, title)
            self.navigate("studio")

    # ---------------------------------------------------------------- commands
    def notify(self, message: str, tone: str = "indigo") -> None:
        try:
            self.toasts.show(message, tone)
        except RuntimeError:
            pass

    def open_database(self) -> None:
        workspace_view = self.views.get("workspace")
        if isinstance(workspace_view, WorkspaceView):
            self.navigate("workspace")
            workspace_view.open_database_dialog()

    def load_sample(self) -> None:
        workspace_view = self.views.get("workspace")
        if isinstance(workspace_view, WorkspaceView):
            workspace_view.load_sample()

    def refresh_schema(self) -> None:
        workspace = self.ctx.workspaces.active
        if workspace is None:
            self.notify("Open a database first", "amber")
            return
        self.ctx.workspaces.refresh(workspace.path)
        self.notify("Schema refreshed", "indigo")

    def close_database(self) -> None:
        workspace = self.ctx.workspaces.active
        if workspace is None:
            return
        self.ctx.workspaces.close(workspace.path)
        self.notify(f"Closed {workspace.name}", "indigo")

    def run_query(self) -> None:
        studio = self.views.get("studio")
        if isinstance(studio, StudioView):
            self.navigate("studio")
            studio.run_current()

    def cancel_query(self) -> None:
        studio = self.views.get("studio")
        if isinstance(studio, StudioView):
            studio.cancel()

    def format_query(self) -> None:
        studio = self.views.get("studio")
        if isinstance(studio, StudioView):
            studio.format_current()

    def new_query_tab(self) -> None:
        studio = self.views.get("studio")
        if isinstance(studio, StudioView):
            self.navigate("studio")
            studio.new_tab("SELECT *\nFROM sqlite_master\nWHERE type = 'table'\nLIMIT 20;")

    def save_query(self) -> None:
        studio = self.views.get("studio")
        if isinstance(studio, StudioView):
            studio.save_current()

    def ask_assistant(self) -> None:
        studio = self.views.get("studio")
        if isinstance(studio, StudioView):
            self.navigate("studio")
            studio.ask()

    def toggle_schema_panel(self) -> None:
        self.schema_panel.setVisible(not self.schema_panel.isVisible())

    def open_palette(self) -> None:
        palette = CommandPalette(self)
        palette.exec()

    def show_about(self) -> None:
        QMessageBox.about(
            self,
            f"About {APP_NAME}",
            f"<b>{APP_NAME} {APP_VERSION}</b><br>{APP_SUBTITLE}<br><br>"
            "A local-first SQLite studio with a hardened read-only query path, "
            "schema introspection, pandas analytics and multi-format exports.<br><br>"
            "No network access, no telemetry, no cloud dependencies.",
        )

    def show_guard(self) -> None:
        from ..security.guard import guard_summary

        summary = guard_summary()
        details = "\n".join(f"{key}: {value}" for key, value in summary.items())
        QMessageBox.information(self, "Read-only security guard", details)

    # ---------------------------------------------------------------- helpers
    def _preview_table(self, table: str) -> None:
        name = table.replace('"', '""')
        self.open_sql(f'SELECT *\nFROM "{name}"\nLIMIT 100;', title=f"{table} preview")

    def _schema_query(self, request: str) -> None:
        if request.startswith("__describe__:"):
            table = request.split(":", 1)[1].replace('"', '""')
            self.open_sql(f'PRAGMA table_info("{table}");', title=f"{table} columns")
        elif request.startswith("__column__:"):
            _, table, column = request.split(":", 2)
            sql = (
                f'SELECT "{column.replace(chr(34), chr(34) * 2)}", COUNT(*) AS occurrences\n'
                f'FROM "{table.replace(chr(34), chr(34) * 2)}"\n'
                f"GROUP BY 1\nORDER BY occurrences DESC\nLIMIT 25;"
            )
            self.open_sql(sql, title=f"{column} values")
        else:
            name = request.replace('"', '""')
            self.open_sql(f'SELECT *\nFROM "{name}"\nLIMIT 100;', title=f"{request} preview")

    def _focus_table(self, _table: str) -> None:
        return

    def _sync_workspace_ui(self) -> None:
        workspace = self.ctx.workspaces.active
        settings = self.ctx.settings
        if workspace is None:
            self.active_chip.set_status("no database", "neutral")
            self.status_db.setText("No database open · open a SQLite file or load the sample database")
            self.schema_tree.set_empty("No database open")
        else:
            self.active_chip.set_status(f"{workspace.name} · {workspace.schema.table_count} tables", "indigo")
            self.status_db.setText(
                f"{workspace.path} · {workspace.schema.total_rows():,} rows · "
                f"{workspace.schema.file_size / 1024 / 1024:.1f} MB"
            )
            if self.schema_tree._schema is not workspace.schema:
                self.schema_tree.set_schema(workspace.schema)
        self.status_limits.setText(
            f"row cap {int(settings.get('max_rows', 5000)):,} · "
            f"timeout {int(settings.get('query_timeout_s', 15))} s · "
            f"{self.ctx.queries.active} running"
        )

    def _after_settings(self) -> None:
        self._sync_workspace_ui()
        studio = self.views.get("studio")
        if isinstance(studio, StudioView):
            studio.apply_settings()

    def _apply_settings(self) -> None:
        self._after_settings()

    # ------------------------------------------------------------------ window
    def _restore_window(self) -> None:
        window = self.ctx.settings.get("window", {}) or {}
        width = int(window.get("width", 1480))
        height = int(window.get("height", 940))
        self.resize(max(1180, width), max(760, height))
        if window.get("maximized"):
            self.showMaximized()

    def closeEvent(self, event) -> None:  # noqa: N802
        self.ctx.settings.update(
            {
                "window": {
                    "width": self.width(),
                    "height": self.height(),
                    "maximized": self.isMaximized(),
                },
                "splitter": {"left": self.splitter.sizes()[0] if self.splitter.sizes() else 270},
            }
        )
        studio = self.views.get("studio")
        if isinstance(studio, StudioView):
            studio.cancel()
        super().closeEvent(event)


__all__ = ["MainWindow", "CommandPalette", "QApplication", "QSize"]
