"""Real measurements for NEXUS: startup, guarded query latency, exports and memory.

Every number is measured in the current process against the bundled sample
database; nothing is estimated.  Run with ``python main.py --benchmark``.
"""

from __future__ import annotations

import hashlib
import json
import os
import platform
import resource
import sqlite3
import statistics
import sys
import time
from dataclasses import dataclass
from pathlib import Path

from ..core.logging_setup import get_logger
from ..core.models import QueryHistoryEntry, QueryResult
from ..database.introspection import read_schema, table_preview
from ..security.guard import ReadOnlyDatabase
from .analytics import AnalyticsService
from .exports import export_result
from .nl_assist import NaturalLanguageAssistant
from .query_service import validate_sql
from .sample_db import create_sample_database

log = get_logger("benchmark")

NEXUS_ROOT = Path(__file__).resolve().parents[2]

QUERIES = {
    "count rows": "SELECT COUNT(*) FROM orders;",
    "join + aggregate": (
        "SELECT c.country, COUNT(o.id) AS orders, ROUND(SUM(o.total), 2) AS revenue\n"
        "FROM orders o\nJOIN customers c ON c.id = o.customer_id\n"
        "GROUP BY c.country\nORDER BY revenue DESC;"
    ),
    "top products": (
        "SELECT p.name, SUM(oi.quantity) AS units\n"
        "FROM order_items oi\nJOIN products p ON p.id = oi.product_id\n"
        "GROUP BY p.id\nORDER BY units DESC\nLIMIT 10;"
    ),
    "window function": (
        "SELECT id, customer_id, total,\n"
        "       RANK() OVER (PARTITION BY customer_id ORDER BY total DESC) AS rnk\n"
        "FROM orders\nORDER BY total DESC\nLIMIT 50;"
    ),
}


@dataclass
class Timing:
    median_ms: float
    min_ms: float
    max_ms: float


def _measure(function, repeats: int = 5) -> Timing:
    samples: list[float] = []
    for _ in range(repeats):
        started = time.perf_counter()
        function()
        samples.append((time.perf_counter() - started) * 1000.0)
    return Timing(round(statistics.median(samples), 3), round(min(samples), 3), round(max(samples), 3))


def _rss_mb() -> float:
    usage = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return usage / 1024 if sys.platform != "darwin" else usage / 1024 / 1024


