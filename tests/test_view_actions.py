"""Action-level tests for dialogs, exports, history and command wiring.

These drive the same code paths a user triggers from menus and toolbars, and
validate the files that come out of the export dialogs by reading them back.
"""

from __future__ import annotations

import json
import zipfile

import pytest
from PySide6.QtWidgets import QDialog, QInputDialog

from src.ui import theme
from src.ui.views import studio as studio_module
from src.ui.views.studio import AskDialog, StudioView

pytest.importorskip("PySide6")


@pytest.fixture()
def db(window, ctx, sample_db, pump):
    ctx.workspaces.open(sample_db)
    window.navigate("studio")
    pump()
    return sample_db


def _run(studio, sql: str, pump) -> None:
    studio.open_sql(sql)
    studio.run_current()
    assert pump(lambda: studio.results.current_result() is not None, timeout=10)


def test_ask_dialog_generates_sql_and_reports_unsupported(window, ctx, sample_db, pump):
    ctx.workspaces.open(sample_db)
    dialog = AskDialog(ctx, window)
    dialog.question.setPlainText("show 5 rows from customers")
    dialog._generate()
    assert dialog.preview.toPlainText().strip().upper().startswith("SELECT")
    assert dialog.insert_button.isEnabled()
    dialog._accept()
    assert dialog.result() == QDialog.DialogCode.Accepted
    assert "customers" in dialog.sql()

    dialog.question.setPlainText("what is the meaning of life")
    dialog._generate()
    assert dialog.preview.toPlainText() == ""
    assert not dialog.insert_button.isEnabled()


def test_studio_reports_empty_editor_and_missing_database(window, ctx, pump):
    window.navigate("studio")
    studio = window.views["studio"]
    assert isinstance(studio, StudioView)
    studio.open_sql("")
    studio.run_current()
    assert not studio.error_banner.isHidden()
    assert "empty" in studio.error_banner.text().lower()

    studio.open_sql("SELECT 1;")
    studio.run_current()
    assert "open a database" in studio.error_banner.text().lower()


def test_studio_tab_lifecycle(db, window, pump):
    studio = window.views["studio"]
    first = studio.current_editor()
    assert first is not None
    studio.new_tab("SELECT 2;")
    assert studio.tabs.count() == 2
    studio.close_tab(studio.tabs.count() - 1)
    assert studio.tabs.count() == 1
    studio.open_sql("SELECT 3;")
    studio.close_tab(0)  # last tab is cleared instead of removed
    assert studio.tabs.count() == 1
    assert studio.current_editor().sql() == ""


def test_studio_cancel_without_active_request(db, window, pump):
    studio = window.views["studio"]
    studio.cancel()
    studio._on_cancelled("unknown-request")  # ignored for foreign requests
    assert studio.status_chip.text() in {"ready", "valid · read-only", "invalid"}


def test_studio_save_and_export_all_formats(db, window, ctx, pump, tmp_path, monkeypatch):
    studio = window.views["studio"]
    _run(studio, "SELECT id, name, country FROM customers LIMIT 5;", pump)

    monkeypatch.setattr(QInputDialog, "getText", lambda *a, **k: ("Top customers", True))
    studio.save_current()
    saved = ctx.metadata.list_saved()
    assert any(query["name"] == "Top customers" for query in saved)
    assert "customers" in saved[0]["sql"]

    monkeypatch.setattr(QInputDialog, "getText", lambda *a, **k: ("", False))
    studio.save_current()  # cancelled dialog is a no-op

    for fmt in ("csv", "json", "excel", "pdf"):
        target = tmp_path / f"result.{ 'xlsx' if fmt == 'excel' else fmt}"
        monkeypatch.setattr(
            studio_module.QFileDialog, "getSaveFileName", lambda *a, _p=target, **k: (str(_p), "")
        )
        studio.export(fmt)
        assert target.exists() and target.stat().st_size > 0

    assert (tmp_path / "result.csv").read_text(encoding="utf-8").startswith("id,name,country")
    payload = json.loads((tmp_path / "result.json").read_text(encoding="utf-8"))
    assert payload["columns"] == ["id", "name", "country"]
    assert len(payload["rows"]) == 5
    assert (tmp_path / "result.pdf").read_bytes().startswith(b"%PDF")
    with zipfile.ZipFile(tmp_path / "result.xlsx") as workbook:
        assert "xl/workbook.xml" in workbook.namelist()


def test_studio_export_without_result_notifies(db, window, pump):
    studio = window.views["studio"]
    studio.results.clear()
    studio.export("csv")  # no result yet
    assert studio.results.current_result() is None


