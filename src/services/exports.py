"""CSV, JSON, Excel and PDF export of query results and analytics."""

from __future__ import annotations

import csv
import json
import time
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from ..core.config import APP_NAME, APP_VERSION
from ..core.models import ColumnStat, QueryResult

#: Brand colours are stored as hex strings; ReportLab colour objects (and pandas)
#: are created inside the export functions.  Importing either library costs tens
#: of megabytes, and most sessions never export, so both are loaded lazily.
INDIGO_HEX = "#6554C0"
INK_HEX = "#29263D"
MUTED_HEX = "#6C6980"
RULE_HEX = "#DCD8CE"


def _pandas():
    import pandas as pandas_module

    return pandas_module


def _reportlab():
    """Import ReportLab pieces on first PDF export."""

    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.pdfgen import canvas
    from reportlab.platypus import Flowable, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    return {
        "colors": colors,
        "A4": A4,
        "landscape": landscape,
        "ParagraphStyle": ParagraphStyle,
        "getSampleStyleSheet": getSampleStyleSheet,
        "mm": mm,
        "canvas": canvas,
        "Flowable": Flowable,
        "Paragraph": Paragraph,
        "SimpleDocTemplate": SimpleDocTemplate,
        "Spacer": Spacer,
        "Table": Table,
        "TableStyle": TableStyle,
        "INDIGO": colors.HexColor(INDIGO_HEX),
        "INK": colors.HexColor(INK_HEX),
        "MUTED": colors.HexColor(MUTED_HEX),
        "RULE": colors.HexColor(RULE_HEX),
    }


class ExportError(RuntimeError):
    """Raised when an export cannot be produced."""


def _suffix_for(fmt: str, path: Path) -> Path:
    fmt = fmt.lower()
    if not path.suffix:
        return path.with_suffix(f".{fmt}")
    return path


def export_result(
    result: QueryResult,
    path: Path | str,
    fmt: str,
    *,
    database: str = "",
    sql: str = "",
) -> Path:
    """Write a query result in ``fmt`` (csv/json/excel/pdf) and return the path."""

    target = _suffix_for(fmt, Path(path))
    if not result.columns:
        raise ExportError("This result has no columns to export.")
    if result.row_count == 0:
        raise ExportError("The result set is empty, so there is nothing to export.")
    target.parent.mkdir(parents=True, exist_ok=True)
    fmt = fmt.lower()

    if fmt == "csv":
        with target.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.writer(handle)
            writer.writerow(result.columns)
            writer.writerows(result.rows)
        return target

    if fmt == "json":
        payload = {
            "database": database,
            "exported_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "row_count": result.row_count,
            "truncated": result.truncated,
            "columns": result.columns,
            "rows": result.as_dicts(),
        }
        target.write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")
        return target

    if fmt in ("excel", "xlsx"):
        pd = _pandas()
        frame = pd.DataFrame(result.rows, columns=result.columns)
        with pd.ExcelWriter(target, engine="openpyxl") as writer:
            frame.to_excel(writer, sheet_name="result", index=False)
            summary = pd.DataFrame(
                [
                    {"item": "database", "value": database},
                    {"item": "exported_at", "value": time.strftime("%Y-%m-%d, %H:%M:%S")},
                    {"item": "rows", "value": result.row_count},
                    {"item": "truncated", "value": result.truncated},
                    {"item": "sql", "value": sql},
                ]
            )
            summary.to_excel(writer, sheet_name="metadata", index=False)
        return target

    if fmt == "pdf":
        return _result_pdf(result, target, database=database, sql=sql)

    raise ExportError(f"Unsupported export format: {fmt}")


