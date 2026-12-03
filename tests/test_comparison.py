"""Schema comparison and drift detection."""

from __future__ import annotations

import shutil
import sqlite3

from src.database.introspection import read_schema
from src.services.comparison import compare_schemas, summarize_diff
from src.services.sample_db import create_sample_database


def test_identical_database_has_no_differences(paths):
    first = create_sample_database(paths.samples_dir / "a.db")
    second = paths.samples_dir / "b.db"
    shutil.copyfile(first, second)
    diff = compare_schemas(read_schema(str(first)), read_schema(str(second)))
    assert diff.identical
    assert "match" in summarize_diff(diff)


def test_detects_schema_and_row_drift(paths):
    baseline = create_sample_database(paths.samples_dir / "base.db")
    drifted = paths.samples_dir / "drifted.db"
    shutil.copyfile(baseline, drifted)
    connection = sqlite3.connect(drifted)
    try:
        connection.executescript(
            """
            CREATE TABLE audit_log (
                id INTEGER PRIMARY KEY,
                order_id INTEGER REFERENCES orders(id),
                event TEXT NOT NULL
            );
            CREATE INDEX idx_orders_status ON orders(status);
            ALTER TABLE orders ADD COLUMN tracking_code TEXT;
            DELETE FROM orders WHERE id > 880;
            """
        )
        connection.commit()
    finally:
        connection.close()

    diff = compare_schemas(read_schema(str(baseline)), read_schema(str(drifted)))
    assert "audit_log" in diff.tables_added
    assert diff.tables_removed == []
    assert "orders" in diff.tables_changed
    assert any("tracking_code" in change for change in diff.column_changes["orders"])
    assert "orders" in diff.index_changes
    assert diff.row_count_changes["orders"] == (900, 880)
    assert not diff.identical
    assert "added table" in summarize_diff(diff)


def test_removed_table_is_reported(paths):
    baseline = create_sample_database(paths.samples_dir / "full.db")
    reduced = paths.samples_dir / "reduced.db"
    shutil.copyfile(baseline, reduced)
    connection = sqlite3.connect(reduced)
    try:
        connection.execute("DROP TABLE employees")
        connection.commit()
    finally:
        connection.close()
    diff = compare_schemas(read_schema(str(baseline)), read_schema(str(reduced)))
    assert "employees" in diff.tables_removed


def test_type_change_is_reported(paths):
    baseline = create_sample_database(paths.samples_dir / "typed.db")
    altered = paths.samples_dir / "altered.db"
    shutil.copyfile(baseline, altered)
    connection = sqlite3.connect(altered)
    try:
        connection.executescript(
            """
            CREATE TABLE products_new (
                id INTEGER PRIMARY KEY,
                sku TEXT UNIQUE,
                name TEXT NOT NULL,
                category TEXT,
                unit_price INTEGER,
                stock INTEGER
            );
            INSERT INTO products_new SELECT id, sku, name, category, unit_price, stock FROM products;
            DROP TABLE products;
            ALTER TABLE products_new RENAME TO products;
            """
        )
        connection.commit()
    finally:
        connection.close()
    diff = compare_schemas(read_schema(str(baseline)), read_schema(str(altered)))
    changes = diff.column_changes.get("products", [])
    assert any("unit_price" in change and "→" in change for change in changes)


def test_comparison_reports_no_false_positives(paths):
    baseline = create_sample_database(paths.samples_dir / "c.db")
    diff = compare_schemas(read_schema(str(baseline)), read_schema(str(baseline)))
    assert diff.identical
    assert diff.tables_added == []
    assert diff.row_count_changes == {}
