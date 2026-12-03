"""Deep widget tests: SQL editor, schema tree, relationship diagram, results grid.

These build the real widgets, feed them a real schema read from the sample
database and exercise the interaction paths (keyboard shortcuts, completion
popup, context menu, diagram hit-testing, grid paging and clipboard export)
instead of only importing the classes.
"""

from __future__ import annotations

import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QKeyEvent, QMouseEvent, QTextCursor

from src.core.models import QueryResult
from src.ui import theme
from src.ui.widgets.results_grid import ResultModel, ResultsGrid, display_value
from src.ui.widgets.schema_tree import RelationshipDiagram, SchemaTree
from src.ui.widgets.sql_editor import SqlEditor, SqlHighlighter


@pytest.fixture()
def editor(application, schema):
    widget = SqlEditor()
    widget.resize(760, 420)
    widget.show()
    widget.set_schema(schema)
    yield widget
    widget.close()


def _key(key, modifiers=Qt.KeyboardModifier.NoModifier) -> QKeyEvent:
    return QKeyEvent(QEvent.Type.KeyPress, key, modifiers)


# --------------------------------------------------------------------- editor
def test_editor_text_roundtrip_and_statement_selection(editor):
    editor.set_sql("SELECT 1;")
    assert editor.sql() == "SELECT 1;"
    assert editor.current_statement() == "SELECT 1;"

    cursor = editor.textCursor()
    cursor.movePosition(QTextCursor.MoveOperation.Start)
    cursor.movePosition(
        QTextCursor.MoveOperation.Right, QTextCursor.MoveMode.KeepAnchor, 6
    )
    editor.setTextCursor(cursor)
    assert editor.current_statement() == "SELECT"


def test_editor_font_size_and_gutter_width(editor):
    editor.set_font_size(2)  # clamped to the minimum
    assert editor._font_size == 9
    small = editor.line_number_width()
    editor.set_sql("\n".join(f"SELECT {index};" for index in range(120)))
    editor.set_font_size(16)
    assert editor.line_number_width() > small


def test_editor_line_numbers_paint(application, editor):
    editor.set_sql("SELECT 1;\nSELECT 2;\nSELECT 3;")
    editor.go_to_line(2)
    pixmap = editor._gutter.grab()
    assert not pixmap.isNull()
    editor.resize(400, 200)
    application.processEvents()


def test_editor_completion_uses_schema(editor):
    words = editor.completions()
    assert "SELECT" in words
    assert any(word.endswith("orders") or word == "orders" for word in words)
    assert any("." in word for word in words)


def test_editor_completion_insert(editor):
    editor.set_sql("SEL")
    cursor = editor.textCursor()
    cursor.movePosition(QTextCursor.MoveOperation.End)
    editor.setTextCursor(cursor)
    editor._completer.setCompletionPrefix("SEL")
    editor._insert_completion("SELECT")
    assert editor.sql().startswith("SELECT")


def test_editor_completion_popup_paths(editor):
    editor.set_sql("SE")
    editor.moveCursor(QTextCursor.MoveOperation.End)
    editor.show_completions()
    editor._update_completer()
    editor.set_sql("x = ")
    editor.moveCursor(QTextCursor.MoveOperation.End)
    editor._update_completer()  # single character: popup hides
    assert editor.sql().endswith("x = ")


def test_editor_keyboard_shortcuts(editor):
    emitted = {"run": 0}
    editor.runRequested.connect(lambda: emitted.__setitem__("run", emitted["run"] + 1))
    editor.keyPressEvent(_key(Qt.Key.Key_Return, Qt.KeyboardModifier.ControlModifier))
    assert emitted["run"] == 1
    editor.keyPressEvent(_key(Qt.Key.Key_Space, Qt.KeyboardModifier.ControlModifier))
    editor.keyPressEvent(_key(Qt.Key.Key_Left))
    editor.keyPressEvent(_key(Qt.Key.Key_A))


