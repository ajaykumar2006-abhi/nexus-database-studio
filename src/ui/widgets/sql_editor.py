"""SQL editor with syntax highlighting and schema-aware autocompletion."""

from __future__ import annotations

import re

from PySide6.QtCore import QRect, QSize, QStringListModel, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetricsF,
    QKeyEvent,
    QPainter,
    QSyntaxHighlighter,
    QTextCharFormat,
    QTextCursor,
    QTextDocument,
    QTextFormat,
)
from PySide6.QtWidgets import QCompleter, QPlainTextEdit, QTextEdit, QWidget

from ...core.models import SchemaSnapshot
from .. import theme

KEYWORDS = {
    "SELECT", "FROM", "WHERE", "GROUP", "BY", "ORDER", "HAVING", "LIMIT", "OFFSET", "JOIN", "LEFT",
    "RIGHT", "INNER", "OUTER", "FULL", "CROSS", "ON", "AS", "AND", "OR", "NOT", "NULL", "IS", "IN",
    "EXISTS", "BETWEEN", "LIKE", "GLOB", "CASE", "WHEN", "THEN", "ELSE", "END", "DISTINCT", "UNION",
    "ALL", "INTERSECT", "EXCEPT", "WITH", "RECURSIVE", "ASC", "DESC", "PRAGMA", "EXPLAIN", "CAST",
    "COLLATE", "USING", "NATURAL", "DEFAULT", "VALUES", "TRUE", "FALSE", "OVER", "PARTITION", "WINDOW",
    "FILTER", "NULLS", "FIRST", "LAST",
}
FUNCTIONS = {
    "COUNT", "SUM", "AVG", "MIN", "MAX", "ROUND", "ABS", "LENGTH", "LOWER", "UPPER", "SUBSTR", "TRIM",
    "COALESCE", "IFNULL", "NULLIF", "DATE", "DATETIME", "STRFTIME", "JULIANDAY", "PRINTF", "REPLACE",
    "INSTR", "TOTAL", "GROUP_CONCAT", "RANDOM", "ROW_NUMBER", "RANK", "DENSE_RANK", "LAG", "LEAD",
    "JSON_EXTRACT", "JSON_GROUP_ARRAY", "IIF",
}


class SqlHighlighter(QSyntaxHighlighter):
    """Token-based highlighter for SQLite SQL."""

    def __init__(self, document: QTextDocument) -> None:
        super().__init__(document)
        self._rules: list[tuple[re.Pattern, QTextCharFormat]] = []

        keyword_format = QTextCharFormat()
        keyword_format.setForeground(QColor(theme.INDIGO))
        keyword_format.setFontWeight(QFont.Weight.DemiBold)
        keyword_pattern = r"\b(" + "|".join(sorted(KEYWORDS, key=len, reverse=True)) + r")\b"
        self._rules.append((re.compile(keyword_pattern, re.IGNORECASE), keyword_format))

        function_format = QTextCharFormat()
        function_format.setForeground(QColor(theme.BLUE))
        function_pattern = r"\b(" + "|".join(sorted(FUNCTIONS, key=len, reverse=True)) + r")\s*(?=\()"
        self._rules.append((re.compile(function_pattern, re.IGNORECASE), function_format))

        string_format = QTextCharFormat()
        string_format.setForeground(QColor(theme.GREEN))
        self._rules.append((re.compile(r"'([^'\\]|\\.)*'"), string_format))
        self._rules.append((re.compile(r'"[^"]*"'), string_format))

        number_format = QTextCharFormat()
        number_format.setForeground(QColor("#9A5B13"))
        self._rules.append((re.compile(r"\b\d+(\.\d+)?\b"), number_format))

        comment_format = QTextCharFormat()
        comment_format.setForeground(QColor("#8F8A98"))
        comment_format.setFontItalic(True)
        self._rules.append((re.compile(r"--[^\n]*"), comment_format))
        self._comment_start = re.compile(r"/\*")
        self._comment_end = re.compile(r"\*/")
        self._comment_format = comment_format
        self._string_format = string_format

        parameter_format = QTextCharFormat()
        parameter_format.setForeground(QColor(theme.RED))
        self._rules.append((re.compile(r"[:@$?]\w+"), parameter_format))

    def highlightBlock(self, text: str) -> None:  # noqa: N802 - Qt API
        for pattern, fmt in self._rules:
            for match in pattern.finditer(text):
                self.setFormat(match.start(), match.end() - match.start(), fmt)
        self.setCurrentBlockState(0)
        start = self._comment_start.search(text)
        if start:
            end = self._comment_end.search(text, start.end())
            if end:
                self.setFormat(start.start(), end.end() - start.start(), self._comment_format)


