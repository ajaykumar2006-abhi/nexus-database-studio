"""SQL studio: tabbed editors, guarded execution and exportable results."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QAbstractButton,
    QComboBox,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QListWidget,
    QMenu,
    QSplitter,
    QTabWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from ...core.models import QueryHistoryEntry
from ...services.exports import ExportError, export_result
from ...services.query_service import format_sql, validate_sql
from .. import theme
from ..context import AppContext
from ..widgets.panels import Chip, Panel, make_button
from ..widgets.results_grid import ResultsGrid
from ..widgets.sql_editor import SqlEditor
from .workspace import default_sql


class AskDialog(QDialog):
    """Offline natural-language to SQL assistant dialog."""

    def __init__(self, ctx: AppContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.ctx = ctx
        self.setWindowTitle("Ask NEXUS — offline SQL assistant")
        self.setMinimumWidth(480)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(10)

        title = QLabel("Describe what you want to see")
        title.setStyleSheet(f"color: {theme.INK}; font-size: 14px; font-weight: 600;")
        note = QLabel(
            "Rule-based and fully offline: NEXUS matches table and column names from the open schema "
            "and shows the exact SQL before anything runs. Unsupported questions are reported, never guessed."
        )
        note.setWordWrap(True)
        note.setObjectName("Small")
        layout.addWidget(title)
        layout.addWidget(note)

        self.question = QTextEdit()
        self.question.setPlaceholderText("e.g. show 20 rows from customers")
        self.question.setFixedHeight(56)
        layout.addWidget(self.question)

        self.examples = QListWidget()
        self.examples.setMaximumHeight(150)
        for example in ctx.assistant.examples():
            self.examples.addItem(example)
        self.examples.itemClicked.connect(lambda item: self.question.setPlainText(item.text()))
        layout.addWidget(self.examples)

        action_row = QHBoxLayout()
        self.generate_button = make_button("Generate SQL", primary=True, icon="query")
        self.insert_button = make_button("Insert into editor", quiet=True)
        self.insert_button.setEnabled(False)
        action_row.addWidget(self.generate_button)
        action_row.addStretch(1)
        action_row.addWidget(self.insert_button)
        layout.addLayout(action_row)

        self.explanation = QLabel("")
        self.explanation.setWordWrap(True)
        self.explanation.setObjectName("Small")
        layout.addWidget(self.explanation)

        self.preview = QTextEdit()
        self.preview.setReadOnly(True)
        self.preview.setFont(theme.mono_font(12))
        self.preview.setFixedHeight(90)
        layout.addWidget(self.preview)

        self.generate_button.clicked.connect(self._generate)
        self.insert_button.clicked.connect(self._accept)

    def _generate(self) -> None:
        result = self.ctx.assistant.explain(self.question.toPlainText())
        if result.ok:
            self.explanation.setText(result.explanation)
            self.explanation.setStyleSheet(f"color: {theme.GREEN}; font-size: 11px;")
            self.preview.setPlainText(result.sql)
            self.insert_button.setEnabled(True)
        else:
            self.explanation.setText(result.explanation)
            self.explanation.setStyleSheet(f"color: {theme.AMBER}; font-size: 11px;")
            self.preview.setPlainText("")
            self.insert_button.setEnabled(False)

    def _accept(self) -> None:
        if self.preview.toPlainText().strip():
            self.accept()

    def sql(self) -> str:
        return self.preview.toPlainText()


class StudioView(QWidget):
    title = "SQL Studio"
    subtitle = "Write, validate and run read-only queries against the active database"
    key = "studio"

    def __init__(self, ctx: AppContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.ctx = ctx
        self._requests: dict[str, tuple[SqlEditor, str]] = {}
        self._last_sql = ""
        self._active_request: str | None = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)

        toolbar = QHBoxLayout()
        toolbar.setSpacing(6)
        self.db_combo = QComboBox()
        self.db_combo.setMinimumWidth(180)
        self.db_combo.setToolTip("Active database")
        toolbar.addWidget(QLabel("Database"))
        toolbar.addWidget(self.db_combo)
        toolbar.addSpacing(8)
        self.run_button = make_button("Run", primary=True, icon="play")
        self.run_button.setShortcut("F5")
        self.cancel_button = make_button("Cancel", quiet=True)
        self.cancel_button.setEnabled(False)
        self.format_button = make_button("Format", quiet=True)
        self.new_tab_button = make_button("New tab", quiet=True, icon="plus")
        toolbar.addWidget(self.run_button)
        toolbar.addWidget(self.cancel_button)
        toolbar.addWidget(self.format_button)
        self.status_chip = Chip("ready", "neutral")
        toolbar.addWidget(self.status_chip)
        toolbar.addStretch(1)
        self.ask_button = make_button("Ask (offline)", quiet=True)
        self.save_button = make_button("Save query", quiet=True)
        self.export_button = make_button("Export", quiet=True, icon="download")
        self.export_menu = QMenu(self)
        for fmt, label in (("csv", "CSV file…"), ("json", "JSON file…"), ("excel", "Excel workbook…"), ("pdf", "PDF report…")):
            action = self.export_menu.addAction(label)
            action.triggered.connect(lambda _checked=False, f=fmt: self.export(f))
        self.export_button.setMenu(self.export_menu)
        toolbar.addWidget(self.ask_button)
        toolbar.addWidget(self.save_button)
        toolbar.addWidget(self.export_button)
        layout.addLayout(toolbar)

        self.splitter = QSplitter(Qt.Orientation.Vertical)
        self.splitter.setChildrenCollapsible(False)

        editor_container = QWidget()
        editor_layout = QVBoxLayout(editor_container)
        editor_layout.setContentsMargins(0, 0, 0, 0)
        editor_layout.setSpacing(4)
        self.tabs = QTabWidget()
        self.tabs.setAccessibleName("Query tabs")
        self.tabs.tabBar().setAccessibleName("Query tabs")
        for button in self.tabs.findChildren(QAbstractButton):
            button.setAccessibleName("Close query tab")
            button.setToolTip("Close this query tab")
        self.tabs.setTabsClosable(True)
        self.tabs.setMovable(True)
        self.tabs.setDocumentMode(True)
        editor_layout.addWidget(self.tabs, 1)
        self.hint_bar = QLabel("")
        self.hint_bar.setObjectName("Small")
        self.hint_bar.setWordWrap(True)
        self.hint_bar.hide()
        editor_layout.addWidget(self.hint_bar)
        self.splitter.addWidget(editor_container)

        results_panel = Panel()
        results_panel.add_heading("Results")
        self.error_banner = QLabel("")
        self.error_banner.setWordWrap(True)
        self.error_banner.setStyleSheet(
            f"color: {theme.RED}; background-color: {theme.RED_SOFT}; border: 1px solid #EFC9CF;"
            "border-radius: 4px; padding: 7px 9px; font-family: 'JetBrains Mono'; font-size: 11px;"
        )
        self.error_banner.hide()
        results_panel.layout().addWidget(self.error_banner)
        self.results = ResultsGrid(page_size=int(ctx.settings.get("page_size", 100)))
        results_panel.layout().addWidget(self.results, 1)
        self.splitter.addWidget(results_panel)
        self.splitter.setStretchFactor(0, 3)
        self.splitter.setStretchFactor(1, 4)
        layout.addWidget(self.splitter, 1)

        self._validation_timer = QTimer(self)
        self._validation_timer.setSingleShot(True)
        self._validation_timer.setInterval(350)
        self._validation_timer.timeout.connect(self._validate_current)

        self.run_button.clicked.connect(self.run_current)
        self.cancel_button.clicked.connect(self.cancel)
        self.format_button.clicked.connect(self.format_current)
        self.new_tab_button.clicked.connect(lambda: self.new_tab())
        self.ask_button.clicked.connect(self.ask)
        self.save_button.clicked.connect(self.save_current)
        self.tabs.tabCloseRequested.connect(self.close_tab)
        self.tabs.currentChanged.connect(self._on_tab_changed)
        self.db_combo.currentIndexChanged.connect(self._on_db_combo)

        self.ctx.queries.startedQuery.connect(self._on_started)
        self.ctx.queries.resultReady.connect(self._on_result)
        self.ctx.queries.queryFailed.connect(self._on_failed)
        self.ctx.queries.cancelled.connect(self._on_cancelled)
        self.ctx.workspaces.activeChanged.connect(lambda _ws: self._sync_workspace())
        self.ctx.workspaces.changed.connect(self._sync_db_combo)

        self.new_tab(default_sql())
        self._sync_db_combo()

    # ------------------------------------------------------------------ tabs
    def _make_editor(self) -> SqlEditor:
        editor = SqlEditor(font_size=int(self.ctx.settings.get("editor_font_size", 13)))
        editor.runRequested.connect(self.run_current)
        editor.textChanged.connect(self._validation_timer.start)
        editor.set_schema(self._schema())
        editor.viewport().setCursor(Qt.CursorShape.IBeamCursor)
        return editor

    def new_tab(self, sql: str = "") -> SqlEditor:
        editor = self._make_editor()
        editor.set_sql(sql)
        index = self.tabs.addTab(editor, f"Query {self.tabs.count() + 1}")
        self.tabs.setCurrentIndex(index)
        editor.setFocus()
        return editor

    def close_tab(self, index: int) -> None:
        if self.tabs.count() <= 1:
            editor = self.current_editor()
            if editor is not None:
                editor.set_sql("")
            return
        widget = self.tabs.widget(index)
        self.tabs.removeTab(index)
        if widget is not None:
            widget.deleteLater()

    def current_editor(self) -> SqlEditor | None:
        widget = self.tabs.currentWidget()
        return widget if isinstance(widget, SqlEditor) else None

    def _on_tab_changed(self, _index: int) -> None:
        self._validate_current()
        self.error_banner.hide()

    # ---------------------------------------------------------------- actions
    def open_sql(self, sql: str, title: str | None = None) -> None:
        editor = self.current_editor()
        if editor is None:
            editor = self.new_tab(sql)
        else:
            editor.set_sql(sql)
            editor.setFocus()
        if title:
            self.tabs.setTabText(self.tabs.currentIndex(), title)
        self.hint_bar.hide()
        self._validate_current()

    def run_current(self) -> None:
        editor = self.current_editor()
        if editor is None:
            return
        statement = editor.current_statement().strip()
        if not statement:
            self._show_error("The editor is empty. Write a SELECT statement to run.")
            return
        workspace = self.ctx.workspaces.active
        if workspace is None:
            self._show_error("Open a database from the Workspace screen before running a query.")
            return
        validation = validate_sql(statement)
        if not validation.ok:
            self._show_error(validation.message)
            self.status_chip.set_status("invalid", "red")
            return
        self.error_banner.hide()
        self.hint_bar.hide()
        self._last_sql = statement
        request_id = self.ctx.queries.submit(workspace.path, statement)
        self._requests[request_id] = (editor, statement)

    def cancel(self) -> None:
        if self._active_request:
            self.ctx.queries.cancel(self._active_request)
        else:
            self.ctx.queries.cancel()

    def format_current(self) -> None:
        editor = self.current_editor()
        if editor is None:
            return
        text = editor.sql()
        if not text.strip():
            return
        formatted = format_sql(text)
        if formatted and formatted.strip() != text.strip():
            cursor = editor.textCursor()
            position = cursor.position()
            editor.set_sql(formatted)
            cursor = editor.textCursor()
            cursor.setPosition(min(position, len(formatted)))
            editor.setTextCursor(cursor)
            self.ctx.notify("SQL formatted", "indigo")
        self._validate_current()

    def ask(self) -> None:
        if not self.ctx.settings.get("nl_assist", True):
            self.ctx.notify("The offline assistant is disabled in Settings", "amber")
            return
        dialog = AskDialog(self.ctx, self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            sql = dialog.sql().strip()
            if sql:
                editor = self.current_editor()
                if editor is None:
                    self.new_tab(sql)
                else:
                    editor.set_sql(sql)
                self.ctx.notify("Generated SQL inserted — review it, then press Run", "indigo")
                self._validate_current()

    def save_current(self) -> None:
        editor = self.current_editor()
        if editor is None or not editor.sql().strip():
            self.ctx.notify("Nothing to save yet", "amber")
            return
        name, ok = QInputDialog.getText(
            self,
            "Save query",
            "Name this query:",
            text=self.tabs.tabText(self.tabs.currentIndex()),
        )
        if not ok or not name.strip():
            return
        workspace = self.ctx.workspaces.active
        self.ctx.metadata.save_query(name.strip(), workspace.path if workspace else "", editor.sql())
        self.ctx.notify(f'Saved query "{name.strip()}"', "green")

    def export(self, fmt: str) -> None:
        result = self.results.current_result()
        if result is None or not result.columns:
            self.ctx.notify("Run a query first — there is no result to export", "amber")
            return
        workspace = self.ctx.workspaces.active
        filename = f"{workspace.name if workspace else 'nexus'}-result.{ 'xlsx' if fmt == 'excel' else fmt}"
        start_dir = self.ctx.settings.get("last_export_dir") or str(self.ctx.paths.export_dir)
        filters = {
            "csv": "CSV files (*.csv)",
            "json": "JSON files (*.json)",
            "excel": "Excel workbooks (*.xlsx)",
            "pdf": "PDF documents (*.pdf)",
        }
        path, _selected = QFileDialog.getSaveFileName(
            self, f"Export {fmt.upper()}", str(Path(start_dir) / filename), filters[fmt]
        )
        if not path:
            return
        try:
            target = export_result(
                result,
                path,
                fmt,
                database=workspace.path if workspace else "",
                sql=self._last_sql,
            )
        except ExportError as exc:
            self.ctx.notify(str(exc), "red")
            return
        except Exception as exc:
            self.ctx.notify(f"Export failed: {exc}", "red")
            return
        self.ctx.settings.set("last_export_dir", str(Path(target).parent))
        self.ctx.notify(f"Exported {target.name} ({Path(target).stat().st_size / 1024:.1f} KB)", "green")

    # ----------------------------------------------------------------- signals
    def _on_started(self, request_id: str) -> None:
        if request_id not in self._requests:
            return
        self._active_request = request_id
        self.status_chip.set_status("running", "amber")
        self.cancel_button.setEnabled(True)
        self.run_button.setEnabled(False)

    def _finish(self) -> None:
        self._active_request = None
        self.cancel_button.setEnabled(False)
        self.run_button.setEnabled(True)

    def _on_result(self, result, request_id: str) -> None:
        entry = self._requests.pop(request_id, None)
        if entry is None:
            return
        self._finish()
        sql = entry[1]
        self.results.set_result(result)
        self.status_chip.set_status(f"{result.row_count:,} rows", "green")
        workspace = self.ctx.workspaces.active
        self.ctx.metadata.add_history(
            QueryHistoryEntry(
                database=workspace.path if workspace else "",
                sql=sql,
                duration_ms=result.elapsed_ms,
                row_count=result.row_count,
                status="ok",
            )
        )
        if result.notices:
            self.hint_bar.setText(" ".join(result.notices))
            self.hint_bar.show()

    def _on_failed(self, message: str, request_id: str) -> None:
        entry = self._requests.pop(request_id, None)
        if entry is None:
            return
        self._finish()
        sql = entry[1]
        self._show_error(message)
        self.status_chip.set_status("error", "red")
        workspace = self.ctx.workspaces.active
        if sql:
            self.ctx.metadata.add_history(
                QueryHistoryEntry(
                    database=workspace.path if workspace else "",
                    sql=sql,
                    status="error",
                    error=message,
                )
            )

    def _on_cancelled(self, request_id: str) -> None:
        if request_id not in self._requests:
            return
        self._finish()
        self._requests.pop(request_id, None)
        self.status_chip.set_status("cancelled", "neutral")
        self.error_banner.hide()

    def _show_error(self, message: str) -> None:
        self.error_banner.setText(message)
        self.error_banner.show()

    # ------------------------------------------------------------ validation
    def _validate_current(self) -> None:
        editor = self.current_editor()
        if editor is None:
            return
        text = editor.current_statement()
        if not text.strip():
            self.status_chip.set_status("ready", "neutral")
            self.hint_bar.hide()
            return
        validation = validate_sql(text)
        if validation.ok:
            self.status_chip.set_status("valid · read-only", "green")
            self.hint_bar.hide()
        else:
            self.status_chip.set_status("invalid", "red")
            self.hint_bar.setText(validation.message)
            self.hint_bar.show()

    # -------------------------------------------------------------- workspace
    def _schema(self):
        workspace = self.ctx.workspaces.active
        return workspace.schema if workspace else None

    def _sync_db_combo(self) -> None:
        workspaces = self.ctx.workspaces.all()
        active = self.ctx.workspaces.active
        self.db_combo.blockSignals(True)
        self.db_combo.clear()
        if not workspaces:
            self.db_combo.addItem("no database open", "")
        for workspace in workspaces:
            self.db_combo.addItem(workspace.name, workspace.path)
        if active is not None:
            index = self.db_combo.findData(active.path)
            if index >= 0:
                self.db_combo.setCurrentIndex(index)
        self.db_combo.blockSignals(False)
        for index in range(self.tabs.count()):
            widget = self.tabs.widget(index)
            if isinstance(widget, SqlEditor):
                widget.set_schema(self._schema())

    def _sync_workspace(self) -> None:
        self._sync_db_combo()
        self.ctx.assistant.set_schema(self._schema())
        self.error_banner.hide()
        self.results.clear()

    def _on_db_combo(self, index: int) -> None:
        path = self.db_combo.itemData(index)
        if path:
            self.ctx.workspaces.set_active(path)

    def on_show(self) -> None:
        self._sync_db_combo()
        editor = self.current_editor()
        if editor is not None:
            editor.setFocus()
        self._validate_current()

    def apply_settings(self) -> None:
        size = int(self.ctx.settings.get("page_size", 100))
        self.results.set_page_size(size)
        font_size = int(self.ctx.settings.get("editor_font_size", 13))
        for index in range(self.tabs.count()):
            widget = self.tabs.widget(index)
            if isinstance(widget, SqlEditor):
                widget.set_font_size(font_size)
