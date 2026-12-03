"""Typed data structures used across NEXUS."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any


@dataclass(slots=True)
class ColumnInfo:
    name: str
    type: str = ""
    not_null: bool = False
    default: Any = None
    primary_key: bool = False
    position: int = 0
    hidden: bool = False


@dataclass(slots=True)
class IndexInfo:
    name: str
    unique: bool = False
    origin: str = ""
    columns: list[str] = field(default_factory=list)
    partial: bool = False


@dataclass(slots=True)
class ForeignKeyInfo:
    id: int
    column: str
    referenced_table: str
    referenced_column: str
    on_update: str = ""
    on_delete: str = ""


@dataclass(slots=True)
class TableInfo:
    name: str
    kind: str = "table"  # "table" or "view"
    columns: list[ColumnInfo] = field(default_factory=list)
    indexes: list[IndexInfo] = field(default_factory=list)
    foreign_keys: list[ForeignKeyInfo] = field(default_factory=list)
    row_count: int | None = None
    sql: str = ""

    @property
    def column_names(self) -> list[str]:
        return [column.name for column in self.columns]

    @property
    def primary_key(self) -> list[str]:
        return [column.name for column in self.columns if column.primary_key]


@dataclass(slots=True)
class SchemaSnapshot:
    path: str
    tables: list[TableInfo] = field(default_factory=list)
    views: list[TableInfo] = field(default_factory=list)
    file_size: int = 0
    page_size: int = 0
    page_count: int = 0
    encoding: str = "UTF-8"
    user_version: int = 0
    sqlite_version: str = ""

    @property
    def table_count(self) -> int:
        return len(self.tables)

    def all_relations(self) -> list[TableInfo]:
        return [*self.tables, *self.views]

    def find(self, name: str) -> TableInfo | None:
        lowered = name.lower()
        for relation in self.all_relations():
            if relation.name.lower() == lowered:
                return relation
        return None

    def total_rows(self) -> int:
        return sum(table.row_count or 0 for table in self.tables)


@dataclass(slots=True)
class QueryResult:
    columns: list[str]
    rows: list[tuple[Any, ...]]
    elapsed_ms: float
    truncated: bool = False
    statement_type: str = "SELECT"
    row_count: int = 0
    notices: list[str] = field(default_factory=list)

    def as_dicts(self) -> list[dict[str, Any]]:
        return [dict(zip(self.columns, row, strict=False)) for row in self.rows]


@dataclass(slots=True)
class QueryHistoryEntry:
    id: int | None = None
    ts: float = field(default_factory=time.time)
    database: str = ""
    sql: str = ""
    duration_ms: float = 0.0
    row_count: int = 0
    status: str = "ok"
    error: str = ""
    saved: bool = False
    name: str = ""


@dataclass(slots=True)
class DbWorkspace:
    path: str
    schema: SchemaSnapshot
    opened_at: float = field(default_factory=time.time)

    @property
    def name(self) -> str:
        from pathlib import Path

        return Path(self.path).stem

    @property
    def size(self) -> int:
        return self.schema.file_size


@dataclass(slots=True)
class ColumnStat:
    name: str
    kind: str
    nulls: int
    distinct: int
    minimum: Any = None
    maximum: Any = None
    mean: float | None = None
    top_values: list[tuple[Any, int]] = field(default_factory=list)


@dataclass(slots=True)
class SchemaDiff:
    tables_added: list[str] = field(default_factory=list)
    tables_removed: list[str] = field(default_factory=list)
    tables_changed: list[str] = field(default_factory=list)
    column_changes: dict[str, list[str]] = field(default_factory=dict)
    index_changes: dict[str, list[str]] = field(default_factory=dict)
    row_count_changes: dict[str, tuple[int, int]] = field(default_factory=dict)

    @property
    def identical(self) -> bool:
        return not (
            self.tables_added
            or self.tables_removed
            or self.tables_changed
            or self.row_count_changes
        )
