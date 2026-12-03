"""Settings persistence, metadata storage and workspace management."""

from __future__ import annotations

import time

import pytest

from src.core.config import SettingsManager
from src.core.models import QueryHistoryEntry
from src.security.guard import DatabaseValidationError
from src.services.workspace import WorkspaceManager


# --------------------------------------------------------------------- settings
def test_settings_defaults(paths):
    settings = SettingsManager(paths)
    assert settings.get("max_rows") == 5000
    assert settings.get("page_size") == 100
    assert settings.get("nl_assist") is True
    assert settings.get("recent_databases") == []


def test_settings_persist_across_instances(paths):
    SettingsManager(paths).update({"max_rows": 250, "editor_font_size": 16})
    reloaded = SettingsManager(paths)
    assert reloaded.get("max_rows") == 250
    assert reloaded.get("editor_font_size") == 16


def test_settings_clamp_out_of_range_values(paths):
    paths.settings_file.write_text(
        '{"max_rows": 999999999, "query_timeout_s": 0, "page_size": 5, "editor_font_size": 200}',
        encoding="utf-8",
    )
    settings = SettingsManager(paths)
    assert settings.get("max_rows") == 1_000_000
    assert settings.get("query_timeout_s") == 1
    assert settings.get("page_size") == 10
    assert settings.get("editor_font_size") == 28


def test_settings_reset(paths):
    settings = SettingsManager(paths)
    settings.set("max_rows", 77)
    settings.reset()
    assert settings.get("max_rows") == 5000


def test_recent_databases_are_deduplicated(paths):
    settings = SettingsManager(paths)
    settings.add_recent("/tmp/a.db")
    settings.add_recent("/tmp/b.db")
    settings.add_recent("/tmp/a.db")
    assert settings.get("recent_databases")[:2] == ["/tmp/a.db", "/tmp/b.db"]


def test_settings_listeners_are_called(paths):
    settings = SettingsManager(paths)
    seen = []
    settings.on_change(seen.append)
    settings.set("page_size", 250)
    assert seen and seen[-1]["page_size"] == 250


# --------------------------------------------------------------------- metadata
def test_history_records_and_orders(metadata):
    for index in range(3):
        metadata.add_history(
            QueryHistoryEntry(
                ts=time.time() + index,
                database="/tmp/demo.db",
                sql=f"SELECT {index};",
                duration_ms=1.5 + index,
                row_count=index,
                status="ok",
            )
        )
    entries = metadata.list_history()
    assert [entry.sql for entry in entries] == ["SELECT 2;", "SELECT 1;", "SELECT 0;"]
    assert metadata.history_stats()["total"] == 3
    assert metadata.history_stats()["ok"] == 3


def test_history_search_and_errors(metadata):
    metadata.add_history(QueryHistoryEntry(sql="SELECT * FROM orders;", status="ok", database="/tmp/a.db"))
    metadata.add_history(
        QueryHistoryEntry(sql="SELECT missing FROM x;", status="error", error="no such column", database="/tmp/b.db")
    )
    assert len(metadata.list_history(search="orders")) == 1
    stats = metadata.history_stats()
    assert stats["failed"] == 1
    assert stats["avg_ms"] >= 0


def test_history_delete_and_clear(metadata):
    first = metadata.add_history(QueryHistoryEntry(sql="SELECT 1;"))
    metadata.add_history(QueryHistoryEntry(sql="SELECT 2;"))
    assert metadata.delete_history(first) == 1
    assert metadata.history_stats()["total"] == 1
    assert metadata.clear_history() == 1
    assert metadata.history_stats()["total"] == 0


def test_saved_queries_crud(metadata):
    query_id = metadata.save_query("Revenue", "/tmp/demo.db", "SELECT 1;")
    saved = metadata.list_saved()
    assert saved[0]["name"] == "Revenue"
    metadata.update_saved_query(query_id, "Revenue v2", "SELECT 2;")
    assert metadata.list_saved()[0]["name"] == "Revenue v2"
    assert metadata.delete_saved(query_id) == 1
    assert metadata.list_saved() == []


def test_metadata_database_is_separate(paths, metadata):
    assert paths.metadata_db.exists()
    assert metadata.list_history() == []


# -------------------------------------------------------------------- workspace
def test_workspace_opens_sample(application, paths, settings):
    manager = WorkspaceManager(settings, paths)
    workspace = manager.open_sample()
    assert manager.active is workspace
    assert workspace.schema.table_count == 5
    assert settings.get("recent_databases")[0] == workspace.path


def test_workspace_signals(application, paths, settings):
    manager = WorkspaceManager(settings, paths)
    events = {"changed": 0, "active": 0}
    manager.changed.connect(lambda: events.__setitem__("changed", events["changed"] + 1))
    manager.activeChanged.connect(lambda _ws: events.__setitem__("active", events["active"] + 1))
    workspace = manager.open_sample()
    assert events["changed"] >= 1
    assert events["active"] >= 1
    manager.close(workspace.path)
    assert manager.active is None
    assert manager.all() == []


def test_workspace_rejects_invalid_file(application, paths, settings, tmp_path):
    manager = WorkspaceManager(settings, paths)
    errors: list[str] = []
    manager.errorOccurred.connect(errors.append)
    fake = tmp_path / "fake.db"
    fake.write_text("nope", encoding="utf-8")
    with pytest.raises(DatabaseValidationError):
        manager.open(fake)
    assert errors


def test_workspace_switching_and_refresh(application, paths, settings, sample_db):
    manager = WorkspaceManager(settings, paths)
    first = manager.open(sample_db)
    second = manager.open_sample()
    manager.set_active(first.path)
    assert manager.active is first
    manager.refresh()
    assert manager.find(first.path).schema.table_count == first.schema.table_count
    manager.close_all()
    assert manager.active is None
    assert second.path