def _result_pdf(result: QueryResult, target: Path, *, database: str, sql: str) -> Path:
    rl = _reportlab()
    colors = rl["colors"]
    Paragraph = rl["Paragraph"]
    SimpleDocTemplate = rl["SimpleDocTemplate"]
    Spacer = rl["Spacer"]
    Table = rl["Table"]
    TableStyle = rl["TableStyle"]
    ParagraphStyle = rl["ParagraphStyle"]
    mm = rl["mm"]
    A4 = rl["A4"]
    landscape = rl["landscape"]
    INDIGO = rl["INDIGO"]
    INK = rl["INK"]
    MUTED = rl["MUTED"]
    RULE = rl["RULE"]
    styles = rl["getSampleStyleSheet"]()
    title_style = ParagraphStyle("nexus-title", parent=styles["Title"], fontSize=18, textColor=INK, alignment=0)
    meta_style = ParagraphStyle("nexus-meta", parent=styles["Normal"], fontSize=8.5, textColor=MUTED, leading=12)
    sql_style = ParagraphStyle(
        "nexus-sql",
        parent=styles["Code"],
        fontSize=7.5,
        textColor=INK,
        backColor=colors.HexColor("#F7F5F0"),
        borderPadding=5,
        leading=10,
    )
    doc = SimpleDocTemplate(
        str(target),
        pagesize=landscape(A4),
        leftMargin=14 * mm,
        rightMargin=14 * mm,
        topMargin=13 * mm,
        bottomMargin=13 * mm,
        title="NEXUS query export",
        author=APP_NAME,
    )
    story: list[Any] = [
        Paragraph("NEXUS — Query export", title_style),
        Paragraph(
            f"Database: {database or '—'} &nbsp;|&nbsp; rows: {result.row_count:,}"
            f"{' (truncated)' if result.truncated else ''} &nbsp;|&nbsp; "
            f"execution: {result.elapsed_ms:.1f} ms &nbsp;|&nbsp; exported "
            f"{time.strftime('%Y-%m-%d %H:%M:%S')} &nbsp;|&nbsp; {APP_NAME} {APP_VERSION}",
            meta_style,
        ),
        Spacer(1, 6),
        Paragraph(_escape(sql[:1200] or "(no SQL recorded)").replace("\n", "<br/>"), sql_style),
        Spacer(1, 8),
    ]
    columns = result.columns[:9]
    rows = [[_truncate(str(value)) for value in row[: len(columns)]] for row in result.rows[:35]]
    table_data = [list(columns)] + rows
    widths = [max(18 * mm, min(52 * mm, 250 * mm / max(1, len(columns)))) for _ in columns]
    table = Table(table_data, colWidths=widths, repeatRows=1)
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), INDIGO),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTNAME", (0, 1), (-1, -1), "Helvetica"),
                ("FONTSIZE", (0, 0), (-1, -1), 7.5),
                ("GRID", (0, 0), (-1, -1), 0.3, RULE),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#FAF9F5")]),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("TOPPADDING", (0, 0), (-1, -1), 3),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
            ]
        )
    )
    story.append(table)
    if result.row_count > 35:
        story.append(Spacer(1, 5))
        story.append(
            Paragraph(
                f"Showing the first 35 of {result.row_count:,} exported rows. "
                "Use CSV or Excel for the complete data set.",
                meta_style,
            )
        )
    doc.build(story, onFirstPage=_footer, onLaterPages=_footer)
    return target


