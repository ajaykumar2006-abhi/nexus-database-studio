"""Capture real NEXUS screenshots from the running application (offscreen Qt).

Usage:
    QT_QPA_PLATFORM=offscreen python tools/make_screenshots.py [--out screenshots]
"""

from __future__ import annotations

import argparse
import os
import shutil
import sqlite3
import sys
import time
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

SIZE = (1600, 1000)


def settle(app, seconds: float = 0.6) -> None:
    deadline = time.time() + seconds
    while time.time() < deadline:
        app.processEvents()
        time.sleep(0.02)


def wait_for(app, predicate, timeout: float = 8.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        app.processEvents()
        if predicate():
            return True
        time.sleep(0.03)
    return False


def run_query(app, ctx, sql: str, timeout: float = 10.0):
    box: list = []
    ctx.queries.resultReady.connect(lambda result, _rid: box.append(result))
    failures: list[str] = []
    ctx.queries.queryFailed.connect(lambda message, _rid: failures.append(message))
    workspace = ctx.workspaces.active
    ctx.queries.submit(workspace.path, sql)
    wait_for(app, lambda: bool(box) or bool(failures), timeout)
    if failures:
        raise RuntimeError(failures[-1])
    return box[-1]


def build_variant_database(path: Path, sample_path: Path) -> Path:
    """Create a second database from the sample with real, deliberate schema drift."""

    path.unlink(missing_ok=True)
    shutil.copyfile(sample_path, path)
    connection = sqlite3.connect(path)
    try:
        connection.executescript(
            """
            CREATE TABLE audit_log (
                id INTEGER PRIMARY KEY,
                order_id INTEGER REFERENCES orders(id),
                event TEXT NOT NULL,
                created_at TEXT
            );
            INSERT INTO audit_log (order_id, event, created_at)
                SELECT id, 'shipped', order_date FROM orders WHERE status = 'paid' LIMIT 60;
            INSERT INTO audit_log (order_id, event, created_at)
                SELECT id, 'refunded', order_date FROM orders WHERE status = 'refunded' LIMIT 25;
            CREATE INDEX idx_orders_status ON orders(status);
            ALTER TABLE orders ADD COLUMN tracking_code TEXT;
            DELETE FROM orders WHERE id > 880;
            """
        )
        connection.commit()
    finally:
        connection.close()
    return path


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default=str(PROJECT_ROOT / "screenshots"))
    parser.add_argument("--data-dir", default="/tmp/nexus-screenshots")
    args = parser.parse_args()

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    from PySide6.QtWidgets import QApplication

    from src.app import APP_ROOT, bootstrap, create_context
    from src.ui import theme
    from src.ui.main_window import MainWindow

    paths, settings, metadata, _started = bootstrap(Path(args.data_dir))
    app = QApplication.instance() or QApplication(sys.argv[:1])
    theme.load_fonts(APP_ROOT / "assets")
    theme.apply_theme(app)
    app.setWindowIcon(theme.app_icon())

    ctx = create_context(paths, settings, metadata)
    window = MainWindow(ctx)
    window.resize(*SIZE)
    window.show()
    settle(app)

    sample = ctx.workspaces.open_sample()
    variant = build_variant_database(
        paths.samples_dir / "nexus-sample-variant.db", paths.samples_dir / "nexus-sample-retail.db"
    )
    ctx.workspaces.open(variant, activate=False)
    ctx.workspaces.set_active(sample.path)
    settle(app, 0.8)

    shots: list[tuple[str, str]] = []

    def capture(name: str, key: str) -> None:
        window.navigate(key)
        settle(app, 0.9)
        for toast in list(window.toasts._active):
            try:
                toast.hide()
            except RuntimeError:
                continue
        settle(app, 0.2)
        target = out_dir / f"{name}.png"
        window.grab().save(str(target))
        shots.append((name, str(target)))
        print(f"captured {target}")

    capture("01-workspace", "workspace")

    studio = window.views["studio"]
    studio.open_sql(
        "-- Revenue and order volume by customer country\n"
        "SELECT c.country,\n"
        "       COUNT(o.id) AS orders,\n"
        "       ROUND(SUM(o.total), 2) AS revenue,\n"
        "       ROUND(AVG(o.total), 2) AS avg_order\n"
        "FROM orders o\n"
        "JOIN customers c ON c.id = o.customer_id\n"
        "GROUP BY c.country\n"
        "ORDER BY revenue DESC;",
        title="Revenue by country",
    )
    window.navigate("studio")
    settle(app, 0.4)
    studio.run_current()
    wait_for(app, lambda: studio.results.current_result() is not None, 10)
    settle(app, 0.6)
    capture("02-sql-studio", "studio")

    # More real queries through the studio so the history screen has genuine entries.
    def studio_query(sql: str) -> None:
        studio.open_sql(sql, title="Scratch")
        window.navigate("studio")
        settle(app, 0.3)
        studio.run_current()
        wait_for(app, lambda: studio.results.current_result() is not None, 10)
        settle(app, 0.3)

    studio_query(
        "SELECT p.category, SUM(oi.quantity) AS units\n"
        "FROM order_items oi JOIN products p ON p.id = oi.product_id\n"
        "GROUP BY p.category ORDER BY units DESC;"
    )
    studio_query("SELECT COUNT(*) AS customers FROM customers;")
    studio_query("SELECT * FROM orders WHERE total > 900 ORDER BY total DESC LIMIT 25;")

    schema_view = window.views["schema"]
    window.navigate("schema")
    settle(app, 0.5)
    schema_view.select_table("order_items")
    settle(app, 0.8)
    capture("03-schema-diagram", "schema")

    explorer = window.views["results"]
    window.navigate("results")
    settle(app, 0.5)
    orders_index = explorer.table_combo.findData("orders")
    if orders_index >= 0:
        explorer.table_combo.setCurrentIndex(orders_index)
        settle(app, 0.5)
    explorer.filter_edit.setText("status = 'completed' AND total > 400")
    explorer._apply()
    wait_for(app, lambda: explorer.results.current_result() is not None, 10)
    settle(app, 0.6)
    capture("04-results-explorer", "results")

    analytics = window.views["analytics"]
    window.navigate("analytics")
    settle(app, 0.4)
    index = analytics.table_combo.findData("orders")
    if index >= 0:
        analytics.table_combo.setCurrentIndex(index)
    analytics.profile()
    settle(app, 0.9)
    capture("05-analytics", "analytics")

    window.navigate("history")
    settle(app, 0.5)
    history_view = window.views["history"]
    if history_view.history_table.rowCount():
        history_view.history_table.selectRow(0)
        settle(app, 0.3)
    capture("06-history", "history")

    comparison = window.views["compare"]
    window.navigate("compare")
    settle(app, 0.5)
    left = comparison.left_combo.findData(str(sample.path))
    right = comparison.right_combo.findData(str(variant))
    if left >= 0:
        comparison.left_combo.setCurrentIndex(left)
    if right >= 0:
        comparison.right_combo.setCurrentIndex(right)
    settle(app, 0.4)
    comparison.compare()
    settle(app, 0.8)
    for toast in list(window.toasts._active):
        try:
            toast.hide()
        except RuntimeError:
            continue
    settle(app, 0.3)
    comparison_target = out_dir / "07-comparison.png"
    window.grab().save(str(comparison_target))
    print("captured", comparison_target)

    capture("08-settings", "settings")

    window.close()
    metadata.close()
    print(f"\n{len(shots)} screenshots written to {out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
