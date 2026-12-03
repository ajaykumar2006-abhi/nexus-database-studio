"""Table analytics computed with pandas over the guarded read-only connection.

Only the columns the user selects are profiled, and only up to a configurable
number of rows, so profiling a very large table stays bounded and cancellable.
"""

from __future__ import annotations

from typing import Any

from ..core.logging_setup import get_logger
from ..core.models import ColumnStat, TableInfo
from ..security.guard import ReadOnlyDatabase

log = get_logger("analytics")

NUMERIC_TOKENS = ("INT", "REAL", "NUM", "DEC", "DOUB", "FLOA")


def _pandas():
    """Import pandas on demand.

    pandas costs ~100 MB resident, so NEXUS only pays for it once the user
    actually profiles a table rather than at application start-up.
    """

    import pandas as pandas_module

    return pandas_module


def _quote(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


class AnalyticsService:
    def __init__(self, row_limit: int = 50_000) -> None:
        self.row_limit = max(100, int(row_limit))

    def load_frame(self, path: str, table: str, *, row_limit: int | None = None) -> Any:
        pd = _pandas()
        limit = int(row_limit or self.row_limit)
        with ReadOnlyDatabase(path, timeout_s=30, max_rows=limit) as database:
            connection = database.connection
            safe = _quote(table)
            try:
                return pd.read_sql_query(f"SELECT * FROM {safe} LIMIT {limit}", connection)
            except Exception as exc:
                log.warning("analytics query failed for %s: %s", table, exc)
                raise

    def profile(self, frame, table: TableInfo | None = None) -> list[ColumnStat]:
        pd = _pandas()
        stats: list[ColumnStat] = []
        declared = {column.name.lower(): column.type for column in table.columns} if table else {}
        for name in frame.columns:
            series = frame[name]
            non_null = series.dropna()
            kind = _classify(series, declared.get(str(name).lower(), ""))
            stat = ColumnStat(
                name=str(name),
                kind=kind,
                nulls=int(series.isna().sum()),
                distinct=int(non_null.nunique()),
            )
            if kind == "numeric" and not non_null.empty:
                numeric = pd.to_numeric(non_null, errors="coerce").dropna()
                if not numeric.empty:
                    stat.minimum = float(numeric.min())
                    stat.maximum = float(numeric.max())
                    stat.mean = float(numeric.mean())
            elif kind == "text" and not non_null.empty:
                counts = non_null.astype(str).value_counts().head(5)
                stat.top_values = [(index, int(value)) for index, value in counts.items()]
                stat.minimum = str(non_null.astype(str).min())[:60]
                stat.maximum = str(non_null.astype(str).max())[:60]
            elif kind == "datetime" and not non_null.empty:
                stat.minimum = str(non_null.min())
                stat.maximum = str(non_null.max())
            stats.append(stat)
        return stats

    def numeric_series(self, frame, column: str, limit: int = 200) -> list[float]:
        pd = _pandas()
        if column not in frame.columns:
            return []
        numeric = pd.to_numeric(frame[column], errors="coerce").dropna()
        if numeric.empty:
            return []
        if len(numeric) > limit:
            step = max(1, len(numeric) // limit)
            numeric = numeric.iloc[::step].head(limit)
        return [float(value) for value in numeric.tolist()]

    def histogram(self, frame, column: str, bins: int = 12) -> list[tuple[str, float]]:
        pd = _pandas()
        if column not in frame.columns:
            return []
        numeric = pd.to_numeric(frame[column], errors="coerce").dropna()
        if numeric.empty:
            return []
        counts, edges = pd.cut(numeric, bins=bins, retbins=True, duplicates="drop")
        tallies = counts.value_counts().sort_index()
        result = []
        for interval, count in tallies.items():
            label = f"{_compact(interval.left)}–{_compact(interval.right)}"
            result.append((label, float(count)))
        del edges
        return result

    def category_counts(self, frame, column: str, limit: int = 12) -> list[tuple[str, float]]:
        if column not in frame.columns:
            return []
        counts = frame[column].dropna().astype(str).value_counts().head(limit)
        return [(str(index), float(value)) for index, value in counts.items()]

    def correlations(self, frame):
        pd = _pandas()
        numeric = frame.select_dtypes(include="number")
        if numeric.shape[1] < 2:
            return pd.DataFrame()
        return numeric.corr(numeric_only=True).round(3)

    def table_metrics(self, frame) -> dict[str, Any]:
        numeric = frame.select_dtypes(include="number")
        missing = int(frame.isna().sum().sum())
        return {
            "rows": int(len(frame)),
            "columns": int(frame.shape[1]),
            "numeric_columns": int(numeric.shape[1]),
            "missing_cells": missing,
            "completeness": (1 - missing / max(1, frame.size)) * 100.0,
            "memory_bytes": int(frame.memory_usage(deep=True).sum()),
        }


def _classify(series, declared: str) -> str:
    pd = _pandas()
    declared_upper = (declared or "").upper()
    if any(token in declared_upper for token in NUMERIC_TOKENS):
        return "numeric"
    if "DATE" in declared_upper or "TIME" in declared_upper:
        return "datetime"
    if "CHAR" in declared_upper or "TEXT" in declared_upper or "CLOB" in declared_upper:
        return "text"
    if pd.api.types.is_numeric_dtype(series):
        return "numeric"
    if pd.api.types.is_datetime64_any_dtype(series):
        return "datetime"
    return "text"


def _compact(value: float) -> str:
    """Short axis label: 2486 -> 2.5k, 1234567 -> 1.2M."""

    magnitude = abs(float(value))
    if magnitude >= 1_000_000:
        return f"{value / 1_000_000:.1f}M"
    if magnitude >= 1_000:
        return f"{value / 1_000:.1f}k"
    if magnitude >= 10:
        return f"{value:.0f}"
    return f"{value:.1f}"
