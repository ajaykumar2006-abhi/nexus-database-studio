"""Query history and saved queries."""

from __future__ import annotations

import time
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from .. import theme
from ..context import AppContext
from ..widgets.panels import Chip, EmptyState, Panel, make_button


def _item(text: str, mono: bool = False) -> QTableWidgetItem:
    item = QTableWidgetItem(text)
    item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
    if mono:
        item.setFont(theme.mono_font(10))
    return item


class HistoryView(QWidget):
    title = "History"
    subtitle = "Every executed query, with timings, errors and saved snippets"
    key = "history"

    def __init__(self, ctx: AppContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.ctx = ctx
        self._entries = []

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)

        header = QHBoxLayout()
        intro = QVBoxLayout()
        intro.setSpacing(2)
        title = QLabel("Query history")
        title.setObjectName("PageTitle")
        self.hint = QLabel("Every query NEXUS runs is recorded locally in NEXUS's own metadata database.")
        self.hint.setObjectName("PageHint")
        intro.addWidget(title)
        intro.addWidget(self.hint)
        header.addLayout(intro, 1)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search SQL or database…")
        self.search.setClearButtonEnabled(True)
        self.search.setMaximumWidth(280)
        self.stats_chip = Chip("0 queries", "neutral")
        self.refresh_button = make_button("Refresh", quiet=True, icon="refresh")
        header.addWidget(self.search)
        header.addWidget(self.stats_chip)
        header.addWidget(self.refresh_button)
        layout.addLayout(header)

        self.tabs = QTabWidget()
        self.tabs.setAccessibleName("Query history")
        self.tabs.setDocumentMode(True)
        layout.addWidget(self.tabs, 1)

        # ---------------------------------------------------------- history tab
        history_page = QWidget()
        history_layout = QVBoxLayout(history_page)
        history_layout.setContentsMargins(0, 0, 0, 0)
        history_layout.setSpacing(8)

        self.history_table = QTableWidget(0, 6)
        self.history_table.setAccessibleName("Previous queries")
        self.history_table.setHorizontalHeaderLabels(["When", "Database", "Status", "Rows", "Duration", "SQL"])
        self.history_table.verticalHeader().setVisible(False)
        self.history_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.history_table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.history_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.history_table.setAlternatingRowColors(True)
        self.history_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        self.history_table.horizontalHeader().setStretchLastSection(True)
        history_layout.addWidget(self.history_table, 3)

        detail = Panel()
        detail_row = QHBoxLayout()
        heading = QLabel("QUERY DETAIL")
        heading.setObjectName("SectionTitle")
        detail_row.addWidget(heading)
        detail_row.addStretch(1)
        self.rerun_button = make_button("Open in studio", primary=True, icon="query")
        self.copy_button = make_button("Copy", quiet=True)
        self.save_button = make_button("Save as…", quiet=True)
        self.delete_button = make_button("Delete", quiet=True, icon="trash")
        self.clear_button = make_button("Clear all history", quiet=True)
        for button in (self.rerun_button, self.copy_button, self.save_button, self.delete_button, self.clear_button):
            detail_row.addWidget(button)
        detail.layout().addLayout(detail_row)
        self.detail_sql = QTextEdit()
        self.detail_sql.setReadOnly(True)
        self.detail_sql.setFont(theme.mono_font(11))
        self.detail_sql.setPlaceholderText("Select a query above to inspect its SQL.")
        self.detail_sql.setMaximumHeight(150)
        detail.layout().addWidget(self.detail_sql)
        self.detail_meta = QLabel("")
        self.detail_meta.setObjectName("Small")
        self.detail_meta.setWordWrap(True)
        detail.layout().addWidget(self.detail_meta)
        history_layout.addWidget(detail, 2)
        self.tabs.addTab(history_page, "Execution history")

        # ----------------------------------------------------------- saved tab
        saved_page = QWidget()
        saved_layout = QVBoxLayout(saved_page)
        saved_layout.setContentsMargins(0, 0, 0, 0)
        saved_layout.setSpacing(8)
        self.saved_table = QTableWidget(0, 4)
        self.saved_table.setAccessibleName("Saved queries")
        self.saved_table.setHorizontalHeaderLabels(["Name", "Database", "Updated", "SQL"])
        self.saved_table.verticalHeader().setVisible(False)
        self.saved_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.saved_table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.saved_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.saved_table.setAlternatingRowColors(True)
        self.saved_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        self.saved_table.horizontalHeader().setStretchLastSection(True)
        saved_layout.addWidget(self.saved_table, 1)
        saved_actions = QHBoxLayout()
        self.load_saved_button = make_button("Open in studio", primary=True, icon="query")
        self.copy_saved_button = make_button("Copy", quiet=True)
        self.delete_saved_button = make_button("Delete", quiet=True, icon="trash")
        saved_actions.addWidget(self.load_saved_button)
        saved_actions.addWidget(self.copy_saved_button)
        saved_actions.addWidget(self.delete_saved_button)
        saved_actions.addStretch(1)
        saved_layout.addLayout(saved_actions)
        self.tabs.addTab(saved_page, "Saved queries")

        self.empty = EmptyState(
            "No history yet",
            "Run a query in the SQL Studio and it will be recorded here with its real duration and row count.",
            "◷",
        )
        layout.addWidget(self.empty, 1)

        self.search.textChanged.connect(lambda _text: self.refresh())
        self.refresh_button.clicked.connect(self.refresh)
        self.history_table.itemSelectionChanged.connect(self._on_select)
        self.rerun_button.clicked.connect(self._open_selected)
        self.copy_button.clicked.connect(self._copy_selected)
        self.save_button.clicked.connect(self._save_selected)
        self.delete_button.clicked.connect(self._delete_selected)
        self.clear_button.clicked.connect(self._clear)
        self.load_saved_button.clicked.connect(self._load_saved)
        self.copy_saved_button.clicked.connect(self._copy_saved)
        self.delete_saved_button.clicked.connect(self._delete_saved)
        self.refresh()

    # ------------------------------------------------------------------ render
    def refresh(self) -> None:
        entries = self.ctx.metadata.list_history(limit=300, search=self.search.text().strip())
        stats = self.ctx.metadata.history_stats()
        self._entries = entries
        self.stats_chip.set_status(
            f"{stats['total']:,} queries · {stats['ok']:,} ok · {stats['failed']:,} failed", "indigo"
        )
        self.history_table.setRowCount(len(entries))
        for row, entry in enumerate(entries):
            stamp = time.strftime("%Y-%m-%d %H:%M", time.localtime(entry.ts))
            self.history_table.setItem(row, 0, _item(stamp, mono=True))
            self.history_table.setItem(row, 1, _item(Path(entry.database).name if entry.database else "—"))
            item = _item("ok" if entry.status == "ok" else "error")
            item.setForeground(Qt.GlobalColor.darkGreen if entry.status == "ok" else Qt.GlobalColor.darkRed)
            self.history_table.setItem(row, 2, item)
            self.history_table.setItem(row, 3, _item(f"{entry.row_count:,}", mono=True))
            self.history_table.setItem(row, 4, _item(f"{entry.duration_ms:.1f} ms", mono=True))
            self.history_table.setItem(row, 5, _item(" ".join(entry.sql.split())[:160], mono=True))
        self.history_table.resizeColumnsToContents()
        self.history_table.horizontalHeader().setStretchLastSection(True)

        saved = self.ctx.metadata.list_saved()
        self.saved_table.setRowCount(len(saved))
        for row, query in enumerate(saved):
            self.saved_table.setItem(row, 0, _item(str(query.get("name", ""))))
            self.saved_table.setItem(
                row, 1, _item(Path(str(query.get("database", ""))).name or "—")
            )
            updated = time.strftime("%Y-%m-%d %H:%M", time.localtime(float(query.get("updated_at", 0))))
            self.saved_table.setItem(row, 2, _item(updated, mono=True))
            self.saved_table.setItem(row, 3, _item(" ".join(str(query.get("sql", "")).split())[:160], mono=True))
        self.saved_table.resizeColumnsToContents()
        self.saved_table.horizontalHeader().setStretchLastSection(True)

        self.tabs.setVisible(bool(entries or saved))
        self.empty.setVisible(not entries and not saved)

    # --------------------------------------------------------------- selection
    def _selected_entry(self):
        rows = self.history_table.selectionModel().selectedRows()
        if not rows:
            return None
        index = rows[0].row()
        return self._entries[index] if 0 <= index < len(self._entries) else None

    def _on_select(self) -> None:
        entry = self._selected_entry()
        if entry is None:
            return
        self.detail_sql.setPlainText(entry.sql)
        self.detail_meta.setText(
            f"{Path(entry.database).name if entry.database else 'no database'} · "
            f"{entry.duration_ms:.1f} ms · {entry.row_count:,} rows · status {entry.status}"
            + (f"\n{entry.error}" if entry.error else "")
        )

    def _open_selected(self) -> None:
        entry = self._selected_entry()
        if entry is None:
            return
        self.ctx.studio_open_sql(entry.sql, title="History")

    def _copy_selected(self) -> None:
        entry = self._selected_entry()
        if entry is not None:
            self._clipboard(entry.sql)

    def _save_selected(self) -> None:
        entry = self._selected_entry()
        if entry is None:
            return
        name = time.strftime("Query %Y-%m-%d %H:%M")
        self.ctx.metadata.save_query(name, entry.database, entry.sql)
        self.ctx.notify(f'Saved "{name}" to saved queries', "green")
        self.refresh()

    def _delete_selected(self) -> None:
        entry = self._selected_entry()
        if entry is None or entry.id is None:
            return
        self.ctx.metadata.delete_history(entry.id)
        self.ctx.notify("History entry deleted", "indigo")
        self.refresh()

    def _clear(self) -> None:
        removed = self.ctx.metadata.clear_history()
        self.ctx.notify(f"Cleared {removed} history entries", "indigo")
        self.detail_sql.clear()
        self.detail_meta.setText("")
        self.refresh()

    # ------------------------------------------------------------------- saved
    def _selected_saved(self) -> dict | None:
        rows = self.saved_table.selectionModel().selectedRows()
        if not rows:
            return None
        saved = self.ctx.metadata.list_saved()
        index = rows[0].row()
        return saved[index] if 0 <= index < len(saved) else None

    def _load_saved(self) -> None:
        query = self._selected_saved()
        if query is None:
            return
        self.ctx.studio_open_sql(str(query.get("sql", "")), title=str(query.get("name", "Saved")))

    def _copy_saved(self) -> None:
        query = self._selected_saved()
        if query is not None:
            self._clipboard(str(query.get("sql", "")))

    def _delete_saved(self) -> None:
        query = self._selected_saved()
        if query is None:
            return
        self.ctx.metadata.delete_saved(int(query["id"]))
        self.ctx.notify("Saved query deleted", "indigo")
        self.refresh()

    def _clipboard(self, text: str) -> None:
        from PySide6.QtWidgets import QApplication

        QApplication.clipboard().setText(text)
        self.ctx.notify("Copied to clipboard", "indigo")

    def on_show(self) -> None:
        self.refresh()