def test_editor_ignores_keys_while_popup_visible(editor):
    editor._completer.popup().show()
    try:
        editor.keyPressEvent(_key(Qt.Key.Key_Escape))
        editor.keyPressEvent(_key(Qt.Key.Key_Return))
    finally:
        editor._completer.popup().hide()


def test_highlighter_marks_every_token_kind(application):
    editor = SqlEditor()
    editor.setPlainText(
        "SELECT COUNT(*) FROM orders -- comment\n"
        "WHERE name = 'alpha' AND status = \"ok\" AND id > 12 AND x = :param\n"
        "/* block comment */"
    )
    SqlHighlighter(editor.document()).rehighlight()
    formats = editor.document().findBlockByNumber(0).layout().formats()
    assert formats
    editor.close()


# ----------------------------------------------------------------- tree/diagram
def test_schema_tree_builds_filter_and_selects(application, schema):
    tree = SchemaTree()
    tree.resize(360, 520)
    tree.show()
    tree.set_schema(schema)
    assert "tables" in tree.summary.text()
    assert tree.tree.topLevelItemCount() >= 4

    selected: list[str] = []
    tree.tableSelected.connect(selected.append)
    tree.tree.topLevelItem(0).setSelected(True)
    assert selected

    filter_text = tree.tree.topLevelItem(0).text(0)[:3]
    tree.search.setText(filter_text)
    visible = [
        tree.tree.topLevelItem(index)
        for index in range(tree.tree.topLevelItemCount())
        if not tree.tree.topLevelItem(index).isHidden()
    ]
    assert visible
    tree.search.setText("")
    tree.search.setText("definitely-not-present-xyz")
    assert all(
        tree.tree.topLevelItem(index).isHidden()
        for index in range(tree.tree.topLevelItemCount())
    )
    tree.set_empty("closed")
    assert tree.summary.text() == "closed"
    tree.close()


def test_schema_tree_double_click_and_menu(application, schema, monkeypatch):
    tree = SchemaTree()
    tree.show()
    tree.set_schema(schema)
    previews: list[str] = []
    queries: list[str] = []
    tree.previewRequested.connect(previews.append)
    tree.queryRequested.connect(queries.append)

    item = tree.tree.topLevelItem(0)
    tree._on_double_click(item, 0)
    assert previews == [item.text(0)]

    tree.tree.setCurrentItem(item)
    menu = tree._build_menu(item)
    assert menu is not None
    actions = menu.actions()
    assert len(actions) >= 4
    actions[0].trigger()
    actions[1].trigger()
    actions[2].trigger()
    actions[3].trigger()
    assert previews
    assert queries

    # A column row exposes the extra "open column query" action.
    columns_group = next(
        item.child(index) for index in range(item.childCount())
        if item.child(index).text(0).startswith("Columns")
    )
    column_item = columns_group.child(0)
    column_menu = tree._build_menu(column_item)
    assert column_menu is not None
    assert len(column_menu.actions()) >= 5
    column_menu.actions()[0].trigger()
    assert queries[-1].startswith("__column__:")
    tree.close()


def test_schema_tree_menu_outside_item_is_noop(application, schema, monkeypatch):
    tree = SchemaTree()
    tree.show()
    tree.set_schema(schema)
    tree._show_menu(QPoint(-50, -50))  # no item under the cursor: nothing opens
    item = tree.tree.topLevelItem(0)
    assert tree._build_menu(item) is not None
    tree.close()