class LineNumberArea(QWidget):
    def __init__(self, editor: SqlEditor) -> None:
        super().__init__(editor)
        self._editor = editor

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(self._editor.line_number_width(), 0)

    def paintEvent(self, event) -> None:  # noqa: N802
        self._editor.paint_line_numbers(event)


class SqlEditor(QPlainTextEdit):
    """Plain-text SQL editor with a gutter and completion popup."""

    runRequested = Signal()
    formatRequested = Signal()

    def __init__(self, parent: QWidget | None = None, font_size: int = 13) -> None:
        super().__init__(parent)
        self.setAccessibleName("SQL editor")
        self.setAccessibleDescription("Type a read-only SQLite query and press Ctrl+Enter to run it")
        self.setObjectName("SqlEditor")
        self.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.setTabStopDistance(QFontMetricsF(theme.mono_font(font_size)).horizontalAdvance(" ") * 4)
        self._font_size = font_size
        self._highlighter = SqlHighlighter(self.document())
        self._gutter = LineNumberArea(self)
        self._schema: SchemaSnapshot | None = None
        self._words: list[str] = []

        self._completer = QCompleter(self)
        self._completer.setWidget(self)
        self._completer.setCompletionMode(QCompleter.CompletionMode.PopupCompletion)
        self._completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self._completer.setModel(QStringListModel([], self))
        self._completer.activated[str].connect(self._insert_completion)

        self.blockCountChanged.connect(self._update_gutter_width)
        self.updateRequest.connect(self._update_gutter)
        self.cursorPositionChanged.connect(self._highlight_current_line)
        self._update_gutter_width()
        self.set_font_size(font_size)
        self._highlight_current_line()

    # ------------------------------------------------------------------ fonts
    def set_font_size(self, size: int) -> None:
        self._font_size = max(9, int(size))
        font = theme.mono_font(self._font_size)
        self.setFont(font)
        self.document().setDefaultFont(font)
        self._update_gutter_width()
        self.viewport().update()

    # ----------------------------------------------------------------- gutter
    def line_number_width(self) -> int:
        digits = max(2, len(str(max(1, self.blockCount()))))
        return 14 + int(self.fontMetrics().horizontalAdvance("9") * digits)

    def _update_gutter_width(self, *_args) -> None:
        self.setViewportMargins(self.line_number_width(), 0, 0, 0)

    def _update_gutter(self, rect: QRect, dy: int) -> None:
        if dy:
            self._gutter.scroll(0, dy)
        else:
            self._gutter.update(0, rect.y(), self._gutter.width(), rect.height())
        if rect.contains(self.viewport().rect()):
            self._update_gutter_width()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        rect = self.contentsRect()
        self._gutter.setGeometry(QRect(rect.left(), rect.top(), self.line_number_width(), rect.height()))

    def paint_line_numbers(self, event) -> None:
        painter = QPainter(self._gutter)
        painter.fillRect(event.rect(), QColor("#F1EEE7"))
        painter.setPen(QColor(theme.BORDER))
        painter.drawLine(self._gutter.width() - 1, event.rect().top(), self._gutter.width() - 1, event.rect().bottom())
        block = self.firstVisibleBlock()
        number = block.blockNumber()
        top = int(self.blockBoundingGeometry(block).translated(self.contentOffset()).top())
        bottom = top + int(self.blockBoundingRect(block).height())
        painter.setFont(theme.mono_font(max(9, self._font_size - 2)))
        while block.isValid() and top <= event.rect().bottom():
            if block.isVisible() and bottom >= event.rect().top():
                current = block.blockNumber() == self.textCursor().blockNumber()
                painter.setPen(QColor(theme.INDIGO) if current else QColor("#A6A0AE"))
                painter.drawText(
                    0, top, self._gutter.width() - 8, int(self.fontMetrics().height()),
                    Qt.AlignmentFlag.AlignRight, str(number + 1),
                )
            block = block.next()
            top = bottom
            bottom = top + int(self.blockBoundingRect(block).height())
            number += 1
        painter.end()

    def _highlight_current_line(self) -> None:
        selection = QTextEdit.ExtraSelection()
        selection.format.setBackground(QColor("#FAF8FF"))
        selection.format.setProperty(QTextFormat.Property.FullWidthSelection, True)
        selection.cursor = self.textCursor()
        selection.cursor.clearSelection()
        self.setExtraSelections([selection])

    # ------------------------------------------------------------ completion
    def set_schema(self, schema: SchemaSnapshot | None) -> None:
        self._schema = schema
        words: set[str] = set(KEYWORDS) | set(FUNCTIONS)
        if schema is not None:
            for table in schema.all_relations():
                words.add(table.name)
                for column in table.columns:
                    words.add(column.name)
                    words.add(f"{table.name}.{column.name}")
        self._words = sorted(words)
        self._completer.model().setStringList(self._words)

    def completions(self) -> list[str]:
        return list(self._words)

    def _word_under_cursor(self) -> tuple[str, int]:
        cursor = self.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.StartOfWord, QTextCursor.MoveMode.KeepAnchor)
        text = cursor.selectedText()
        return text, cursor.selectionStart()

    def _insert_completion(self, completion: str) -> None:
        cursor = self.textCursor()
        prefix_length = len(self._completer.completionPrefix())
        if prefix_length:
            cursor.movePosition(
                QTextCursor.MoveOperation.Left,
                QTextCursor.MoveMode.KeepAnchor,
                prefix_length,
            )
            cursor.removeSelectedText()
        cursor.insertText(completion)
        self.setTextCursor(cursor)

    def _update_completer(self) -> None:
        prefix, _position = self._word_under_cursor()
        if not prefix or len(prefix) < 2:
            self._completer.popup().hide()
            return
        self._completer.setCompletionPrefix(prefix)
        if self._completer.completionCount() == 0:
            self._completer.popup().hide()
            return
        popup = self._completer.popup()
        popup.setCurrentIndex(self._completer.completionModel().index(0, 0))
        rect = self.cursorRect()
        rect.setWidth(popup.sizeHintForColumn(0) + popup.verticalScrollBar().sizeHint().width() + 24)
        self._completer.complete(rect)

    def show_completions(self) -> None:
        self._completer.setCompletionPrefix("")
        self._completer.setModel(QStringListModel(self._words, self))
        self._update_completer()

    # ------------------------------------------------------------------- keys
    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        popup_visible = self._completer.popup().isVisible()
        if popup_visible and event.key() in (Qt.Key.Key_Enter, Qt.Key.Key_Return, Qt.Key.Key_Escape, Qt.Key.Key_Tab):
            event.ignore()
            return
        if event.key() == Qt.Key.Key_Space and event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self.show_completions()
            return
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self.runRequested.emit()
            return
        super().keyPressEvent(event)
        if event.key() in (
            Qt.Key.Key_Backspace,
            Qt.Key.Key_Left,
            Qt.Key.Key_Right,
            Qt.Key.Key_Up,
            Qt.Key.Key_Down,
            Qt.Key.Key_Home,
            Qt.Key.Key_End,
        ):
            self._completer.popup().hide()
            return
        self._update_completer()

    # ------------------------------------------------------------------ text
    def sql(self) -> str:
        return self.toPlainText()

    def set_sql(self, text: str) -> None:
        self.setPlainText(text)

    def current_statement(self) -> str:
        """Return the selection if present, otherwise the whole document."""

        cursor = self.textCursor()
        if cursor.hasSelection():
            return cursor.selectedText().replace("\u2029", "\n")
        return self.toPlainText()

    def go_to_line(self, line: int) -> None:
        cursor = QTextCursor(self.document().findBlockByNumber(max(0, line - 1)))
        self.setTextCursor(cursor)
        self.centerCursor()
