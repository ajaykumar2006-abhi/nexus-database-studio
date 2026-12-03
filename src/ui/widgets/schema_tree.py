"""Schema tree explorer and relationship diagram."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QAction, QColor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QApplication,
    QLabel,
    QLineEdit,
    QMenu,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ...core.models import SchemaSnapshot, TableInfo
from .. import theme


class SchemaTree(QWidget):
    """Tree of databases → tables → columns / indexes / foreign keys."""

    tableSelected = Signal(str)
    previewRequested = Signal(str)
    queryRequested = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        self.search = QLineEdit()
        self.search.setPlaceholderText("Filter tables and columns…")
        self.search.setClearButtonEnabled(True)
        layout.addWidget(self.search)

        self.tree = QTreeWidget()
        self.tree.setAccessibleName("Database schema")
        self.tree.setHeaderHidden(True)
        self.tree.setColumnCount(2)
        self.tree.setIndentation(14)
        self.tree.setAlternatingRowColors(False)
        self.tree.setUniformRowHeights(True)
        self.tree.setAnimated(True)
        self.tree.header().setStretchLastSection(False)
        self.tree.setColumnWidth(0, 190)
        layout.addWidget(self.tree, 1)

        self.summary = QLabel("No database open")
        self.summary.setObjectName("Small")
        layout.addWidget(self.summary)

        self._schema: SchemaSnapshot | None = None
        self.search.textChanged.connect(self._apply_filter)
        self.tree.itemDoubleClicked.connect(self._on_double_click)
        self.tree.itemSelectionChanged.connect(self._on_selection)
        self.tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._show_menu)

    # ------------------------------------------------------------------ build
    def set_schema(self, schema: SchemaSnapshot | None) -> None:
        self._schema = schema
        self.tree.clear()
        if schema is None:
            self.summary.setText("No database open")
            return
        for relation in schema.all_relations():
            table_item = QTreeWidgetItem([relation.name, ""])
            table_item.setData(0, Qt.ItemDataRole.UserRole, ("table", relation.name))
            table_item.setIcon(
                0,
                theme.make_icon("table" if relation.kind == "table" else "results", theme.INDIGO_DARK, 14),
            )
            if relation.row_count is not None:
                count_item = QTreeWidgetItem(["", f"{relation.row_count:,} rows"])
                count_item.setForeground(1, QColor(theme.MUTED))
                table_item.addChild(count_item)

            columns_root = QTreeWidgetItem([f"Columns ({len(relation.columns)})", ""])
            columns_root.setData(0, Qt.ItemDataRole.UserRole, ("group", relation.name))
            for column in relation.columns:
                marker = "PK" if column.primary_key else ("NN" if column.not_null else "")
                child = QTreeWidgetItem([column.name, f"{column.type or '—'} {marker}".strip()])
                child.setData(0, Qt.ItemDataRole.UserRole, ("column", relation.name, column.name))
                child.setIcon(0, theme.make_icon("key" if column.primary_key else "column", theme.MUTED, 12))
                child.setForeground(1, QColor(theme.MUTED))
                columns_root.addChild(child)
            table_item.addChild(columns_root)

            if relation.indexes:
                index_root = QTreeWidgetItem([f"Indexes ({len(relation.indexes)})", ""])
                index_root.setData(0, Qt.ItemDataRole.UserRole, ("group", relation.name))
                for index in relation.indexes:
                    label = f"{index.name}"
                    child = QTreeWidgetItem([label, ", ".join(index.columns)])
                    child.setIcon(0, theme.make_icon("index", theme.MUTED, 12))
                    child.setForeground(1, QColor(theme.MUTED))
                    index_root.addChild(child)
                table_item.addChild(index_root)

            if relation.foreign_keys:
                fk_root = QTreeWidgetItem([f"Foreign keys ({len(relation.foreign_keys)})", ""])
                fk_root.setData(0, Qt.ItemDataRole.UserRole, ("group", relation.name))
                for fk in relation.foreign_keys:
                    child = QTreeWidgetItem([fk.column, f"→ {fk.referenced_table}.{fk.referenced_column}"])
                    child.setIcon(0, theme.make_icon("key", theme.MUTED, 12))
                    child.setForeground(1, QColor(theme.MUTED))
                    fk_root.addChild(child)
                table_item.addChild(fk_root)

            self.tree.addTopLevelItem(table_item)
            table_item.setExpanded(False)

        self.summary.setText(
            f"{schema.table_count} tables · {len(schema.views)} views · "
            f"{schema.total_rows():,} rows · {schema.file_size / 1024 / 1024:.1f} MB"
        )
        self._apply_filter(self.search.text())

    def set_empty(self, message: str = "No database open") -> None:
        self.tree.clear()
        self.summary.setText(message)
        self._schema = None

    # ---------------------------------------------------------------- actions
    def _selected_table(self) -> str | None:
        items = self.tree.selectedItems()
        if not items:
            return None
        data = items[0].data(0, Qt.ItemDataRole.UserRole)
        if isinstance(data, tuple) and len(data) >= 2:
            return str(data[1])
        return items[0].text(0)

    def _on_double_click(self, item: QTreeWidgetItem, _column: int) -> None:
        data = item.data(0, Qt.ItemDataRole.UserRole)
        if isinstance(data, tuple) and data and data[0] == "table":
            self.previewRequested.emit(str(data[1]))

    def _on_selection(self) -> None:
        table = self._selected_table()
        if table:
            self.tableSelected.emit(table)

    def _build_menu(self, item: QTreeWidgetItem) -> QMenu | None:
        """Build the context menu for ``item`` (separated from showing it so the
        actions can be exercised without a modal event loop)."""

        data = item.data(0, Qt.ItemDataRole.UserRole)
        if not isinstance(data, tuple) or not data:
            return None
        kind = data[0]
        table = data[1] if len(data) > 1 else item.text(0)
        menu = QMenu(self)
        preview = QAction("Preview first 100 rows", self)
        preview.triggered.connect(lambda: self.previewRequested.emit(str(table)))
        select_all = QAction("Open SELECT * query", self)
        select_all.triggered.connect(lambda: self.queryRequested.emit(str(table)))
        describe = QAction("Describe with PRAGMA table_info", self)
        describe.triggered.connect(lambda: self.queryRequested.emit(f"__describe__:{table}"))
        copy = QAction("Copy name", self)
        copy.triggered.connect(lambda: QApplication.clipboard().setText(item.text(0)))
        menu.addAction(preview)
        menu.addAction(select_all)
        menu.addAction(describe)
        menu.addSeparator()
        menu.addAction(copy)
        if kind == "column":
            reveal = QAction("Open column query", self)
            reveal.triggered.connect(
                lambda: self.queryRequested.emit(f"__column__:{data[1]}:{data[2]}")
            )
            menu.insertAction(preview, reveal)
        return menu

    def _show_menu(self, position) -> None:
        item = self.tree.itemAt(position)
        if item is None:
            return
        menu = self._build_menu(item)
        if menu is None:
            return
        menu.exec(self.tree.viewport().mapToGlobal(position))

    def _apply_filter(self, text: str) -> None:
        needle = text.strip().lower()
        root = self.tree.invisibleRootItem()
        for index in range(root.childCount()):
            table_item = root.child(index)
            name_match = needle in table_item.text(0).lower()
            child_match = False
            for child_index in range(table_item.childCount()):
                child = table_item.child(child_index)
                match = needle in child.text(0).lower() or needle in child.text(1).lower()
                child.setHidden(bool(needle) and not match and not name_match)
                child_match = child_match or match
            table_item.setHidden(bool(needle) and not name_match and not child_match)
            if needle and (name_match or child_match):
                table_item.setExpanded(True)


class RelationshipDiagram(QWidget):
    """Interactive ER-style diagram drawn from real foreign keys."""

    tableActivated = Signal(str)

    CARD_WIDTH = 208
    ROW_HEIGHT = 16
    HEADER_HEIGHT = 30
    MAX_COLUMNS = 9

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._schema: SchemaSnapshot | None = None
        self._positions: dict[str, QPointF] = {}
        self._sizes: dict[str, QSize] = {}
        self.setMinimumSize(680, 420)
        self.setMouseTracking(True)

    def set_schema(self, schema: SchemaSnapshot | None) -> None:
        self._schema = schema
        self._layout_cards()
        self.update()

    # ------------------------------------------------------------------ layout
    def _layout_cards(self) -> None:
        self._positions.clear()
        self._sizes.clear()
        if self._schema is None:
            return
        tables = self._schema.tables
        columns = max(1, min(4, (self.width() - 40) // (self.CARD_WIDTH + 36)))
        column_width = self.CARD_WIDTH + 44
        for index, table in enumerate(tables):
            row, col = divmod(index, columns)
            visible_columns = min(len(table.columns), self.MAX_COLUMNS)
            height = self.HEADER_HEIGHT + visible_columns * self.ROW_HEIGHT + 12
            self._sizes[table.name] = QSize(self.CARD_WIDTH, height)
            self._positions[table.name] = QPointF(22 + col * column_width, 22 + row * 190)

    def sizeHint(self) -> QSize:  # noqa: N802
        if not self._positions:
            return QSize(720, 460)
        max_x = max(pos.x() for pos in self._positions.values()) + self.CARD_WIDTH + 40
        max_y = max(pos.y() for pos in self._positions.values()) + 190
        return QSize(int(max_x), int(max_y))

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._layout_cards()

    # ------------------------------------------------------------------ paint
    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.fillRect(self.rect(), QColor(theme.WHITE))
        if self._schema is None or not self._schema.tables:
            painter.setPen(QColor(theme.MUTED))
            painter.setFont(theme.ui_font(12))
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "Open a database to visualise its relationships")
            painter.end()
            return

        self._draw_links(painter)
        for table in self._schema.tables:
            self._draw_card(painter, table)
        painter.end()

    def _draw_links(self, painter: QPainter) -> None:
        assert self._schema is not None
        painter.setPen(QPen(QColor("#BFB6E8"), 1.2))
        for table in self._schema.tables:
            origin = self._positions.get(table.name)
            if origin is None:
                continue
            for fk in table.foreign_keys:
                target = self._positions.get(fk.referenced_table)
                if target is None:
                    continue
                start = QPointF(origin.x() + self.CARD_WIDTH, origin.y() + 16)
                end = QPointF(target.x(), target.y() + 16)
                path = QPainterPath(start)
                mid_x = (start.x() + end.x()) / 2
                path.cubicTo(QPointF(mid_x, start.y()), QPointF(mid_x, end.y()), end)
                painter.drawPath(path)
                painter.setBrush(QColor(theme.INDIGO))
                painter.drawEllipse(end, 3, 3)
                painter.setBrush(Qt.BrushStyle.NoBrush)

    def _draw_card(self, painter: QPainter, table: TableInfo) -> None:
        position = self._positions.get(table.name)
        size = self._sizes.get(table.name)
        if position is None or size is None:
            return
        rect = QRectF(position, size)
        painter.setPen(QPen(QColor(theme.BORDER), 1))
        painter.setBrush(QColor("#FBFAF7"))
        painter.drawRoundedRect(rect, 6, 6)

        header = QRectF(rect.x(), rect.y(), rect.width(), self.HEADER_HEIGHT)
        path = QPainterPath()
        path.addRoundedRect(header, 6, 6)
        painter.fillPath(path, QColor("#EDE9F9"))
        painter.setPen(QPen(QColor(theme.BORDER), 1))
        painter.drawLine(header.bottomLeft(), header.bottomRight())

        painter.setPen(QColor(theme.INK))
        painter.setFont(theme.ui_font(12, QFont.Weight.DemiBold))
        painter.drawText(header.adjusted(10, 0, -10, 0), Qt.AlignmentFlag.AlignVCenter, table.name)
        painter.setPen(QColor(theme.MUTED))
        painter.setFont(theme.mono_font(8))
        count = f"{table.row_count:,}" if table.row_count is not None else "?"
        painter.drawText(
            header.adjusted(0, 0, -10, 0), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, count
        )

        visible = table.columns[: self.MAX_COLUMNS]
        for index, column in enumerate(visible):
            y = header.bottom() + 4 + index * self.ROW_HEIGHT
            if column.primary_key:
                painter.setPen(QColor(theme.INDIGO))
                painter.setFont(theme.mono_font(8, QFont.Weight.DemiBold))
                painter.drawText(QRectF(rect.x() + 8, y, 16, 12), Qt.AlignmentFlag.AlignLeft, "PK")
            else:
                fk = next((key for key in table.foreign_keys if key.column == column.name), None)
                painter.setPen(QColor(theme.AMBER if fk else theme.BORDER))
                painter.setFont(theme.mono_font(8))
                painter.drawText(QRectF(rect.x() + 8, y, 16, 12), Qt.AlignmentFlag.AlignLeft, "FK" if fk else "·")
            painter.setPen(QColor(theme.INK_SOFT))
            painter.setFont(theme.ui_font(10))
            painter.drawText(QRectF(rect.x() + 26, y - 1, rect.width() - 96, 14), Qt.AlignmentFlag.AlignLeft, column.name)
            painter.setPen(QColor(theme.MUTED))
            painter.setFont(theme.mono_font(8))
            painter.drawText(
                QRectF(rect.x() + rect.width() - 70, y, 62, 12),
                Qt.AlignmentFlag.AlignRight,
                (column.type or "—")[:10],
            )
        if len(table.columns) > self.MAX_COLUMNS:
            painter.setPen(QColor(theme.MUTED))
            painter.setFont(theme.mono_font(8))
            painter.drawText(
                QRectF(rect.x() + 10, rect.bottom() - 12, rect.width() - 20, 10),
                Qt.AlignmentFlag.AlignLeft,
                f"+{len(table.columns) - self.MAX_COLUMNS} more columns",
            )

    # ------------------------------------------------------------------- mouse
    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802
        for name, position in self._positions.items():
            size = self._sizes.get(name)
            if size and QRectF(position, size).contains(event.position()):
                self.tableActivated.emit(name)
                return
        super().mouseDoubleClickEvent(event)
