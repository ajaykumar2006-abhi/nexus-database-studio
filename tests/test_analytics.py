"""Pandas analytics over real rows."""

from __future__ import annotations

from src.services.analytics import AnalyticsService


def test_load_frame_reads_real_rows(sample_db, schema):
    service = AnalyticsService()
    frame = service.load_frame(str(sample_db), "orders")
    assert len(frame) == 900
    assert list(frame.columns) == [column.name for column in schema.find("orders").columns]


def test_profile_classifies_columns(sample_db, schema):
    service = AnalyticsService()
    frame = service.load_frame(str(sample_db), "orders")
    stats = {stat.name: stat for stat in service.profile(frame, schema.find("orders"))}

    assert stats["id"].kind == "numeric"
    assert stats["total"].kind == "numeric"
    assert stats["status"].kind == "text"
    assert stats["status"].distinct == 4
    assert stats["total"].mean is not None
    assert stats["total"].minimum is not None
    assert stats["total"].maximum >= stats["total"].minimum
    assert stats["status"].top_values
    assert stats["id"].nulls == 0


def test_histogram_and_categories(sample_db):
    service = AnalyticsService()
    frame = service.load_frame(str(sample_db), "orders")
    histogram = service.histogram(frame, "total", bins=8)
    assert 1 <= len(histogram) <= 9
    assert all(count > 0 for _label, count in histogram)

    categories = service.category_counts(frame, "status")
    assert len(categories) == 4
    counts = [count for _label, count in categories]
    assert counts == sorted(counts, reverse=True)
    assert sum(counts) == len(frame)


def test_correlations_and_metrics(sample_db):
    service = AnalyticsService()
    frame = service.load_frame(str(sample_db), "orders")
    correlations = service.correlations(frame)
    assert list(correlations.columns) == ["id", "customer_id", "total"]
    assert (correlations.values.diagonal() == 1.0).all()

    metrics = service.table_metrics(frame)
    assert metrics["rows"] == 900
    assert metrics["columns"] == 6
    assert metrics["missing_cells"] == 0
    assert metrics["completeness"] == 100.0
    assert metrics["memory_bytes"] > 0


def test_numeric_series_samples_values(sample_db):
    service = AnalyticsService()
    frame = service.load_frame(str(sample_db), "orders")
    series = service.numeric_series(frame, "total", limit=100)
    assert len(series) == 100
    assert all(isinstance(value, float) for value in series)
    assert service.numeric_series(frame, "status") == []


def test_load_frame_rejects_bad_table(sample_db):
    import pandas as pd
    import pytest

    service = AnalyticsService()
    with pytest.raises(pd.errors.DatabaseError):
        service.load_frame(str(sample_db), "does_not_exist")