def test_studio_assistant_disabled_and_insert_path(db, window, ctx, pump, monkeypatch):
    studio = window.views["studio"]
    ctx.settings.set("nl_assist", False)
    studio.ask()
    ctx.settings.set("nl_assist", True)

    monkeypatch.setattr(AskDialog, "exec", lambda self: QDialog.DialogCode.Accepted)
    monkeypatch.setattr(AskDialog, "sql", lambda self: "SELECT COUNT(*) FROM orders;")
    studio.ask()
    assert "COUNT(*)" in studio.current_editor().sql()


def test_history_actions_round_trip(db, window, ctx, pump):
    studio = window.views["studio"]
    _run(studio, "SELECT id FROM customers LIMIT 3;", pump)

    window.navigate("history")
    view = window.views["history"]
    view.refresh()
    assert view.history_table.rowCount() >= 1
    view.history_table.selectRow(0)
    view._on_select()
    assert "SELECT" in view.detail_sql.toPlainText()

    view._copy_selected()
    from PySide6.QtWidgets import QApplication

    assert "SELECT" in QApplication.clipboard().text()

    view._save_selected()
    assert ctx.metadata.list_saved()

    view._open_selected()
    assert "SELECT" in studio.current_editor().sql()

    before = len(ctx.metadata.list_history())
    view.history_table.selectRow(0)
    view._delete_selected()
    assert len(ctx.metadata.list_history()) == before - 1

    view._clear()
    assert ctx.metadata.list_history() == []
    assert view.history_table.rowCount() == 0


def test_saved_query_actions(db, window, ctx, pump):
    ctx.metadata.save_query("Orders by city", str(db), "SELECT city FROM orders LIMIT 5;")
    window.navigate("history")
    view = window.views["history"]
    view.refresh()
    assert view.saved_table.rowCount() >= 1
    view.saved_table.selectRow(0)

    view._load_saved()
    assert "orders" in window.views["studio"].current_editor().sql().lower()
    view._copy_saved()
    view._delete_saved()
    assert ctx.metadata.list_saved() == []


def test_results_explorer_filter_export_and_paging(db, window, ctx, pump, tmp_path, monkeypatch):
    window.navigate("results")
    view = window.views["results"]
    view.table_combo.setCurrentIndex(view.table_combo.findData("orders"))
    assert pump(lambda: view.results.model.rowCount() > 0)

    view.page_combo.setCurrentIndex(view.page_combo.findData(25))
    pump()
    assert view.results.model.rowCount() == 25

    view._previous()
    assert view._offset == 0
    view.filter_edit.setText("total > 100")
    view._apply()
    assert pump(lambda: view.mode_chip.text() == "filtered query" and view.results.model.rowCount() > 0)
    assert view.results.model.rowCount() <= 25

    target = tmp_path / "filtered.csv"
    monkeypatch.setattr(
        studio_module.QFileDialog, "getSaveFileName", lambda *a, **k: (str(target), "")
    )
    view._export("csv")
    assert target.exists() and target.read_text(encoding="utf-8").startswith("id,")

    view.filter_edit.setText("SELECT * FROM orders")
    view._apply()  # expression is not valid inside a WHERE clause
    pump()
    view.filter_edit.setText("")
    view._apply()
    pump()


def test_results_explorer_last_page_and_export_without_rows(db, window, pump):
    window.navigate("results")
    view = window.views["results"]
    view.table_combo.setCurrentIndex(view.table_combo.findData("customers"))
    assert pump(lambda: view.results.model.rowCount() > 0)
    view._next()  # fewer rows than a page → "last page" notice
    view.results.clear()
    view._export("json")


def test_main_window_commands(db, window, ctx, pump, monkeypatch):
    window.refresh_schema()
    window.new_query_tab()
    window.format_query()
    assert window.views["studio"].tabs.count() >= 2
    window._preview_table("orders")
    assert "orders" in window.views["studio"].tabs.tabText(window.views["studio"].tabs.currentIndex()).lower()
    window._schema_query("__describe__:orders")
    window._schema_query("__column__:orders:status")
    window._schema_query("customers")
    window._focus_table("orders")
    window.toggle_schema_panel()
    window.toggle_schema_panel()
    window.close_database()
    window.refresh_schema()  # notifies instead of raising with no database


def test_theme_icons_exist(window):
    for name in (
        "query", "play", "download", "database", "table", "schema", "history",
        "compare", "settings", "search", "refresh", "close", "chevron", "unknown",
    ):
        assert not theme.make_icon(name, theme.INDIGO, 20).isNull()
    assert not theme.app_logo(40).isNull()
    assert not theme.app_icon().isNull()


def test_settings_corrupt_file_falls_back(paths):
    from src.core.config import SettingsManager

    paths.settings_file.write_text("{not json", encoding="utf-8")
    settings = SettingsManager(paths)
    assert settings.get("max_rows") >= 10
    settings.set("max_rows", 9999999)
    settings.save()
    assert SettingsManager(paths).get("max_rows") == 1_000_000
    settings.reset()
    assert settings.get("max_rows") == 5000