def _checksum(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _direct_sqlite_timing(path: str, sql: str) -> Timing:
    def run() -> None:
        connection = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        try:
            connection.execute(sql).fetchmany(5000)
        finally:
            connection.close()

    return _measure(run)


def run_benchmark(window, ready_ms: float, paths, settings, metadata, ctx) -> str:
    rss_at_start = _rss_mb()
    """Measure real timings and return a JSON report (also written to docs/)."""

    database_path = paths.samples_dir / "nexus-sample-retail.db"
    create_sample_database(database_path)
    path = str(database_path)
    checksum_before = _checksum(database_path)
    schema = read_schema(path)

    schema_timing = _measure(lambda: read_schema(path), repeats=3)
    preview_timing = _measure(lambda: table_preview(path, "orders", limit=100), repeats=4)

    guarded: dict[str, dict[str, float]] = {}
    for label, sql in QUERIES.items():
        def run_guarded(sql: str = sql) -> None:
            with ReadOnlyDatabase(path, timeout_s=15, max_rows=5000) as database:
                database.execute(sql)

        guarded_timing = _measure(run_guarded, repeats=5)
        direct_timing = _direct_sqlite_timing(path, sql)
        guarded[label] = {
            "guarded_median_ms": guarded_timing.median_ms,
            "guarded_min_ms": guarded_timing.min_ms,
            "guarded_max_ms": guarded_timing.max_ms,
            "direct_sqlite_median_ms": direct_timing.median_ms,
            "guard_overhead_ms": round(guarded_timing.median_ms - direct_timing.median_ms, 3),
        }

    validation_timing = _measure(lambda: validate_sql(QUERIES["join + aggregate"]), repeats=20)

    analytics = AnalyticsService(row_limit=20_000)
    frame = analytics.load_frame(path, "orders")
    profile_timing = _measure(lambda: analytics.profile(frame), repeats=3)
    histogram_timing = _measure(lambda: analytics.histogram(frame, "total", bins=12), repeats=4)
    correlation_timing = _measure(lambda: analytics.correlations(frame), repeats=4)

    with ReadOnlyDatabase(path, timeout_s=30, max_rows=5000) as guarded_db:
        columns, rows, _truncated, elapsed_ms = guarded_db.execute(QUERIES["join + aggregate"])
    result = QueryResult(columns=columns, rows=rows, elapsed_ms=elapsed_ms, row_count=len(rows))
    export_target = Path(paths.export_dir) / "benchmark-result.csv"
    export_timing = _measure(
        lambda: export_result(result, export_target, "csv", database=path, sql=QUERIES["join + aggregate"]),
        repeats=3,
    )

    assistant = NaturalLanguageAssistant(schema)
    nl_timing = _measure(lambda: assistant.explain("top 10 products by price"), repeats=5)
    history_timing = _measure(
        lambda: metadata.add_history(
            QueryHistoryEntry(database=path, sql="SELECT 1;", duration_ms=0.4, row_count=1, status="ok")
        ),
        repeats=5,
    )

    checksum_after = _checksum(database_path)
    visible = False
    if window is not None:
        from PySide6.QtWidgets import QApplication

        QApplication.processEvents()
        window.repaint()
        visible = bool(window.isVisible())

    report = {
        "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "environment": {
            "platform": platform.platform(),
            "python": platform.python_version(),
            "sqlite": sqlite3.sqlite_version,
            "qt_platform": os.environ.get("QT_QPA_PLATFORM", "default"),
            "cpu_count": os.cpu_count(),
        },
        "sample_database": {
            "path": path,
            "size_mb": round(database_path.stat().st_size / 1024 / 1024, 2),
            "tables": len(schema.tables),
            "rows": schema.total_rows(),
            "sha256_unchanged_after_benchmark": checksum_before == checksum_after,
        },
        "startup": {
            "bootstrap_to_window_shown_ms": round(ready_ms, 1),
            "window_visible_after_benchmark": visible,
            "rss_after_start_mb": round(rss_at_start, 1),
            # Peak after the whole benchmark, including the lazily imported
            # analytics engine (pandas) and the export stack (ReportLab).
            "peak_rss_after_full_workload_mb": round(_rss_mb(), 1),
        },
        "schema": {
            "introspection_ms": schema_timing.median_ms,
            "table_preview_100_rows_ms": preview_timing.median_ms,
        },
        "queries": guarded,
        "validation_median_ms": validation_timing.median_ms,
        "analytics": {
            "rows_profiled": int(len(frame)),
            "profile_ms": profile_timing.median_ms,
            "histogram_ms": histogram_timing.median_ms,
            "correlation_ms": correlation_timing.median_ms,
        },
        "exports": {"csv_rows": result.row_count, "csv_ms": export_timing.median_ms},
        "nl_assist_median_ms": nl_timing.median_ms,
        "metadata_history_write_ms": history_timing.median_ms,
        "notes": [
            "Measured in-process against the bundled sample database; no synthetic numbers.",
            "Guarded timings include opening a fresh read-only connection for each query.",
            "rss_after_start_mb is measured before any analytics engine is imported; the peak figure follows the full workload.",
            "Headless Qt (offscreen) in a Linux container; Windows and macOS were not measured.",
        ],
    }

    docs = NEXUS_ROOT / "docs"
    docs.mkdir(parents=True, exist_ok=True)
    (docs / "benchmarks.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    log.info("benchmark written to %s", docs / "benchmarks.json")
    return json.dumps(report, indent=2)
