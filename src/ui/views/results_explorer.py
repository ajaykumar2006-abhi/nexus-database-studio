"""Results explorer: browse tables with paging and an optional WHERE filter."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QVBoxLayout,
    QWidget,
)

from ...core.models import QueryResult
from ...database.introspection import table_preview
from ...services.exports import ExportError, export_result
from ...services.query_service import validate_sql
from ..context import AppContext
from ..widgets.panels import Chip, EmptyState, Panel, make_button
from ..widgets.results_grid import ResultsGrid


class ResultsExplorerView(QWidget):
    title = "Data"
    subtitle = "Browse table contents page by page, with optional filters and exports"
    key = "results"

    def __init__(self, ctx: AppContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.ctx = ctx
        self._table: str | None = None
        self._offset = 0
        self._filter_mode = False
        self._pending_sql = ""
        self._request: str | None = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)

        header = QVBoxLayout()
        header.setSpacing(2)
        title = QLabel("Results Explorer")
        title.setObjectName("PageTitle")
        self.hint = QLabel("Pick a table to browse its rows without writing SQL.")
        self.hint.setObjectName("PageHint")
        header.addWidget(title)
        header.addWidget(self.hint)
        layout.addLayout(header)

        controls = Panel()
        row = QHBoxLayout()
        row.setSpacing(6)
        row.addWidget(QLabel("Table"))
        self.table_combo = QComboBox()
        self.table_combo.setMinimumWidth(200)
        row.addWidget(self.table_combo)
        row.addSpacing(8)
        row.addWidget(QLabel("Filter (WHERE)"))
        self.filter_edit = QLineEdit()
        self.filter_edit.setPlaceholderText("e.g. status = 'paid' AND total > 100")
        self.filter_edit.setClearButtonEnabled(True)
        row.addWidget(self.filter_edit, 1)
        self.apply_button = make_button("Apply", primary=True, icon="play")
        row.addWidget(self.apply_button)
        row.addSpacing(8)
        row.addWidget(QLabel("Page size"))
        self.page_combo = QComboBox()
        for size in (25, 50, 100, 250, 500):
            self.page_combo.addItem(str(size), size)
        index = self.page_combo.findData(int(self.ctx.settings.get("page_size", 100)))
        self.page_combo.setCurrentIndex(max(0, index))
        row.addWidget(self.page_combo)
        row.addSpacing(8)
        self.export_button = make_button("Export", quiet=True, icon="download")
        self.export_menu = QMenu(self)
        for fmt, label in (("csv", "CSV…"), ("json", "JSON…"), ("excel", "Excel…"), ("pdf", "PDF…")):
            action = self.export_menu.addAction(label)
            action.triggered.connect(lambda _checked=False, f=fmt: self._export(f))
        self.export_button.setMenu(self.export_menu)
        row.addWidget(self.export_button)
        controls.layout().addLayout(row)

        nav = QHBoxLayout()
        self.prev_button = make_button("← Previous", quiet=True)
        self.next_button = make_button("Next →", quiet=True)
        self.offset_label = QLabel("offset 0")
        self.offset_label.setObjectName("Small")
        self.mode_chip = Chip("table browse", "neutral")
        nav.addWidget(self.prev_button)
        nav.addWidget(self.next_button)
        nav.addWidget(self.offset_label)
        nav.addSpacing(8)
        nav.addWidget(self.mode_chip)
        nav.addStretch(1)
        self.count_label = QLabel("")
        self.count_label.setObjectName("Small")
        nav.addWidget(self.count_label)
        controls.layout().addLayout(nav)
        layout.addWidget(controls)

        self.results = ResultsGrid(page_size=int(self.page_combo.currentData() or 100))
        layout.addWidget(self.results, 1)

        self.empty = EmptyState(
            "No table selected",
            "Open a database first; every table in it will be listed here.",
            "▦",
        )
        layout.addWidget(self.empty, 1)

        self.table_combo.currentIndexChanged.connect(self._on_table_changed)
        self.apply_button.clicked.connect(self._apply)
        self.filter_edit.returnPressed.connect(self._apply)
        self.page_combo.currentIndexChanged.connect(self._on_page_size)
        self.prev_button.clicked.connect(self._previous)
        self.next_button.clicked.connect(self._next)

        self.ctx.queries.resultReady.connect(self._on_result)
        self.ctx.queries.queryFailed.connect(self._on_failed)
        self.ctx.workspaces.activeChanged.connect(lambda _ws: self._reload_tables())

        self._reload_tables()

    # ------------------------------------------------------------------ tables
    def _reload_tables(self) -> None:
        workspace = self.ctx.workspaces.active
        self.table_combo.blockSignals(True)
        self.table_combo.clear()
        if workspace is not None:
            for table in workspace.schema.all_relations():
                self.table_combo.addItem(table.name, table.name)
        self.table_combo.blockSignals(False)
        has_tables = self.table_combo.count() > 0
        self.table_combo.setEnabled(has_tables)
        self.empty.setVisible(not has_tables)
        self.results.setVisible(has_tables)
        if workspace is not None:
            self.hint.setText(
                f"{workspace.name} · {len(workspace.schema.tables)} tables · "
                f"{workspace.schema.total_rows():,} rows total"
            )
        else:
            self.hint.setText("Pick a table to browse its rows without writing SQL.")
        if has_tables:
            self._table = self.table_combo.currentData()
            self._offset = 0
            self._load_page()

    def _on_table_changed(self) -> None:
        self._table = self.table_combo.currentData()
        self._offset = 0
        self._filter_mode = False
        self._load_page()

    def _on_page_size(self) -> None:
        size = int(self.page_combo.currentData() or 100)
        self.results.set_page_size(size)
        self._offset = 0
        self._load_page()

    def _previous(self) -> None:
        size = self._page_size()
        self._offset = max(0, self._offset - size)
        self._load_page()

    def _next(self) -> None:
        size = self._page_size()
        rows = self.results.model.all_rows()
        if len(rows) < size:
            self.ctx.notify("This is the last page", "indigo")
            return
        self._offset += size
        self._load_page()

    def _page_size(self) -> int:
        return int(self.page_combo.currentData() or 100)

    # -------------------------------------------------------------------- load
    def _load_page(self) -> None:
        workspace = self.ctx.workspaces.active
        if workspace is None or not self._table:
            return
        size = self._page_size()
        self.offset_label.setText(f"offset {self._offset:,}")
        expression = self.filter_edit.text().strip()
        if expression:
            sql = (
                f'SELECT *\nFROM "{self._table.replace(chr(34), chr(34) * 2)}"\n'
                f"WHERE ({expression})\nLIMIT {size} OFFSET {self._offset};"
            )
            validation = validate_sql(sql)
            if not validation.ok:
                self.ctx.notify(validation.message, "red")
                return
            self._filter_mode = True
            self._pending_sql = sql
            self.mode_chip.set_status("filtered query", "amber")
            self._request = self.ctx.queries.submit(workspace.path, sql)
            return
        self._filter_mode = False
        self.mode_chip.set_status("table browse", "neutral")
        try:
            preview = table_preview(workspace.path, self._table, limit=size, offset=self._offset)
        except Exception as exc:
            self.ctx.notify(f"Could not read table: {exc}", "red")
            return
        self.results.show_table(preview["columns"], preview["rows"], self._table)
        table = workspace.schema.find(self._table)
        total = table.row_count if table and table.row_count is not None else 0
        self.count_label.setText(f"{len(preview['rows']):,} rows on this page · {total:,} total")

    def _apply(self) -> None:
        self._offset = 0
        self._load_page()

    # ---------------------------------------------------------------- signals
    def _on_result(self, result, request_id: str) -> None:
        if request_id != self._request:
            return
        self._request = None
        self.results.set_result(result)
        self.count_label.setText(f"{result.row_count:,} rows matched the filter")

    def _on_failed(self, message: str, request_id: str) -> None:
        if request_id != self._request:
            return
        self._request = None
        self.ctx.notify(f"Filter failed: {message}", "red")

    # ----------------------------------------------------------------- export
    def _export(self, fmt: str) -> None:
        columns = self.results.columns()
        rows = self.results.model.all_rows()
        if not columns or not rows:
            self.ctx.notify("Load some rows before exporting", "amber")
            return
        result = QueryResult(columns=columns, rows=rows, elapsed_ms=0.0, row_count=len(rows), statement_type="SELECT")
        workspace = self.ctx.workspaces.active
        start_dir = self.ctx.settings.get("last_export_dir") or str(self.ctx.paths.export_dir)
        suffix = "xlsx" if fmt == "excel" else fmt
        filename = f"{workspace.name if workspace else 'nexus'}-{self._table or 'rows'}-offset{self._offset}.{suffix}"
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
                sql=self._pending_sql or f"table browse: {self._table}",
            )
        except ExportError as exc:
            self.ctx.notify(str(exc), "red")
            return
        except Exception as exc:
            self.ctx.notify(f"Export failed: {exc}", "red")
            return
        self.ctx.settings.set("last_export_dir", str(Path(target).parent))
        self.ctx.notify(f"Exported {target.name}", "green")

    def on_show(self) -> None:
        if self.ctx.workspaces.active is not None and not self.results.model.all_rows():
            self._load_page()
