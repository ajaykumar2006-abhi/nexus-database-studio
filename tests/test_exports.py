"""CSV, JSON, Excel and PDF exports of real query results."""

from __future__ import annotations

import csv
import json

import pytest
from openpyxl import load_workbook

from src.core.models import ColumnStat, QueryResult
from src.services.exports import ExportError, export_analytics_pdf, export_result


@pytest.fixture()
def result() -> QueryResult:
    return QueryResult(
        columns=["id", "name", "total"],
        rows=[(1, "alpha", 12.5), (2, "beta", 40.0), (3, "gamma", None)],
        elapsed_ms=1.2,
        row_count=3,
        statement_type="select",
    )


def test_export_csv(result, tmp_path):
    target = export_result(result, tmp_path / "rows.csv", "csv", database="demo.db", sql="SELECT 1;")
    with target.open(newline="", encoding="utf-8") as handle:
        rows = list(csv.reader(handle))
    assert rows[0] == ["id", "name", "total"]
    assert len(rows) == 4
    assert rows[1][1] == "alpha"
    assert rows[3][2] == ""  # NULL is written as an empty cell


def test_export_json(result, tmp_path):
    target = export_result(result, tmp_path / "rows.json", "json", database="demo.db", sql="SELECT 1;")
    payload = json.loads(target.read_text(encoding="utf-8"))
    assert payload["row_count"] == 3
    assert payload["database"] == "demo.db"
    assert payload["rows"][0] == {"id": 1, "name": "alpha", "total": 12.5}
    assert payload["rows"][2]["total"] is None


def test_export_excel(result, tmp_path):
    target = export_result(result, tmp_path / "rows.xlsx", "excel", database="demo.db", sql="SELECT 1;")
    workbook = load_workbook(target)
    assert workbook.sheetnames == ["result", "metadata"]
    sheet = workbook["result"]
    assert sheet.max_row == 4
    assert sheet.cell(row=2, column=2).value == "alpha"
    metadata = {row[0]: row[1] for row in workbook["metadata"].iter_rows(values_only=True)}
    assert metadata["rows"] == 3
    assert metadata["database"] == "demo.db"


def test_export_pdf(result, tmp_path):
    target = export_result(result, tmp_path / "rows.pdf", "pdf", database="demo.db", sql="SELECT * FROM x;")
    data = target.read_bytes()
    assert data.startswith(b"%PDF")
    assert len(data) > 1500


def test_export_rejects_empty_result(tmp_path):
    empty = QueryResult(columns=["a"], rows=[], elapsed_ms=0.1, row_count=0)
    with pytest.raises(ExportError):
        export_result(empty, tmp_path / "empty.csv", "csv")
    no_columns = QueryResult(columns=[], rows=[], elapsed_ms=0.1)
    with pytest.raises(ExportError):
        export_result(no_columns, tmp_path / "x.json", "json")


def test_export_rejects_unknown_format(result, tmp_path):
    with pytest.raises(ExportError):
        export_result(result, tmp_path / "x.yml", "yaml")


def test_export_appends_suffix_when_missing(result, tmp_path):
    target = export_result(result, tmp_path / "no-suffix", "csv")
    assert target.suffix == ".csv"
    assert target.exists()


def test_analytics_pdf(tmp_path):
    stats = [
        ColumnStat(name="total", kind="numeric", nulls=0, distinct=42, minimum=1.0, maximum=99.0, mean=42.5),
        ColumnStat(
            name="status",
            kind="text",
            nulls=2,
            distinct=4,
            minimum="cancelled",
            maximum="refunded",
            top_values=[("completed", 437), ("refunded", 169)],
        ),
    ]
    target = export_analytics_pdf(
        tmp_path / "analytics.pdf",
        database="demo.db",
        table="orders",
        metrics={
            "rows": 900,
            "columns": 6,
            "numeric_columns": 3,
            "missing_cells": 0,
            "completeness": 100.0,
            "memory_bytes": 123456,
        },
        stats=stats,
        top_values=[("completed", 437), ("refunded", 169), ("pending", 149)],
        chart_label="status",
    )
    assert target.exists()
    assert target.read_bytes().startswith(b"%PDF")
