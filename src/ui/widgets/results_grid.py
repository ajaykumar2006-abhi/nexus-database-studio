"""Paginated, sortable data grid for query results."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from PySide6.QtCore import QAbstractTableModel, QModelIndex, Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractButton,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from ...core.models import QueryResult
from .. import theme
from .panels import Chip, EmptyState

_ROOT_INDEX = QModelIndex()


def display_value(value: Any) -> str:
    if value is None:
        return "NULL"
    if isinstance(value, bytes):
        return value[:24].hex() + ("…" if len(value) > 24 else "")
    if isinstance(value, float):
        if value == int(value) and abs(value) < 1e15:
            return f"{value:,.2f}".rstrip("0").rstrip(".")
        return f"{value:,.4f}".rstrip("0").rstrip(".")
    text = str(value)
    return text if len(text) <= 300 else text[:299] + "…"


class ResultModel(QAbstractTableModel):
    """Table model that paginates and sorts query rows in memory."""

    def __init__(self, page_size: int = 100, parent=None) -> None:
        super().__init__(parent)
        self._columns: list[str] = []
        self._rows: list[tuple[Any, ...]] = []
        self._page_size = max(10, int(page_size))
        self._page = 0
        self._sort_column: int | None = None
        self._sort_order = Qt.SortOrder.AscendingOrder

    # ------------------------------------------------------------- population
    @property
    def page_size(self) -> int:
        return self._page_size

    def set_page_size(self, size: int) -> None:
        self.beginResetModel()
        self._page_size = max(10, int(size))
        self._page = 0
        self.endResetModel()

    def set_result(self, result: QueryResult | None) -> None:
        self.beginResetModel()
        if result is None:
            self._columns = []
            self._rows = []
        else:
            self._columns = list(result.columns)
            self._rows = list(result.rows)
        self._page = 0
        self._sort_column = None
        self.endResetModel()

    def set_rows(self, columns: Sequence[str], rows: Sequence[tuple[Any, ...]]) -> None:
        self.beginResetModel()
        self._columns = list(columns)
        self._rows = [tuple(row) for row in rows]
        self._page = 0
        self.endResetModel()

    def clear(self) -> None:
        self.set_result(None)

    def all_rows(self) -> list[tuple[Any, ...]]:
        return list(self._rows)

    # ------------------------------------------------------------------ paging
    @property
    def page(self) -> int:
        return self._page

    @property
    def page_count(self) -> int:
        return max(1, (len(self._rows) + self._page_size - 1) // self._page_size)

    def set_page(self, page: int) -> None:
        page = max(0, min(self.page_count - 1, int(page)))
        if page == self._page:
            return
        self.beginResetModel()
        self._page = page
        self.endResetModel()

    def next_page(self) -> None:
        self.set_page(self._page + 1)

    def previous_page(self) -> None:
        self.set_page(self._page - 1)

    def _visible_rows(self) -> list[tuple[Any, ...]]:
        start = self._page * self._page_size
        return self._rows[start : start + self._page_size]

    # --------------------------------------------------------------- Qt model
    def rowCount(self, parent=_ROOT_INDEX) -> int:  # noqa: N802
        return 0 if parent.isValid() else len(self._visible_rows())

    def columnCount(self, parent=_ROOT_INDEX) -> int:  # noqa: N802
        return len(self._columns)

    def headerData(self, section: int, orientation, role=Qt.ItemDataRole.DisplayRole):  # noqa: N802
        if role == Qt.ItemDataRole.DisplayRole and orientation == Qt.Orientation.Horizontal:
            if 0 <= section < len(self._columns):
                return self._columns[section]
        if role == Qt.ItemDataRole.DisplayRole and orientation == Qt.Orientation.Vertical:
            return self._page * self._page_size + section + 1
        return None

    def data(self, index: QModelIndex, role=Qt.ItemDataRole.DisplayRole) -> Any:
        if not index.isValid():
            return None
        rows = self._visible_rows()
        if index.row() >= len(rows):
            return None
        value = rows[index.row()][index.column()]
        if role == Qt.ItemDataRole.DisplayRole:
            return display_value(value)
        if role == Qt.ItemDataRole.TextAlignmentRole:
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                return int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            return int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        if role == Qt.ItemDataRole.ForegroundRole and value is None:
            return QColor("#A6A0AE")
        if role == Qt.ItemDataRole.FontRole:

            if isinstance(value, (int, float)) and not isinstance(value, bool):
                return theme.mono_font(11)
            return theme.ui_font(12)
        if role == Qt.ItemDataRole.ToolTipRole:
            text = display_value(value)
            return text if len(text) > 40 else None
        return None

    def sort(self, column: int, order=Qt.SortOrder.AscendingOrder) -> None:  # noqa: N802
        if not self._rows or column < 0 or column >= len(self._columns):
            return
        self.layoutAboutToBeChanged.emit()

        def key(row: tuple[Any, ...]):
            # SQLite columns are dynamically typed, so one column can hold a
            # mix of numbers, text and NULLs.  Rank the types first so the sort
            # never compares a float with a string (which raises TypeError).
            value = row[column]
            if value is None:
                return (3, 0.0, "")
            if isinstance(value, bool):
                return (0, float(value), "")
            if isinstance(value, (int, float)):
                return (1, float(value), "")
            if isinstance(value, (bytes, bytearray)):
                return (2, 0.0, bytes(value).hex())
            return (4, 0.0, str(value).lower())

        self._rows.sort(key=key, reverse=order == Qt.SortOrder.DescendingOrder)
        self._sort_column = column
        self._sort_order = order
        self._page = 0
        self.layoutChanged.emit()


class ResultsGrid(QWidget):
    """Results table with page navigation and a summary header."""

    pageChanged = Signal(int)

    def __init__(self, page_size: int = 100, parent=None) -> None:
        super().__init__(parent)
        self._result: QueryResult | None = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        header = QHBoxLayout()
        header.setSpacing(8)
        self.type_chip = Chip("no query", "neutral")
        self.rows_label = QLabel("No results yet")
        self.rows_label.setObjectName("Small")
        self.time_label = QLabel("")
        self.time_label.setObjectName("Mono")
        self.truncated_chip = Chip("row cap reached", "amber")
        self.truncated_chip.hide()
        header.addWidget(self.type_chip)
        header.addWidget(self.rows_label)
        header.addWidget(self.truncated_chip)
        header.addStretch(1)
        header.addWidget(self.time_label)
        layout.addLayout(header)

        self.model = ResultModel(page_size, self)
        self.table = QTableView()
        self.table.setAccessibleName("Query results")
        self.table.setAccessibleDescription("Read-only rows returned by the current query")
        self.table.setModel(self.model)
        self.table.setSortingEnabled(True)
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QTableView.SelectionBehavior.SelectItems)
        self.table.setSelectionMode(QTableView.SelectionMode.ExtendedSelection)
        self.table.setWordWrap(False)
        self.table.verticalHeader().setDefaultSectionSize(24)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.horizontalHeader().setDefaultSectionSize(150)
        for button in self.table.findChildren(QAbstractButton):
            button.setAccessibleName("Select all rows")
            button.setToolTip("Select all rows")
        layout.addWidget(self.table, 1)

        self.empty = EmptyState(
            "No result set",
            "Run a query with Ctrl+Enter (or the Run button) and the rows will appear here.",
            "▦",
        )
        layout.addWidget(self.empty, 1)

        footer = QHBoxLayout()
        footer.setSpacing(6)
        self.prev_button = QPushButton("← Previous")
        self.next_button = QPushButton("Next →")
        self.prev_button.setProperty("quiet", "true")
        self.next_button.setProperty("quiet", "true")
        self.page_label = QLabel("page 1 / 1")
        self.page_label.setObjectName("Small")
        footer.addWidget(self.prev_button)
        footer.addWidget(self.next_button)
        footer.addWidget(self.page_label)
        footer.addStretch(1)
        self.notice_label = QLabel("")
        self.notice_label.setObjectName("Small")
        self.notice_label.setWordWrap(True)
        footer.addWidget(self.notice_label, 2)
        layout.addLayout(footer)

        self.prev_button.clicked.connect(self._previous)
        self.next_button.clicked.connect(self._next)
        self._update_pager()
        self._show_placeholder(True)

    # -------------------------------------------------------------------- data
    def set_result(self, result: QueryResult) -> None:
        self._result = result
        self.model.set_result(result)
        self.type_chip.set_status(result.statement_type.upper() or "QUERY", "indigo")
        self.rows_label.setText(f"{result.row_count:,} row(s) returned")
        self.time_label.setText(f"{result.elapsed_ms:.1f} ms")
        self.truncated_chip.setVisible(result.truncated)
        self.notice_label.setText(" ".join(result.notices))
        if result.row_count == 0:
            self.empty.set_message(
                "No rows returned",
                "The statement ran successfully but matched no rows. Adjust the filter or the SQL and run it again.",
            )
        else:
            self.empty.set_message("No result set", "Run a query with Ctrl+Enter and its rows will appear here.")
        self._show_placeholder(result.row_count == 0)
        self._update_pager()
        self._resize_columns()

    def show_table(self, columns: Sequence[str], rows: Sequence[tuple[Any, ...]], label: str = "table preview") -> None:
        self._result = None
        self.model.set_rows(columns, rows)
        self.type_chip.set_status(label.upper(), "green")
        self.rows_label.setText(f"{len(rows):,} row(s) loaded")
        self.time_label.setText("")
        self.truncated_chip.hide()
        self.notice_label.setText("")
        self._show_placeholder(len(rows) == 0)
        self._update_pager()
        self._resize_columns()

    def clear(self) -> None:
        self._result = None
        self.model.clear()
        self.type_chip.set_status("no query", "neutral")
        self.rows_label.setText("No results yet")
        self.time_label.setText("")
        self.truncated_chip.hide()
        self.notice_label.setText("")
        self._show_placeholder(True)
        self._update_pager()

    def current_result(self) -> QueryResult | None:
        return self._result

    def columns(self) -> list[str]:
        return [self.model.headerData(i, Qt.Orientation.Horizontal) for i in range(self.model.columnCount())]

    def selected_tsv(self) -> str:
        indexes = self.table.selectionModel().selectedIndexes()
        if not indexes:
            rows = self.model.all_rows()
            header = self.columns()
            lines = ["\t".join(str(c) for c in header)]
            lines += ["\t".join(display_value(v) for v in row) for row in rows]
            return "\n".join(lines)
        rows = sorted({index.row() for index in indexes})
        columns = sorted({index.column() for index in indexes})
        lines = ["\t".join(str(self.columns()[c]) for c in columns)]
        visible = self.model._visible_rows()
        for row in rows:
            lines.append("\t".join(display_value(visible[row][c]) for c in columns))
        return "\n".join(lines)

    # ------------------------------------------------------------------ pager
    def _previous(self) -> None:
        self.model.previous_page()
        self._after_page_change()

    def _next(self) -> None:
        self.model.next_page()
        self._after_page_change()

    def _after_page_change(self) -> None:
        self._update_pager()
        self.pageChanged.emit(self.model.page)

    def _update_pager(self) -> None:
        pages = self.model.page_count
        self.page_label.setText(f"page {self.model.page + 1} / {pages}")
        self.prev_button.setEnabled(self.model.page > 0)
        self.next_button.setEnabled(self.model.page < pages - 1)

    def _show_placeholder(self, show: bool) -> None:
        self.table.setVisible(not show)
        self.empty.setVisible(show)

    def _resize_columns(self) -> None:
        if self.model.columnCount() == 0:
            return
        self.table.resizeColumnsToContents()
        for column in range(self.model.columnCount()):
            width = self.table.columnWidth(column)
            self.table.setColumnWidth(column, max(70, min(320, width + 18)))
        self.table.horizontalHeader().setStretchLastSection(True)

    def set_page_size(self, size: int) -> None:
        self.model.set_page_size(size)
        self._update_pager()
