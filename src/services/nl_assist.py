"""Offline, rule-based natural-language to SQL assistance.

No cloud model, no API key: the assistant parses a handful of question shapes,
binds the table and column names *against the real schema* and shows the SQL it
produced.  Every generated statement is read-only and still passes through the
same validator and guard as a hand-written query.  When a request does not match a
supported shape it says so instead of inventing SQL.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from ..core.models import SchemaSnapshot, TableInfo


@dataclass
class NLResult:
    ok: bool
    sql: str = ""
    explanation: str = ""
    rule: str = ""
    warnings: list[str] = field(default_factory=list)


def _quote(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _number(text: str, default: int) -> int:
    match = re.search(r"\b(\d{1,6})\b", text)
    return int(match.group(1)) if match else default


class NaturalLanguageAssistant:
    """Translates supported English questions into read-only SQL."""

    def __init__(self, schema: SchemaSnapshot | None = None) -> None:
        self._schema = schema

    def set_schema(self, schema: SchemaSnapshot | None) -> None:
        self._schema = schema

    # ------------------------------------------------------------------ helpers
    def _tables(self) -> list[TableInfo]:
        if self._schema is None:
            return []
        return [*self._schema.tables, *self._schema.views]

    def _find_table(self, text: str) -> TableInfo | None:
        lowered = text.lower()
        best: TableInfo | None = None
        best_length = 0
        for table in self._tables():
            name = table.name.lower()
            if name and name in lowered and len(name) > best_length:
                best, best_length = table, len(name)
        return best

    def _find_column(self, text: str, table: TableInfo | None) -> str | None:
        candidates = table.columns if table else [column for t in self._tables() for column in t.columns]
        lowered = text.lower()
        best: str | None = None
        best_length = 0
        for column in candidates:
            name = column.name.lower()
            if name and re.search(rf"\b{re.escape(name)}\b", lowered) and len(name) > best_length:
                best, best_length = column.name, len(name)
        return best

    # ---------------------------------------------------------------- generate
    def explain(self, text: str) -> NLResult:
        question = (text or "").strip().rstrip("?.!")
        if not question:
            return NLResult(False, explanation="Type a question about your database first.")
        if self._schema is None or not self._tables():
            return NLResult(False, explanation="Open a database with at least one table first.")

        lowered = question.lower()
        table = self._find_table(question)

        if re.search(r"\b(list|show|what)\b.*\btables?\b", lowered) or lowered in {"tables", "all tables"}:
            sql = (
                "SELECT name AS table_name, type\n"
                "FROM sqlite_master\n"
                "WHERE type IN ('table','view') AND name NOT LIKE 'sqlite_%'\n"
                "ORDER BY name;"
            )
            return NLResult(True, sql, "Lists every table and view in the database.", "list-tables")

        if table is None:
            names = ", ".join(t.name for t in self._tables()[:6])
            return NLResult(
                False,
                explanation=(
                    "I could not match a table name in that question. Mention one of: "
                    f"{names}{'…' if len(self._tables()) > 6 else ''}. "
                    "Supported shapes: 'show 20 rows from customers', 'count rows in orders', "
                    "'top 10 products by price', 'average total in orders', 'columns of employees'."
                ),
            )

        quoted = _quote(table.name)

        if re.search(r"\b(columns?|describe|schema|structure|fields?)\b", lowered):
            sql = f"PRAGMA table_info({quoted});"
            return NLResult(
                True,
                sql,
                f"Describes the columns of {table.name} (name, type, NOT NULL, default, primary key).",
                "describe-table",
            )

        if re.search(r"\bindex(es)?\b", lowered):
            sql = f"PRAGMA index_list({quoted});"
            return NLResult(True, sql, f"Lists the indexes defined on {table.name}.", "list-indexes")

        count_request = re.search(r"\b(count|how many|number of)\b", lowered)
        if count_request and not re.search(r"\bby\b|\bper\b", lowered):
            sql = f"SELECT COUNT(*) AS row_count FROM {quoted};"
            return NLResult(True, sql, f"Counts every row in {table.name}.", "count-rows")

        column = self._find_column(question, table)

        if re.search(r"\bnull(s|ed)?\b", lowered) and column:
            sql = (
                f"SELECT COUNT(*) AS missing_values\nFROM {quoted}\n"
                f"WHERE {_quote(column)} IS NULL;"
            )
            return NLResult(
                True, sql, f"Counts rows where {table.name}.{column} is NULL.", "count-nulls"
            )

        if re.search(r"\bduplicates?\b", lowered) and column:
            sql = (
                f"SELECT {_quote(column)}, COUNT(*) AS occurrences\nFROM {quoted}\n"
                f"GROUP BY {_quote(column)}\nHAVING COUNT(*) > 1\nORDER BY occurrences DESC\nLIMIT 50;"
            )
            return NLResult(
                True, sql, f"Finds duplicated values of {table.name}.{column}.", "find-duplicates"
            )

        aggregate = re.search(r"\b(average|avg|mean|total|sum|max|maximum|min|minimum)\b", lowered)
        if aggregate and column:
            word = aggregate.group(1)
            function = "AVG" if word in ("average", "avg", "mean") else "SUM" if word in ("total", "sum") else word.upper()
            alias = f"{function.lower()}_{column.lower()}"
            sql = f'SELECT {function}({_quote(column)}) AS "{alias}"\nFROM {quoted};'
            return NLResult(
                True, sql, f"Computes {function} of {table.name}.{column}.", "aggregate"
            )

        if re.search(r"\btop\b|\bhighest\b|\blargest\b|\bmost\b|\bdescending\b", lowered):
            if column is None:
                return NLResult(
                    False,
                    explanation=(
                        f"Tell me which column to sort {table.name} by, for example: "
                        f"'top 10 {table.name} by {table.columns[0].name if table.columns else 'id'}'."
                    ),
                )
            limit = _number(question, 10)
            sql = (
                f"SELECT *\nFROM {quoted}\nORDER BY {_quote(column)} DESC\nLIMIT {limit};"
            )
            return NLResult(
                True, sql, f"Returns the {limit} rows of {table.name} with the highest {column}.", "top-n"
            )

        if re.search(r"\b(commonly|most common|popular|distribution|group|per|by)\b", lowered) and column:
            sql = (
                f"SELECT {_quote(column)}, COUNT(*) AS occurrences\nFROM {quoted}\n"
                f"GROUP BY {_quote(column)}\nORDER BY occurrences DESC\nLIMIT 20;"
            )
            return NLResult(
                True, sql, f"Counts rows per {column} in {table.name}, most frequent first.", "group-count"
            )

        limit = _number(question, 20)
        order = ""
        if table.primary_key:
            order = f"\nORDER BY {_quote(table.primary_key[0])}"
        sql = f"SELECT *\nFROM {quoted}{order}\nLIMIT {limit};"
        return NLResult(
            True,
            sql,
            f"Shows up to {limit} rows from {table.name}. Add 'top … by <column>' to sort.",
            "sample-rows",
        )

    def examples(self) -> list[str]:
        if not self._tables():
            return ["open a database to see examples"]
        table = self._tables()[0]
        examples = [
            f"show 20 rows from {table.name}",
            f"count rows in {table.name}",
            f"columns of {table.name}",
            "list tables",
        ]
        numeric = next(
            (c.name for c in table.columns if any(token in c.type.upper() for token in ("INT", "REAL", "NUM", "DEC"))),
            None,
        )
        if numeric:
            examples.append(f"top 5 {table.name} by {numeric}")
            examples.append(f"average {numeric} in {table.name}")
        return examples
