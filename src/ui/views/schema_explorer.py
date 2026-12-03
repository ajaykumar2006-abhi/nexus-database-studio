"""Schema explorer: relationship diagram plus detailed table inspection."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QScrollArea,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from .. import theme
from ..context import AppContext
from ..widgets.panels import Chip, EmptyState, Panel, make_button
from ..widgets.schema_tree import RelationshipDiagram


def _cell(text: str, mono: bool = False) -> QTableWidgetItem:
    item = QTableWidgetItem(text)
    item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
    if mono:
        item.setFont(theme.mono_font(10))
    return item


class SchemaExplorerView(QWidget):
    title = "Schema"
    subtitle = "Every table, column, index and foreign key in the active database"
    key = "schema"

    def __init__(self, ctx: AppContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.ctx = ctx
        self._table_name: str | None = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)

        header = QHBoxLayout()
        intro = QVBoxLayout()
        intro.setSpacing(2)
        title = QLabel("Schema Explorer")
        title.setObjectName("PageTitle")
        self.hint = QLabel("Open a database to inspect its structure.")
        self.hint.setObjectName("PageHint")
        self.hint.setWordWrap(True)
        intro.addWidget(title)
        intro.addWidget(self.hint)
        header.addLayout(intro, 1)
        self.refresh_button = make_button("Refresh schema", quiet=True, icon="refresh")
        self.preview_button = make_button("Preview rows", quiet=True, icon="table")
        self.query_button = make_button("SELECT * query", primary=True, icon="query")
        header.addWidget(self.refresh_button)
        header.addWidget(self.preview_button)
        header.addWidget(self.query_button)
        layout.addLayout(header)

        self.empty = EmptyState(
            "No schema loaded",
            "Open a SQLite database from the Workspace screen; NEXUS reads its tables with a read-only connection.",
            "▤",
        )
        layout.addWidget(self.empty, 1)

        self.body = QWidget()
        body_layout = QVBoxLayout(self.body)
        body_layout.setContentsMargins(0, 0, 0, 0)
        body_layout.setSpacing(10)

        diagram_panel = Panel()
        heading_row = QHBoxLayout()
        heading = QLabel("RELATIONSHIPS (FOREIGN KEYS)")
        heading.setObjectName("SectionTitle")
        self.diagram_chip = Chip("0 relationships", "indigo")
        heading_row.addWidget(heading)
        heading_row.addStretch(1)
        heading_row.addWidget(self.diagram_chip)
        diagram_panel.layout().addLayout(heading_row)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.diagram = RelationshipDiagram()
        self.diagram.tableActivated.connect(self.select_table)
        self.scroll.setWidget(self.diagram)
        self.scroll.setMinimumHeight(170)
        diagram_panel.layout().addWidget(self.scroll, 1)
        body_layout.addWidget(diagram_panel, 3)

        details = Panel()
        self.detail_header = QLabel("Select a table")
        self.detail_header.setStyleSheet(f"color: {theme.INK}; font-size: 15px; font-weight: 600;")
        self.detail_meta = QLabel("")
        self.detail_meta.setObjectName("Small")
        details.layout().addWidget(self.detail_header)
        details.layout().addWidget(self.detail_meta)

        split = QSplitter(Qt.Orientation.Horizontal)
        self.columns_table = QTableWidget(0, 5)
        self.columns_table.setAccessibleName("Column definitions")
        self.columns_table.setHorizontalHeaderLabels(["Column", "Type", "NOT NULL", "Default", "Key"])
        self.columns_table.verticalHeader().setVisible(False)
        self.columns_table.setAlternatingRowColors(True)
        self.columns_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        split.addWidget(self.columns_table)

        side_scroll = QScrollArea()
        side_scroll.setWidgetResizable(True)
        side_scroll.setMinimumWidth(220)
        side_scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        side = QWidget()
        side_layout = QVBoxLayout(side)
        side_layout.setContentsMargins(0, 0, 0, 0)
        side_layout.setSpacing(4)
        side_scroll.setWidget(side)
        for label in ("INDEXES", "FOREIGN KEYS", "DEFINITION"):
            heading = QLabel(label)
            heading.setObjectName("SectionTitle")
            side_layout.addWidget(heading)
            if label == "DEFINITION":
                self.definition = QLabel("—")
                self.definition.setWordWrap(True)
                self.definition.setObjectName("Mono")
                side_layout.addWidget(self.definition, 1)
            else:
                widget = QLabel("—")
                widget.setWordWrap(True)
                widget.setObjectName("Small")
                side_layout.addWidget(widget)
                if label == "INDEXES":
                    self.indexes_label = widget
                else:
                    self.fks_label = widget
        split.addWidget(side_scroll)
        split.setSizes([520, 320])
        details.layout().addWidget(split, 1)
        body_layout.addWidget(details, 4)

        layout.addWidget(self.body, 1)

        self.refresh_button.clicked.connect(self._refresh)
        self.preview_button.clicked.connect(self._preview)
        self.query_button.clicked.connect(self._select_all)

        self.ctx.workspaces.activeChanged.connect(lambda _ws: self._reload())
        self._reload()

    # ---------------------------------------------------------------- loading
    def _reload(self) -> None:
        workspace = self.ctx.workspaces.active
        self.empty.setVisible(workspace is None)
        self.body.setVisible(workspace is not None)
        if workspace is None:
            self.hint.setText("Open a database to inspect its structure.")
            return
        schema = workspace.schema
        relationships = sum(len(table.foreign_keys) for table in schema.all_relations())
        self.diagram_chip.set_status(f"{relationships} relationship(s)", "indigo")
        self.hint.setText(
            f"{schema.table_count} tables · {len(schema.views)} views · {schema.total_rows():,} rows · "
            f"{schema.encoding} · page size {schema.page_size} · SQLite {schema.sqlite_version or '—'}"
        )
        self.diagram.set_schema(schema)
        if schema.tables:
            self.select_table(self._table_name or schema.tables[0].name)
        else:
            self.detail_header.setText("No tables")
            self.columns_table.setRowCount(0)

    def _refresh(self) -> None:
        workspace = self.ctx.workspaces.active
        if workspace is None:
            return
        self.ctx.workspaces.refresh(workspace.path)
        self._reload()
        self.ctx.notify("Schema re-read from the database file", "indigo")

    # ----------------------------------------------------------------- detail
    def select_table(self, name: str) -> None:
        workspace = self.ctx.workspaces.active
        if workspace is None:
            return
        table = workspace.schema.find(name)
        if table is None:
            return
        self._table_name = table.name
        self.detail_header.setText(f"{table.name}  ·  {table.kind}")
        rows = f"{table.row_count:,} rows" if table.row_count is not None else "row count unavailable"
        self.detail_meta.setText(
            f"{rows} · {len(table.columns)} columns · {len(table.indexes)} indexes · "
            f"{len(table.foreign_keys)} foreign keys"
        )
        self.columns_table.setRowCount(len(table.columns))
        for row, column in enumerate(table.columns):
            self.columns_table.setItem(row, 0, _cell(column.name, mono=True))
            self.columns_table.setItem(row, 1, _cell(column.type or "—", mono=True))
            self.columns_table.setItem(row, 2, _cell("yes" if column.not_null else ""))
            self.columns_table.setItem(row, 3, _cell("" if column.default is None else str(column.default), mono=True))
            self.columns_table.setItem(row, 4, _cell("PK" if column.primary_key else ""))
        self.columns_table.resizeRowsToContents()

        self.indexes_label.setText(
            "\n".join(
                f"{index.name}{' (unique)' if index.unique else ''}\n    on {', '.join(index.columns) or '—'}"
                for index in table.indexes
            )
            or "No explicit indexes."
        )
        self.fks_label.setText(
            "\n".join(
                f"{fk.column} → {fk.referenced_table}.{fk.referenced_column}"
                for fk in table.foreign_keys
            )
            or "No foreign keys."
        )
        self.definition.setText(table.sql or "No stored CREATE statement (internal or view).")

    # ---------------------------------------------------------------- actions
    def _preview(self) -> None:
        if not self._table_name:
            return
        sql = self._build_select(100)
        self.ctx.studio_open_sql(sql)

    def _select_all(self) -> None:
        if not self._table_name:
            return
        self.ctx.studio_open_sql(self._build_select(200))

    def _build_select(self, limit: int) -> str:
        name = (self._table_name or "").replace('"', '""')
        return f'SELECT *\nFROM "{name}"\nLIMIT {limit};'

    def on_show(self) -> None:
        self._reload()
