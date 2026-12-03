"""Database comparison: schema drift and row-count differences between two files."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ...core.models import SchemaDiff
from ...services.comparison import compare_schemas, summarize_diff
from .. import theme
from ..context import AppContext
from ..widgets.panels import Chip, EmptyState, Panel, make_button


class ComparisonView(QWidget):
    title = "Compare"
    subtitle = "Diff two open databases: tables, columns, indexes and row counts"
    key = "compare"

    def __init__(self, ctx: AppContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.ctx = ctx
        self._diff: SchemaDiff | None = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)

        header = QVBoxLayout()
        header.setSpacing(2)
        title = QLabel("Database comparison")
        title.setObjectName("PageTitle")
        self.hint = QLabel("Compare the schema and row counts of two open databases. Reference is the left side.")
        self.hint.setObjectName("PageHint")
        self.hint.setWordWrap(True)
        header.addWidget(title)
        header.addWidget(self.hint)
        layout.addLayout(header)

        controls = Panel()
        row = QHBoxLayout()
        row.setSpacing(8)
        row.addWidget(QLabel("Reference"))
        self.left_combo = QComboBox()
        self.left_combo.setMinimumWidth(200)
        row.addWidget(self.left_combo)
        row.addWidget(QLabel("Current"))
        self.right_combo = QComboBox()
        self.right_combo.setMinimumWidth(200)
        row.addWidget(self.right_combo)
        self.compare_button = make_button("Compare", primary=True, icon="compare")
        self.sample_button = make_button("Load sample database", quiet=True)
        row.addWidget(self.compare_button)
        row.addStretch(1)
        row.addWidget(self.sample_button)
        controls.layout().addLayout(row)

        summary_row = QHBoxLayout()
        summary_row.setSpacing(8)
        self.summary_label = QLabel("Choose two databases and press Compare.")
        self.summary_label.setObjectName("Small")
        self.summary_label.setWordWrap(True)
        summary_row.addWidget(self.summary_label, 1)
        self.state_chip = Chip("not compared", "neutral")
        summary_row.addWidget(self.state_chip)
        controls.layout().addLayout(summary_row)
        layout.addWidget(controls)

        self.empty = EmptyState(
            "Two databases needed",
            "Open at least two SQLite databases from the Workspace screen, then compare them here.",
            "⇄",
        )
        layout.addWidget(self.empty, 1)

        self.tree = QTreeWidget()
        self.tree.setAccessibleName("Table comparison")
        self.tree.setHeaderLabels(["Change", "Detail"])
        self.tree.setColumnCount(2)
        self.tree.setAlternatingRowColors(True)
        self.tree.setUniformRowHeights(True)
        self.tree.setIndentation(16)
        self.tree.header().setStretchLastSection(True)
        self.tree.setColumnWidth(0, 460)
        layout.addWidget(self.tree, 1)

        self.compare_button.clicked.connect(self.compare)
        self.sample_button.clicked.connect(self._load_sample)
        self.ctx.workspaces.changed.connect(self._reload)

        self._reload()

    # ------------------------------------------------------------------ combos
    def _reload(self) -> None:
        workspaces = self.ctx.workspaces.all()
        for combo in (self.left_combo, self.right_combo):
            current = combo.currentData()
            combo.blockSignals(True)
            combo.clear()
            for workspace in workspaces:
                combo.addItem(f"{workspace.name}  ·  {len(workspace.schema.tables)} tables", workspace.path)
            if current:
                index = combo.findData(current)
                if index >= 0:
                    combo.setCurrentIndex(index)
            combo.blockSignals(False)
        active = self.ctx.workspaces.active
        if active is not None:
            index = self.right_combo.findData(active.path)
            if index >= 0:
                self.right_combo.setCurrentIndex(index)
        enabled = len(workspaces) >= 2
        self.compare_button.setEnabled(enabled)
        self.empty.setVisible(not enabled)
        self.tree.setVisible(enabled)
        if len(workspaces) < 2:
            self.state_chip.set_status("not compared", "neutral")
            self.summary_label.setText("Open at least two databases to compare them.")

    def _load_sample(self) -> None:
        try:
            self.ctx.workspaces.open_sample()
        except Exception as exc:
            self.ctx.notify(f"Sample database failed: {exc}", "red")
            return
        self.ctx.notify("Sample database opened", "green")

    # ----------------------------------------------------------------- compare
    def compare(self) -> None:
        left = self.ctx.workspaces.find(str(self.left_combo.currentData() or ""))
        right = self.ctx.workspaces.find(str(self.right_combo.currentData() or ""))
        if left is None or right is None:
            self.ctx.notify("Choose two open databases", "amber")
            return
        if left.path == right.path:
            self.ctx.notify("Choose two different databases", "amber")
            return
        diff = compare_schemas(left.schema, right.schema)
        self._diff = diff
        self.tree.clear()
        self.summary_label.setText(
            f"{Path(left.path).name} → {Path(right.path).name}: {summarize_diff(diff)}"
        )
        self.state_chip.set_status("identical" if diff.identical else "differences found", "green" if diff.identical else "amber")

        def add_group(title: str, rows: list[str], tone: str) -> None:
            if not rows:
                return
            group = QTreeWidgetItem([f"{title} ({len(rows)})", ""])
            group.setForeground(0, Qt.GlobalColor.darkGray)
            for text in rows:
                child = QTreeWidgetItem([text, ""])
                child.setForeground(0, _color(tone))
                group.addChild(child)
            self.tree.addTopLevelItem(group)
            group.setExpanded(True)

        add_group("Added tables", diff.tables_added, theme.GREEN)
        add_group("Removed tables", diff.tables_removed, theme.RED)
        column_rows = [f"{table}: {change}" for table, changes in diff.column_changes.items() for change in changes]
        add_group("Column changes", column_rows, theme.INDIGO)
        index_rows = [f"{table}: {change}" for table, changes in diff.index_changes.items() for change in changes]
        add_group("Index changes", index_rows, theme.AMBER)
        row_rows = [
            f"{table}: {before:,} → {after:,} rows ({after - before:+,})"
            for table, (before, after) in diff.row_count_changes.items()
        ]
        add_group("Row count changes", row_rows, theme.INK_SOFT)

        changed = bool(
            diff.tables_added or diff.tables_removed or diff.tables_changed or diff.index_changes or row_rows
        )
        if not changed:
            self.state_chip.set_status("identical", "green")
            item = QTreeWidgetItem(["No differences", "Schemas and row counts match exactly"])
            self.tree.addTopLevelItem(item)
        self.ctx.notify(
            "Comparison finished: " + ("differences found" if changed else "identical"),
            "indigo" if changed else "green",
        )

    def on_show(self) -> None:
        self._reload()


def _color(hex_color: str):
    from PySide6.QtGui import QColor

    return QColor(hex_color)
