"""End-to-end GUI tests: real window, real services, offscreen Qt."""

from __future__ import annotations

import shutil

from src.ui.main_window import CommandPalette
from src.ui.views.analytics import AnalyticsView
from src.ui.views.history import HistoryView
from src.ui.views.results_explorer import ResultsExplorerView
from src.ui.views.schema_explorer import SchemaExplorerView
from src.ui.views.settings import SettingsView
from src.ui.views.studio import StudioView

VIEW_KEYS = {"workspace", "studio", "schema", "results", "analytics", "history", "compare", "settings"}


def test_all_views_are_constructed(window, pump):
    assert set(window.views) == VIEW_KEYS
    for key in VIEW_KEYS:
        window.navigate(key)
        pump()
        assert window.stack.currentWidget() is window.views[key]
    window.navigate("settings")
    assert window.schema_panel.isHidden()
    window.navigate("studio")
    assert not window.schema_panel.isHidden()


def test_studio_executes_a_query_end_to_end(window, ctx, sample_db, pump):
    ctx.workspaces.open(sample_db)
    window.navigate("studio")
    studio = window.views["studio"]
    assert isinstance(studio, StudioView)

    studio.open_sql("SELECT COUNT(*) AS total, ROUND(AVG(total), 2) AS avg_total FROM orders;")
    studio.run_current()
    assert pump(lambda: studio.results.current_result() is not None, timeout=10)

    result = studio.results.current_result()
    assert result.columns == ["total", "avg_total"]
    assert result.rows[0][0] == 900
    assert studio.status_chip.text().startswith("1")

    entries = ctx.metadata.list_history()
    assert entries and entries[0].sql.startswith("SELECT COUNT(*)")
    assert entries[0].status == "ok"


def test_studio_blocks_unsafe_sql(window, ctx, sample_db, pump):
    ctx.workspaces.open(sample_db)
    window.navigate("studio")
    studio = window.views["studio"]
    studio.open_sql("DELETE FROM orders;")
    studio.run_current()
    pump()
    assert not studio.error_banner.isHidden()
    assert "blocked" in studio.error_banner.text().lower()
    assert studio.results.current_result() is None


def test_studio_formats_and_validates(window, ctx, sample_db, pump):
    ctx.workspaces.open(sample_db)
    studio = window.views["studio"]
    studio.open_sql("select id from orders limit 5")
    pump()
    studio.format_current()
    assert "SELECT" in studio.current_editor().sql()
    assert studio.status_chip.text().startswith("valid")
    studio.new_tab("INSERT INTO orders VALUES (1);")
    studio._validate_current()
    assert studio.status_chip.text() == "invalid"
    assert studio.hint_bar.isVisible() or not studio.hint_bar.isHidden()


def test_results_explorer_pages_real_tables(window, ctx, sample_db, pump):
    ctx.workspaces.open(sample_db)
    window.navigate("results")
    view = window.views["results"]
    assert isinstance(view, ResultsExplorerView)
    index = view.table_combo.findData("orders")
    view.table_combo.setCurrentIndex(index)
    assert pump(lambda: view.results.model.rowCount() > 0)
    assert view.results.model.columnCount() == 6
    assert view.results.model.rowCount() == view._page_size()

    view._next()
    assert pump(lambda: view._offset == view._page_size())
    assert "offset 100" in view.offset_label.text()
    assert view.results.model.rowCount() > 0


def test_analytics_profiles_a_table(window, ctx, sample_db, pump):
    ctx.workspaces.open(sample_db)
    window.navigate("analytics")
    view = window.views["analytics"]
    assert isinstance(view, AnalyticsView)
    view.table_combo.setCurrentIndex(view.table_combo.findData("orders"))
    view.profile()
    pump()
    assert view.body.isVisible() or not view.body.isHidden()
    assert view.columns_table.rowCount() == 6
    assert "900" in view.tiles["rows"]._value.text()
    assert view.numeric_combo.count() >= 1
    assert view.histogram._data
    assert view.bars._data
    assert view.corr_table.rowCount() == 3


def test_schema_tree_filter_and_diagram(window, ctx, sample_db, pump):
    ctx.workspaces.open(sample_db)
    window.navigate("schema")
    tree = window.schema_tree
    assert tree.tree.topLevelItemCount() == 5
    tree.search.setText("order_items")
    pump()
    visible = [
        tree.tree.topLevelItem(i).text(0)
        for i in range(tree.tree.topLevelItemCount())
        if not tree.tree.topLevelItem(i).isHidden()
    ]
    assert visible == ["order_items"]
    tree.search.setText("")
    pump()

    view = window.views["schema"]
    assert isinstance(view, SchemaExplorerView)
    view.select_table("orders")
    pump()
    assert view.columns_table.rowCount() == 6
    assert "orders" in view.definition.text()
    assert view.diagram._positions


def test_history_view_lists_queries(window, ctx, sample_db, pump):
    ctx.workspaces.open(sample_db)
    studio = window.views["studio"]
    studio.open_sql("SELECT id FROM customers LIMIT 3;")
    studio.run_current()
    assert pump(lambda: ctx.metadata.history_stats()["total"] >= 1, timeout=10)

    window.navigate("history")
    view = window.views["history"]
    assert isinstance(view, HistoryView)
    view.refresh()
    assert view.history_table.rowCount() >= 1
    view.history_table.selectRow(0)
    pump()
    assert "SELECT" in view.detail_sql.toPlainText()


def test_comparison_needs_two_databases(window, ctx, sample_db, paths, pump):
    ctx.workspaces.open(sample_db)
    window.navigate("compare")
    view = window.views["compare"]
    pump()
    assert not view.compare_button.isEnabled()

    copy = paths.samples_dir / "second.db"
    shutil.copyfile(sample_db, copy)
    ctx.workspaces.open(copy, activate=False)
    pump()
    assert view.compare_button.isEnabled()
    view.left_combo.setCurrentIndex(view.left_combo.findData(str(sample_db.resolve())))
    view.right_combo.setCurrentIndex(view.right_combo.findData(str(copy.resolve())))
    view.compare()
    pump()
    assert view.tree.topLevelItemCount() >= 1


def test_settings_apply_updates_runtime(window, ctx, pump):
    window.navigate("settings")
    view = window.views["settings"]
    assert isinstance(view, SettingsView)
    view.max_rows.setValue(1234)
    view.timeout.setValue(42)
    view.page_size.setValue(25)
    view.apply()
    pump()
    assert ctx.settings.get("max_rows") == 1234
    assert ctx.settings.get("query_timeout_s") == 42
    assert ctx.settings.get("page_size") == 25
    assert window.views["studio"].results.model.page_size == 25


def test_command_palette_filters_commands(window, pump):
    palette = CommandPalette(window)
    palette.search.setText("analytics")
    pump()
    assert palette.list.count() == 1
    palette.search.setText("")
    pump()
    assert palette.list.count() >= len(window.views)


def test_empty_workspace_state(window, ctx, pump):
    window.navigate("workspace")
    view = window.views["workspace"]
    assert not view.empty.isHidden()
    window.navigate("results")
    assert not window.views["results"].empty.isHidden()
    window.navigate("studio")
    studio = window.views["studio"]
    studio.run_current()
    pump()
    assert not studio.error_banner.isHidden()
    assert "open a database" in studio.error_banner.text().lower()


def test_window_saves_geometry(window, pump):
    window.resize(1320, 840)
    pump()
    window.close()
    from src.core.config import SettingsManager

    saved = SettingsManager(window.ctx.paths)
    assert saved.get("window")["width"] >= 1180
