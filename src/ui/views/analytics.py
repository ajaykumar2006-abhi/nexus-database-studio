"""Analytics view: real column profiling, distributions and correlations."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ...services.analytics import AnalyticsService
from ...services.exports import export_analytics_pdf
from .. import theme
from ..context import AppContext
from ..widgets.panels import Chip, EmptyState, Histogram, MetricTile, Panel, ValueBars, make_button

if TYPE_CHECKING:  # pragma: no cover - typing only, pandas is imported on demand
    import pandas as pd


class AnalyticsView(QWidget):
    title = "Analytics"
    subtitle = "Profile a table with pandas: types, nulls, distributions and correlations"
    key = "analytics"

    def __init__(self, ctx: AppContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.ctx = ctx
        self.service = AnalyticsService(row_limit=20_000)
        self._frame: pd.DataFrame | None = None
        self._table: str | None = None
        self._stats = []
        self._metrics: dict = {}

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)

        header = QHBoxLayout()
        intro = QVBoxLayout()
        intro.setSpacing(2)
        title = QLabel("Table analytics")
        title.setObjectName("PageTitle")
        self.hint = QLabel("Choose a table and profile it. Profiling reads at most 20,000 rows.")
        self.hint.setObjectName("PageHint")
        self.hint.setWordWrap(True)
        intro.addWidget(title)
        intro.addWidget(self.hint)
        header.addLayout(intro, 1)
        self.table_combo = QComboBox()
        self.table_combo.setMinimumWidth(190)
        self.profile_button = make_button("Profile table", primary=True, icon="analytics")
        self.export_button = make_button("Export PDF", quiet=True, icon="download")
        self.status_chip = Chip("not profiled", "neutral")
        header.addWidget(self.table_combo)
        header.addWidget(self.status_chip)
        header.addWidget(self.export_button)
        header.addWidget(self.profile_button)
        layout.addLayout(header)

        self.empty = EmptyState(
            "Nothing profiled yet",
            "Open a database, pick a table and press Profile table to compute statistics from its real rows.",
            "▥",
        )
        layout.addWidget(self.empty, 1)

        self.body = QWidget()
        body_layout = QVBoxLayout(self.body)
        body_layout.setContentsMargins(0, 0, 0, 0)
        body_layout.setSpacing(10)

        self.tiles: dict[str, MetricTile] = {}
        tiles_row = QHBoxLayout()
        tiles_row.setSpacing(8)
        for key, label in (
            ("rows", "Rows profiled"),
            ("columns", "Columns"),
            ("numeric_columns", "Numeric"),
            ("missing_cells", "Missing cells"),
            ("completeness", "Completeness"),
            ("memory_bytes", "In-memory size"),
        ):
            tile = MetricTile(label)
            self.tiles[key] = tile
            tiles_row.addWidget(tile)
        body_layout.addLayout(tiles_row)

        split = QSplitter(Qt.Orientation.Horizontal)
        columns_panel = Panel()
        columns_panel.add_heading("Column profile")
        self.columns_table = QTableWidget(0, 6)
        self.columns_table.setAccessibleName("Column profile")
        self.columns_table.setHorizontalHeaderLabels(["Column", "Kind", "Nulls", "Distinct", "Range", "Mean / top values"])
        self.columns_table.verticalHeader().setVisible(False)
        self.columns_table.setAlternatingRowColors(True)
        self.columns_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.columns_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        columns_panel.layout().addWidget(self.columns_table, 1)
        split.addWidget(columns_panel)

        right = QWidget()
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(10)

        hist_panel = Panel()
        hist_row = QHBoxLayout()
        heading = QLabel("NUMERIC DISTRIBUTION")
        heading.setObjectName("SectionTitle")
        self.numeric_combo = QComboBox()
        self.numeric_combo.setMinimumWidth(150)
        hist_row.addWidget(heading)
        hist_row.addStretch(1)
        hist_row.addWidget(self.numeric_combo)
        hist_panel.layout().addLayout(hist_row)
        self.histogram = Histogram()
        hist_panel.layout().addWidget(self.histogram, 1)
        right_layout.addWidget(hist_panel, 2)

        cat_panel = Panel()
        cat_row = QHBoxLayout()
        cat_heading = QLabel("TOP CATEGORIES")
        cat_heading.setObjectName("SectionTitle")
        self.category_combo = QComboBox()
        self.category_combo.setMinimumWidth(150)
        cat_row.addWidget(cat_heading)
        cat_row.addStretch(1)
        cat_row.addWidget(self.category_combo)
        cat_panel.layout().addLayout(cat_row)
        self.bars = ValueBars()
        cat_panel.layout().addWidget(self.bars, 1)
        right_layout.addWidget(cat_panel, 2)

        corr_panel = Panel()
        corr_panel.add_heading("Correlation matrix")
        self.corr_table = QTableWidget(0, 1)
        self.corr_table.setAccessibleName("Correlation matrix")
        self.corr_table.verticalHeader().setVisible(True)
        self.corr_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        corr_panel.layout().addWidget(self.corr_table, 1)
        right_layout.addWidget(corr_panel, 2)
        split.addWidget(right)
        split.setSizes([560, 420])
        body_layout.addWidget(split, 1)
        layout.addWidget(self.body, 1)

        self.profile_button.clicked.connect(self.profile)
        self.export_button.clicked.connect(self._export_pdf)
        self.numeric_combo.currentTextChanged.connect(self._update_histogram)
        self.category_combo.currentTextChanged.connect(self._update_categories)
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
            self.hint.setText(
                f"{workspace.name} · profiling limit {self.service.row_limit:,} rows · "
                "statistics are computed from real rows, not samples or fixtures"
            )
        self.table_combo.blockSignals(False)
        self._frame = None
        self._stats = []
        self.empty.setVisible(True)
        self.body.setVisible(False)
        self.status_chip.set_status("not profiled", "neutral")

    # ----------------------------------------------------------------- profile
    def profile(self) -> None:
        workspace = self.ctx.workspaces.active
        table_name = self.table_combo.currentData()
        if workspace is None or not table_name:
            self.ctx.notify("Open a database and choose a table first", "amber")
            return
        info = workspace.schema.find(table_name)
        self.status_chip.set_status("profiling…", "amber")
        self.profile_button.setEnabled(False)
        try:
            frame = self.service.load_frame(workspace.path, table_name)
            stats = self.service.profile(frame, info)
            metrics = self.service.table_metrics(frame)
        except Exception as exc:
            self.status_chip.set_status("failed", "red")
            self.profile_button.setEnabled(True)
            self.ctx.notify(f"Profiling failed: {exc}", "red")
            return
        self.profile_button.setEnabled(True)
        self._frame = frame
        self._table = table_name
        self._stats = stats
        self._metrics = metrics
        self.empty.setVisible(False)
        self.body.setVisible(True)
        self.status_chip.set_status(f"{len(stats)} columns profiled", "green")

        self.tiles["rows"].set_value(f"{metrics['rows']:,}", f"of {info.row_count or 0:,} rows" if info else "")
        self.tiles["columns"].set_value(str(metrics["columns"]))
        self.tiles["numeric_columns"].set_value(str(metrics["numeric_columns"]))
        self.tiles["missing_cells"].set_value(f"{metrics['missing_cells']:,}")
        self.tiles["completeness"].set_value(f"{metrics['completeness']:.1f}%")
        self.tiles["memory_bytes"].set_value(f"{metrics['memory_bytes'] / 1024:,.0f} KB")

        self.columns_table.setRowCount(len(stats))
        for row, stat in enumerate(stats):
            if stat.mean is not None:
                notes = f"mean {stat.mean:,.2f}"
            elif stat.top_values:
                notes = ", ".join(f"{value} ({count:,})" for value, count in stat.top_values[:2])
            else:
                notes = "—"
            values = [
                stat.name,
                stat.kind,
                f"{stat.nulls:,}",
                f"{stat.distinct:,}",
                f"{stat.minimum} … {stat.maximum}" if stat.minimum is not None else "—",
                notes,
            ]
            for column, text in enumerate(values):
                item = QTableWidgetItem(str(text))
                item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
                if column in (0, 2, 3):
                    item.setFont(theme.mono_font(10))
                self.columns_table.setItem(row, column, item)
        self.columns_table.resizeRowsToContents()

        numeric = [stat.name for stat in stats if stat.kind == "numeric"]
        text = [stat.name for stat in stats if stat.kind != "numeric"]
        preferred_numeric = next(
            (name for name in numeric if not name.lower().endswith("_id") and name.lower() != "id"),
            numeric[0] if numeric else "",
        )
        low_cardinality = sorted(
            (stat for stat in stats if stat.kind != "numeric"), key=lambda stat: stat.distinct
        )
        preferred_text = low_cardinality[0].name if low_cardinality else (text[0] if text else "")
        self.numeric_combo.blockSignals(True)
        self.numeric_combo.clear()
        self.numeric_combo.addItems(numeric or ["no numeric columns"])
        if preferred_numeric:
            self.numeric_combo.setCurrentText(preferred_numeric)
        self.numeric_combo.blockSignals(False)
        self.category_combo.blockSignals(True)
        self.category_combo.clear()
        self.category_combo.addItems(text or ["no text columns"])
        if preferred_text:
            self.category_combo.setCurrentText(preferred_text)
        self.category_combo.blockSignals(False)
        self._update_histogram(self.numeric_combo.currentText())
        self._update_categories(self.category_combo.currentText())
        self._update_correlations()
        self.ctx.notify(f"Profiled {table_name}: {metrics['rows']:,} rows, {len(stats)} columns", "green")

    # ------------------------------------------------------------------ charts
    def _update_histogram(self, column: str) -> None:
        if self._frame is None or column.startswith("no "):
            self.histogram.set_data([])
            return
        # Eight bins keep every axis label readable at 1280 px wide windows.
        self.histogram.set_data(self.service.histogram(self._frame, column, bins=8))

    def _update_categories(self, column: str) -> None:
        if self._frame is None or column.startswith("no "):
            self.bars.set_data([])
            return
        self.bars.set_data(self.service.category_counts(self._frame, column, limit=10), theme.INDIGO)

    def _update_correlations(self) -> None:
        if self._frame is None:
            self.corr_table.setRowCount(0)
            return
        correlations = self.service.correlations(self._frame)
        if correlations.empty:
            self.corr_table.setRowCount(1)
            self.corr_table.setColumnCount(1)
            self.corr_table.setHorizontalHeaderLabels(["—"])
            self.corr_table.setVerticalHeaderLabels(["no numeric pairs"])
            self.corr_table.setItem(0, 0, QTableWidgetItem("Need at least two numeric columns"))
            return
        columns = list(correlations.columns)
        self.corr_table.setRowCount(len(columns))
        self.corr_table.setColumnCount(len(columns))
        self.corr_table.setHorizontalHeaderLabels([str(c)[:16] for c in columns])
        self.corr_table.setVerticalHeaderLabels([str(c)[:16] for c in columns])
        for row, _row_name in enumerate(columns):
            for column, _column_name in enumerate(columns):
                value = correlations.iloc[row, column]
                item = QTableWidgetItem(f"{value:.2f}")
                item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                if row != column:
                    intensity = min(1.0, abs(float(value)))
                    base = theme.INDIGO if value >= 0 else theme.AMBER
                    item.setBackground(_mix(base, intensity))
                self.corr_table.setItem(row, column, item)
        self.corr_table.resizeColumnsToContents()

    # ------------------------------------------------------------------ export
    def _export_pdf(self) -> None:
        if self._frame is None or not self._stats:
            self.ctx.notify("Profile a table before exporting a report", "amber")
            return
        workspace = self.ctx.workspaces.active
        start_dir = self.ctx.settings.get("last_export_dir") or str(self.ctx.paths.export_dir)
        path, _selected = QFileDialog.getSaveFileName(
            self,
            "Export analytics PDF",
            str(Path(start_dir) / f"{workspace.name if workspace else 'nexus'}-{self._table}-analytics.pdf"),
            "PDF documents (*.pdf)",
        )
        if not path:
            return
        top_values: list[tuple[str, float]] = []
        column = self.category_combo.currentText()
        if self._frame is not None and column and not column.startswith("no "):
            top_values = self.service.category_counts(self._frame, column, limit=8)
        try:
            target = export_analytics_pdf(
                path,
                database=workspace.path if workspace else "",
                table=self._table or "",
                metrics=self._metrics,
                stats=self._stats,
                top_values=top_values,
                chart_label=column,
            )
        except Exception as exc:
            self.ctx.notify(f"PDF export failed: {exc}", "red")
            return
        self.ctx.settings.set("last_export_dir", str(Path(target).parent))
        self.ctx.notify(f"Analytics PDF written to {target.name}", "green")

    def on_show(self) -> None:
        if self.ctx.workspaces.active is None:
            self._reload_tables()


def _mix(color_hex: str, intensity: float):
    from PySide6.QtGui import QColor

    color = QColor(color_hex)
    color.setAlphaF(0.08 + 0.32 * max(0.0, min(1.0, intensity)))
    return color
