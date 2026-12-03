"""Schema introspection against the real sample database."""

from __future__ import annotations

from src.database.introspection import database_overview, read_schema, table_preview


def test_schema_lists_every_table(schema):
    names = [table.name for table in schema.tables]
    assert names == ["customers", "employees", "order_items", "orders", "products"]
    assert schema.table_count == 5
    assert schema.total_rows() > 3000
    assert schema.file_size > 0
    assert schema.page_size > 0
    assert schema.encoding


def test_columns_types_and_primary_keys(schema):
    orders = schema.find("orders")
    assert orders is not None
    columns = {column.name: column for column in orders.columns}
    assert list(columns) == ["id", "customer_id", "order_date", "status", "channel", "total"]
    assert columns["id"].primary_key is True
    assert columns["customer_id"].not_null is True
    assert columns["total"].type.upper().startswith(("REAL", "NUM", "DEC"))
    assert orders.primary_key == ["id"]


def test_foreign_keys_are_discovered(schema):
    items = schema.find("order_items")
    assert items is not None
    targets = {(fk.column, fk.referenced_table, fk.referenced_column) for fk in items.foreign_keys}
    assert ("order_id", "orders", "id") in targets
    assert ("product_id", "products", "id") in targets


def test_indexes_are_discovered(schema):
    order_items = schema.find("order_items")
    assert order_items is not None
    assert order_items.indexes, "order_items should declare an index"
    assert any(index.columns for index in order_items.indexes)


def test_row_counts_are_measured(schema):
    counts = {table.name: table.row_count for table in schema.tables}
    assert counts["customers"] == 240
    assert counts["orders"] == 900
    assert counts["products"] == 17


def test_read_schema_can_skip_row_counts(sample_db):
    lightweight = read_schema(str(sample_db), include_row_counts=False)
    assert all(table.row_count is None for table in lightweight.tables)
    assert lightweight.total_rows() == 0


def test_table_preview_supports_pagination(sample_db):
    first = table_preview(str(sample_db), "orders", limit=5, offset=0)
    second = table_preview(str(sample_db), "orders", limit=5, offset=5)
    assert first["columns"][0] == "id"
    assert len(first["rows"]) == 5
    assert [row[0] for row in first["rows"]] != [row[0] for row in second["rows"]]


def test_table_preview_quotes_identifiers(sample_db):
    import sqlite3

    import pytest

    with pytest.raises(sqlite3.OperationalError):
        table_preview(str(sample_db), "orders; DROP TABLE orders", limit=1)
    with pytest.raises(sqlite3.OperationalError):
        table_preview(str(sample_db), 'orders" WHERE 1=1 --', limit=1)
    assert read_schema(str(sample_db)).find("orders").row_count == 900


def test_database_overview(sample_db):
    overview = database_overview(str(sample_db))
    assert len(overview["tables"]) >= 5
    assert overview["triggers"] == []
    assert overview["total_rows"] > 3000
    assert overview["size"] > 0
