"""Schema and row-count comparison between two SQLite databases."""

from __future__ import annotations

from ..core.models import SchemaDiff, SchemaSnapshot


def compare_schemas(left: SchemaSnapshot, right: SchemaSnapshot) -> SchemaDiff:
    """Compare two schemas, returning a structured diff.

    ``left`` is treated as the reference ("before"); ``right`` as the current
    state ("after").
    """

    left_tables = {table.name.lower(): table for table in left.all_relations()}
    right_tables = {table.name.lower(): table for table in right.all_relations()}
    diff = SchemaDiff()

    for name in sorted(right_tables):
        if name not in left_tables:
            diff.tables_added.append(right_tables[name].name)
    for name in sorted(left_tables):
        if name not in right_tables:
            diff.tables_removed.append(left_tables[name].name)

    for name in sorted(set(left_tables) & set(right_tables)):
        before = left_tables[name]
        after = right_tables[name]
        changes: list[str] = []

        before_columns = {column.name.lower(): column for column in before.columns}
        after_columns = {column.name.lower(): column for column in after.columns}
        for column in after_columns.values():
            if column.name.lower() not in before_columns:
                changes.append(f"+ column {column.name} ({column.type or 'untyped'})")
            else:
                old = before_columns[column.name.lower()]
                if (old.type or "").upper() != (column.type or "").upper():
                    changes.append(f"~ column {column.name}: {old.type or 'untyped'} → {column.type or 'untyped'}")
                if old.not_null != column.not_null:
                    changes.append(
                        f"~ column {column.name}: NOT NULL {old.not_null} → {column.not_null}"
                    )
                if old.primary_key != column.primary_key:
                    changes.append(
                        f"~ column {column.name}: primary key {old.primary_key} → {column.primary_key}"
                    )
        for column in before_columns.values():
            if column.name.lower() not in after_columns:
                changes.append(f"- column {column.name} ({column.type or 'untyped'})")

        before_indexes = {index.name.lower(): index for index in before.indexes}
        after_indexes = {index.name.lower(): index for index in after.indexes}
        index_changes: list[str] = []
        for name_key, index in after_indexes.items():
            if name_key not in before_indexes:
                index_changes.append(f"+ index {index.name} on ({', '.join(index.columns)})")
            else:
                old = before_indexes[name_key]
                if [c.lower() for c in old.columns] != [c.lower() for c in index.columns]:
                    index_changes.append(
                        f"~ index {index.name}: ({', '.join(old.columns)}) → ({', '.join(index.columns)})"
                    )
                if old.unique != index.unique:
                    index_changes.append(f"~ index {index.name}: unique {old.unique} → {index.unique}")
        for name_key, index in before_indexes.items():
            if name_key not in after_indexes:
                index_changes.append(f"- index {index.name}")

        if changes:
            diff.tables_changed.append(after.name)
            diff.column_changes[after.name] = changes
        if index_changes:
            diff.index_changes[after.name] = index_changes
        if before.row_count is not None and after.row_count is not None and before.row_count != after.row_count:
            diff.row_count_changes[after.name] = (before.row_count, after.row_count)

    return diff


def summarize_diff(diff: SchemaDiff) -> str:
    if diff.identical:
        return "Schemas and row counts match."
    parts = [
        f"{len(diff.tables_added)} added table(s)",
        f"{len(diff.tables_removed)} removed table(s)",
        f"{len(diff.tables_changed)} changed table(s)",
        f"{len(diff.row_count_changes)} table(s) with different row counts",
    ]
    return " · ".join(parts)