def export_analytics_pdf(
    path: Path | str,
    *,
    database: str,
    table: str,
    metrics: dict[str, Any],
    stats: Sequence[ColumnStat],
    top_values: Sequence[tuple[str, float]] = (),
    chart_label: str = "",
) -> Path:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    rl = _reportlab()
    colors = rl["colors"]
    Paragraph = rl["Paragraph"]
    SimpleDocTemplate = rl["SimpleDocTemplate"]
    Spacer = rl["Spacer"]
    Table = rl["Table"]
    TableStyle = rl["TableStyle"]
    ParagraphStyle = rl["ParagraphStyle"]
    mm = rl["mm"]
    A4 = rl["A4"]
    INDIGO = rl["INDIGO"]
    INK = rl["INK"]
    MUTED = rl["MUTED"]
    RULE = rl["RULE"]
    styles = rl["getSampleStyleSheet"]()
    title_style = ParagraphStyle("nexus-a-title", parent=styles["Title"], fontSize=18, textColor=INK, alignment=0)
    meta_style = ParagraphStyle("nexus-a-meta", parent=styles["Normal"], fontSize=8.5, textColor=MUTED)
    heading = ParagraphStyle("nexus-a-h", parent=styles["Heading2"], fontSize=11, textColor=INK)

    doc = SimpleDocTemplate(
        str(target),
        pagesize=A4,
        leftMargin=16 * mm,
        rightMargin=16 * mm,
        topMargin=14 * mm,
        bottomMargin=14 * mm,
        title="NEXUS analytics report",
        author=APP_NAME,
    )
    story: list[Any] = [
        Paragraph("NEXUS — Table analytics", title_style),
        Paragraph(
            f"Database: {database} &nbsp;|&nbsp; table: {table} &nbsp;|&nbsp; "
            f"{time.strftime('%Y-%m-%d %H:%M:%S')} &nbsp;|&nbsp; {APP_NAME} {APP_VERSION}",
            meta_style,
        ),
        Spacer(1, 8),
        Paragraph("Overview", heading),
    ]
    metric_rows = [
        ["Rows profiled", f"{metrics.get('rows', 0):,}"],
        ["Columns", str(metrics.get("columns", 0))],
        ["Numeric columns", str(metrics.get("numeric_columns", 0))],
        ["Missing cells", f"{metrics.get('missing_cells', 0):,}"],
        ["Completeness", f"{metrics.get('completeness', 0):.1f}%"],
        ["In-memory size", f"{metrics.get('memory_bytes', 0) / 1024:.1f} KB"],
    ]
    overview = Table(metric_rows, colWidths=[45 * mm, 45 * mm])
    overview.setStyle(
        TableStyle(
            [
                ("FONTSIZE", (0, 0), (-1, -1), 8.5),
                ("TEXTCOLOR", (0, 0), (0, -1), MUTED),
                ("LINEBELOW", (0, 0), (-1, -1), 0.3, RULE),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    story.append(overview)

    story.append(Paragraph("Column profile", heading))
    data = [["Column", "Type", "Nulls", "Distinct", "Min", "Max", "Mean / notes"]]
    for stat in stats[:28]:
        notes = f"{stat.mean:.2f}" if stat.mean is not None else (", ".join(f"{v} ({c})" for v, c in stat.top_values[:2]))
        data.append(
            [
                stat.name[:26],
                stat.kind,
                f"{stat.nulls:,}",
                f"{stat.distinct:,}",
                _truncate(str(stat.minimum), 14),
                _truncate(str(stat.maximum), 14),
                notes[:42],
            ]
        )
    table = Table(data, colWidths=[32 * mm, 16 * mm, 15 * mm, 18 * mm, 28 * mm, 28 * mm, 41 * mm], repeatRows=1)
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), INDIGO),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTSIZE", (0, 0), (-1, -1), 7.5),
                ("GRID", (0, 0), (-1, -1), 0.3, RULE),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#FAF9F5")]),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ]
        )
    )
    story.append(table)

    if top_values:
        story.append(Paragraph(f"Most frequent values — {chart_label or 'selected column'}", heading))
        bars = _make_value_bars(top_values, width=150 * mm, height=42 * mm)
        story.append(bars)

    doc.build(story, onFirstPage=_footer, onLaterPages=_footer)
    return target


def _make_value_bars(values: Sequence[tuple[str, float]], width: float, height: float):
    """Build the ReportLab flowable for analytics value bars.

    Defined here (rather than as a module class) so ``reportlab`` is only
    imported for actual PDF exports.
    """

    rl = _reportlab()
    Flowable = rl["Flowable"]
    MUTED = rl["MUTED"]
    INDIGO = rl["INDIGO"]
    INK = rl["INK"]

    class _ValueBars(Flowable):
        def __init__(self, bars: Sequence[tuple[str, float]], width: float, height: float) -> None:
            super().__init__()
            self.values = list(bars)[:10]
            self.width = width
            self.height = height

        def wrap(self, avail_width, avail_height):  # noqa: N802
            return self.width, self.height

        def draw(self) -> None:
            if not self.values:
                return
            canv = self.canv
            peak = max((value for _, value in self.values), default=1.0) or 1.0
            row_h = self.height / len(self.values)
            canv.setFont("Helvetica", 7)
            for index, (label, value) in enumerate(self.values):
                top = self.height - (index + 1) * row_h
                canv.setFillColor(MUTED)
                canv.drawString(0, top + row_h / 2 - 2, _truncate(str(label), 26))
                bar_width = (self.width - 90) * (value / peak)
                canv.setFillColor(INDIGO)
                canv.rect(78, top + row_h / 2 - 3, max(1.5, bar_width), 6, stroke=0, fill=1)
                canv.setFillColor(INK)
                canv.drawRightString(self.width, top + row_h / 2 - 2, f"{value:,.0f}")

    return _ValueBars(values, width, height)


def _footer(canv, doc: Any) -> None:
    RULE = _reportlab()["RULE"]
    MUTED = _reportlab()["MUTED"]
    mm = _reportlab()["mm"]
    canv.saveState()
    canv.setStrokeColor(RULE)
    canv.line(14 * mm, 10 * mm, doc.pagesize[0] - 14 * mm, 10 * mm)
    canv.setFont("Helvetica", 7)
    canv.setFillColor(MUTED)
    canv.drawString(14 * mm, 6.5 * mm, f"{APP_NAME} {APP_VERSION} — read-only database intelligence studio")
    canv.drawRightString(doc.pagesize[0] - 14 * mm, 6.5 * mm, f"page {doc.page}")
    canv.restoreState()


def _truncate(text: str, limit: int = 40) -> str:
    text = "" if text is None else str(text)
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _escape(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