def test_relationship_diagram_layout_paint_and_activation(application, schema):
    diagram = RelationshipDiagram()
    diagram.resize(900, 620)
    diagram.show()
    diagram.set_schema(None)
    assert not diagram.grab().isNull()
    diagram.set_schema(schema)
    assert diagram._positions
    assert diagram.sizeHint().width() > 0
    assert not diagram.grab().isNull()

    activated: list[str] = []
    diagram.tableActivated.connect(activated.append)
    name = next(iter(diagram._positions))
    point = diagram._positions[name] + QPointF(12, 12)
    event = QMouseEvent(
        QEvent.Type.MouseButtonDblClick,
        point,
        point,
        Qt.MouseButton.LeftButton,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    diagram.mouseDoubleClickEvent(event)
    assert activated == [name]

    empty_point = QPointF(5000, 5000)
    diagram.mouseDoubleClickEvent(
        QMouseEvent(
            QEvent.Type.MouseButtonDblClick,
            empty_point,
            empty_point,
            Qt.MouseButton.LeftButton,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
        )
    )
    assert activated == [name]
    diagram.close()


# ------------------------------------------------------------------ results
def _result(rows: int = 250) -> QueryResult:
    return QueryResult(
        columns=["id", "name", "total", "note"],
        rows=[
            (
                index,
                f"customer {index % 17}",
                round(index * 1.5, 2),
                None if index % 5 == 0 else f"note {index}",
            )
            for index in range(rows)
        ],
        elapsed_ms=3.5,
        row_count=rows,
        statement_type="select",
    )


def test_results_grid_paging_sorting_and_tsv(application):
    grid = ResultsGrid(page_size=50)
    grid.resize(1000, 600)
    grid.show()
    grid.set_result(_result())
    assert grid.current_result() is not None
    assert grid.model.page_count == 5
    assert grid.page_label.text().startswith("page 1 / 5")
    assert not grid.prev_button.isEnabled()

    grid._next()
    assert grid.model.page == 1
    assert grid.prev_button.isEnabled()
    grid._previous()
    assert grid.model.page == 0

    tsv = grid.selected_tsv()
    assert tsv.splitlines()[0].startswith("id\tname")

    grid.table.selectRow(0)
    selected = grid.selected_tsv()
    assert selected.splitlines()[0] == "id\tname\ttotal\tnote"

    grid.model.sort(2, Qt.SortOrder.DescendingOrder)
    assert grid.model.data(grid.model.index(0, 2)) is not None

    grid.set_page_size(25)
    assert grid.model.page_size == 25
    grid.clear()
    assert grid.current_result() is None
    assert grid.page_label.text() == "page 1 / 1"
    grid.close()


def test_results_grid_table_preview_and_empty_state(application):
    grid = ResultsGrid()
    grid.show()
    grid.show_table(["a", "b"], [(1, 2), (3, 4)], label="preview")
    assert grid.columns() == ["a", "b"]
    assert "2" in grid.rows_label.text()
    grid.show_table(["a"], [], label="preview")
    assert grid.table.isHidden()
    grid.close()


def test_result_model_handles_none_bytes_and_huge_text(application):
    model = ResultModel(page_size=10)
    model.set_rows(
        ["v"],
        [(None,), (b"\x00\x01" * 20,), ("x" * 400,), (2.0,), (1234567.891,), (True,)],
    )
    values = [model.data(model.index(row, 0)) for row in range(model.rowCount())]
    assert values[0] == "NULL"
    assert values[1].endswith("…")
    assert values[2].endswith("…")
    assert values[3] == "2"
    assert model.data(model.index(0, 0), Qt.ItemDataRole.ToolTipRole) is None
    assert display_value(3.5) == "3.5"
    model.sort(0)
    assert model.rowCount() == 6
    model.clear()
    assert model.rowCount() == 0


def test_result_model_ignores_out_of_range_sort(application):
    model = ResultModel()
    model.set_rows(["a"], [(1,)])
    model.sort(9)
    assert model.rowCount() == 1


def test_results_grid_wraps_long_truncation_notice(application):
    result = _result(10)
    result.truncated = True
    result.notices = ["Result limited to 10 rows (the configured row cap)."]
    grid = ResultsGrid()
    grid.set_result(result)
    assert not grid.truncated_chip.isHidden()
    assert "row cap" in grid.notice_label.text()
    grid.close()


def test_theme_icons_used_by_widgets(application):
    for name in ("table", "results", "key", "column", "index", "database"):
        assert not theme.make_icon(name, theme.INDIGO, 16).isNull()
