"""Shell-level tests: menu commands, modal dialogs, icons and data paths."""

from __future__ import annotations

import pytest
from PySide6.QtWidgets import QDialog

from src.core.config import SettingsManager, build_paths
from src.ui import main_window as main_window_module
from src.ui import theme
from src.ui.views.studio import AskDialog


@pytest.fixture()
def opened(window, ctx, sample_db, pump):
    ctx.workspaces.open(sample_db)
    pump()
    return window


def test_theme_icons_and_branding(window):
    for name in (
        "workspace", "query", "schema", "table", "column", "key", "index", "results",
        "analytics", "history", "compare", "settings", "database", "search", "refresh",
        "export", "format", "save", "plus", "play", "stop", "trash", "chevron", "unknown",
    ):
        assert not theme.make_icon(name, theme.INDIGO, 20).isNull()
    assert not theme.app_logo(40).isNull()
    assert not theme.app_icon().isNull()


def test_navigation_handles_unknown_keys(window):
    before = window.current_view()
    window.navigate("does-not-exist")
    assert window.current_view() is before


def test_refresh_schema_requires_database(window):
    window.refresh_schema()  # no workspace: notifies, must not raise
    assert window.ctx.workspaces.active is None


def test_load_sample_from_menu(window, ctx, pump):
    window.load_sample()
    assert pump(lambda: ctx.workspaces.active is not None, timeout=10)
    assert ctx.workspaces.active.schema.table_count >= 5
    window.refresh_schema()
    assert ctx.workspaces.active is not None


def test_open_database_delegates_to_workspace_view(window, monkeypatch, pump):
    calls: list[bool] = []

    def fake_dialog(self):
        calls.append(True)

    monkeypatch.setattr(main_window_module.WorkspaceView, "open_database_dialog", fake_dialog)
    window.open_database()
    assert calls
    assert window.current_view() is window.views["workspace"]


def test_about_and_guard_dialogs_use_real_summary(window, monkeypatch):
    seen: list[str] = []
    monkeypatch.setattr(main_window_module.QMessageBox, "about", lambda *a, **k: seen.append("about"))
    monkeypatch.setattr(main_window_module.QMessageBox, "information", lambda *a, **k: seen.append("guard"))
    window.show_about()
    window.show_guard()
    assert seen == ["about", "guard"]


def test_command_palette_and_assistant_dialogs(window, monkeypatch):
    monkeypatch.setattr(main_window_module.CommandPalette, "exec", lambda self: 0)
    window.open_palette()

    monkeypatch.setattr(AskDialog, "exec", lambda self: QDialog.DialogCode.Rejected)
    window.ask_assistant()
    assert window.current_view() is window.views["studio"]


def test_query_commands_on_open_database(opened, ctx, pump):
    window = opened
    window.new_query_tab()
    assert window.views["studio"].tabs.count() >= 2
    window.format_query()
    window.run_query()
    pump()
    window.cancel_query()
    window.open_sql("SELECT id FROM customers LIMIT 2;", title="Customers")
    assert window.views["studio"].tabs.tabText(window.views["studio"].tabs.currentIndex()) == "Customers"


def test_save_query_command(opened, ctx, monkeypatch):
    window = opened
    studio = window.views["studio"]
    studio.open_sql("SELECT 1 AS one;")
    monkeypatch.setattr("src.ui.views.studio.QInputDialog.getText", lambda *a, **k: ("Saved from menu", True))
    window.save_query()
    assert any(query["name"] == "Saved from menu" for query in ctx.metadata.list_saved())

    monkeypatch.setattr("src.ui.views.studio.QInputDialog.getText", lambda *a, **k: ("", False))
    window.save_query()  # cancelled


def test_settings_apply_updates_studio(opened, ctx, pump):
    window = opened
    window.navigate("settings")
    view = window.views["settings"]
    view.font_size.setValue(15)
    view.apply()
    pump()
    assert ctx.settings.get("editor_font_size") == 15
    window._apply_settings()


def test_window_state_is_persisted(window, ctx):
    window.resize(1300, 820)
    window.close()
    window_state = ctx.settings.get("window")
    assert window_state["width"] >= 1180
    assert window_state["height"] >= 760


def test_recent_database_list_is_deduplicated(settings):
    settings.add_recent("/tmp/a.db")
    settings.add_recent("/tmp/b.db")
    settings.add_recent("/tmp/a.db")
    recent = settings.get("recent_databases")
    assert recent[:2] == ["/tmp/a.db", "/tmp/b.db"]


def test_settings_change_listener_can_unsubscribe(settings):
    seen: list[dict] = []
    unsubscribe = settings.on_change(seen.append)
    settings.set("page_size", 50)
    assert seen
    unsubscribe()
    settings.set("page_size", 100)
    assert len(seen) == 1


def test_data_dir_environment_override(tmp_path, monkeypatch):
    target = tmp_path / "nexus-data"
    monkeypatch.setenv("NEXUS_DATA_DIR", str(target))
    assert build_paths().root == target.resolve()

    monkeypatch.delenv("NEXUS_DATA_DIR")
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "xdg"))
    assert build_paths().root == tmp_path / "xdg" / "nexus-studio"


def test_corrupt_settings_are_clamped(paths):
    paths.settings_file.write_text('{"page_size": 999999}', encoding="utf-8")
    settings = SettingsManager(paths)
    assert settings.get("page_size") == 5000
