# NEXUS — how it works

This document explains NEXUS from the file picker to the exported spreadsheet:
how a database is validated, how a statement is checked, where the read-only
boundary sits, what is stored, and what the tool deliberately cannot do. Every
statement here corresponds to code under `src/`.

- **Product:** NEXUS — Database Management & SQL Intelligence Studio
- **Version:** 1.0.0
- **Stack:** Python 3.11–3.13, PySide6 (Qt 6), SQLite, sqlglot, pandas, openpyxl, ReportLab
- **Diagrams:** [architecture](docs/architecture.svg) · [data flow](docs/data-flow.svg)

---

## 1. What it is

NEXUS is a desktop SQLite workspace. You open one or more database files, read
their schema, write and run SQL, browse tables page by page, profile data,
compare two databases, keep a query history, and export results as CSV, JSON,
Excel or PDF.

The defining property: **it never writes to your databases.** Every user file is
opened with SQLite's own `mode=ro` flag and a deny-by-default authorizer, so a
write statement fails even if the validator were bypassed.

## 2. Why it was built

SQLite is everywhere — application files, mobile backups, analytics extracts,
test fixtures — but the GUI tooling around it is either paid, Windows-only,
tied to one large database server, or happy to run `DROP TABLE` because you
pressed Enter. For inspecting an unfamiliar `.db` file, the safe workflow should
be the default workflow, not a checkbox you remember to enable.

NEXUS exists to make that safe workflow the only one:

1. **Inspect safely** — schema, keys, indexes and relationships from a file you
   did not create.
2. **Answer questions** — real SQL, with completion, validation and a plan.
3. **Produce evidence** — paged results, profiles, comparisons and exports.

## 3. Who it is for

Developers debugging an application's SQLite state, analysts exploring an extract
before importing it, students learning SQL against a real database, and anyone who
received a `.db` file and wants to look inside without risk.

## 4. The screens

| Screen | Purpose |
| --- | --- |
| **Workspace** | Open/close databases, see table count, row estimates and file size, reopen recents, generate the sample database. |
| **SQL Studio** | Tabbed editor with syntax highlighting, schema completion, live validation badge, format, run, cancel, explain, save, export and the offline assistant. |
| **Schema** | ER-style relationship diagram from real foreign keys, plus columns, types, indexes, primary keys and the stored `CREATE` statement. |
| **Data** | Browse one table page by page, apply a validated `WHERE` filter, choose page size, export the page. |
| **Analytics** | pandas profile of a table: types, nulls, distinct counts, ranges, completeness, histograms, top categories, correlations and a PDF report. |
| **History** | Every executed statement with duration, row count and status; reopen, copy, save as a favourite or delete. |
| **Compare** | Schema drift and row-count deltas between two open databases. |
| **Settings** | Row cap, timeout, page size, editor font, completion and assistant toggles, guard summary, data paths. |

### What the important controls do

| Control | Effect |
| --- | --- |
| **Open database…** | Validates the file, opens it read-only, introspects and makes it active. |
| **Load sample database** | Creates (once) a deterministic retail database under the app data folder and opens it. |
| **Run** (`Ctrl+Enter`) | Validates and executes the current statement on a worker thread. |
| **Cancel** | Sets the cooperative cancel event observed by the progress handler. |
| **Explain** | Prepends `EXPLAIN QUERY PLAN` and shows the plan rows — also read-only. |
| **Format** (`Ctrl+Shift+F`) | Re-formats the statement with sqlglot without changing semantics. |
| **Export** | Writes CSV, JSON, XLSX or PDF from the result model, not from the widget. |
| **Ask (offline)** | Rule-based SQL suggestion from a supported question; the SQL is shown for review before insertion. |
| **Save query** | Stores the statement in NEXUS's own metadata database. |

## 5. Inputs, outputs and error states

**Input:** a SQLite file (`.db`, `.sqlite`, `.sqlite3`), SQL text, optional
`WHERE` filters and export destinations.

**Output:** the UI, NEXUS's own history/settings, and export files.

**Rejections you will actually see:**

| Situation | Message/behaviour |
| --- | --- |
| Not a SQLite file | Header check fails before any SQL runs: "not a SQLite database". |
| Corrupt file | `PRAGMA quick_check` reports the problem; the file is not opened. |
| Empty database | Opens normally; the schema tree and workspace show an empty state. |
| Missing table or column | SQLite's own error, shown verbatim in the result area and history. |
| Multi-statement text | Rejected by the validator: one statement per run. |
| Write or DDL statement | Rejected with the statement keyword and the denied operation. |
| Timeout | Progress handler aborts after the configured seconds; the run is marked failed. |
| Row cap reached | Results are truncated with an explicit "limited to N rows" notice. |
| Cancelled | The request is marked cancelled; partial rows are not presented as complete. |

## 6. Internal architecture

```
main.py → src/app.py (CLI, paths, theme, window, benchmark mode)
                │
   ┌────────────┼──────────────┬────────────────┐
 core/       database/      security/        services/
 config      introspection  guard            query_service, analytics, exports,
 models      metadata_store                  comparison, nl_assist, workspace
 logging                                     sample_db, benchmarks
                    │
                   ui/  theme, widgets, views/*, main_window, context
```

- `core` is standard-library data and preferences.
- `database` is the only layer that knows SQLite system tables.
- `security/guard.py` is the **single** place a user database is opened.
- `services` performs execution, analysis and export; none of it imports widgets.
- `ui` never opens a file with `sqlite3`.

`AppContext` (`src/app.py::create_context`) is constructed once and passed to every
view, so all screens share one workspace manager, one query service and one
settings object.

### Frontend ↔ backend communication

```
StudioView ──submit(path, sql, request_id)──► QueryService
                                                │ worker thread
                                                ▼
                                        ReadOnlyDatabase.execute()
                                                │
StudioView ◄── resultReady(result, request_id) ─┘  (queued Qt signal)
```

Each query gets a short-lived worker thread and a request id. Signals carry that
id and the studio ignores results for requests it did not submit, which is why
benchmark and test runs never appear as duplicate history entries. The GUI thread
only builds widget state from the finished result.

## 7. The read-only boundary in detail

`ReadOnlyDatabase.open()` does five things in order:

1. **File validation** (`validate_database_file`): regular file, plausible size,
   `SQLite format 3` header, readable by the current user.
2. **Read-only URI**: `file:/abs/path?mode=ro`, so SQLite itself rejects writes at
   the file layer.
3. **Connection pragmas**: `query_only=ON` and `trusted_schema=OFF`.
4. **Deny-by-default authorizer**: returns `SQLITE_OK` only for `SELECT`, `READ`,
   `FUNCTION`, `RECURSIVE` and `PRAGMA`; `PRAGMA` is allowed only for an allowlist
   of 20 information pragmas (`table_info`, `index_list`, `foreign_key_list`,
   `quick_check`, …). SQLite-level function names that can touch the filesystem or
   load native code (`load_extension`, `readfile`, `writefile`, …) are refused.
   Every denial is recorded with the statement keyword and the offending function,
   which is what the error message and the tests assert.
5. **Limits**: row cap (default 5,000), 64 MiB per result set, progress-handler
   deadline (default 15 s) and a cooperative cancel event checked every 2,000 VM
   instructions.

`validate_sql()` (sqlglot) runs first and produces readable errors — one statement
only, read-only roots only, no write keywords. It is explicitly **not** the safety
boundary; the authorizer and `mode=ro` are. That split is deliberate: parsers have
edge cases, SQLite's own enforcement does not.

## 8. Data processing

### Query lifecycle

1. The editor text is validated on change; the run action is disabled while it is
   invalid.
2. `QueryService.submit()` snapshots the settings (row cap, timeout) and starts the
   worker.
3. The worker opens the guarded connection, executes, fetches `max_rows + 1` rows to
   detect truncation, measures elapsed time and closes the connection in a `with`
   block.
4. The result model carries columns, rows, `truncated`, elapsed and denied
   operations. The grid pages through it; exports write from it.
5. `MetadataStore.add_history()` records the statement, duration, row count and
   status in NEXUS's own SQLite file.

### Introspection

`database/introspection.py` reads `sqlite_master`, then `PRAGMA table_info`,
`index_list`, `index_info` and `foreign_key_list` into `SchemaSnapshot`,
`TableInfo`, `ColumnInfo`, `IndexInfo` and `ForeignKeyInfo`. Those dataclasses are
the shared vocabulary for the tree, the ER diagram, completion, the assistant and
comparison — there is no second schema cache with different semantics.

### Analytics

`services/analytics.py` loads the selected table through pandas (imported lazily),
then computes per-column type, null count, distinct count, numeric range, top
categories and a histogram, plus a correlation matrix for numeric columns. The view
renders compact labels and eight histogram bins with collision suppression so the
axis stays readable at 1280 px. A PDF report is generated on demand.

### Comparison

`services/comparison.py` matches tables and columns by name between two open
databases and reports added/removed tables, type and nullability changes, index
changes and row-count deltas. It does not diff row values; that is a query, not a
schema property.

## 9. Security and privacy

- Read-only enforcement described above; a SHA-256 check in the test suite proves
  the sample database is byte-identical after 256 tests.
- SQL identifiers generated by the UI are quoted with doubled quotes; user filter
  values enter only as validated SQL expressions, never raw concatenation into an
  unchecked statement.
- No network access, no accounts, no telemetry. The assistant is rule-based and
  local.
- Exports and history contain SQL text and data; the UI treats them as confidential.
- Known boundaries: this is application-level protection with no database user
  accounts; cancellation is cooperative; and unpacking an untrusted database file is
  the operating system's job, not NEXUS's.

## 10. Error handling

Everything the user can trigger maps to a typed outcome instead of a traceback:
invalid file, unsupported SQL, denied operation, timeout, cancellation, row-cap
truncation, export failure (path not writable, disk full) and corrupt settings
(recovered to defaults). Failures are written to the rotating log and surfaced in
the result area or as a toast; none are silently swallowed.

## 11. Testing methodology

256 tests at 93.0 % line coverage (4,941 statements); `security/guard.py` at 92.6 %.

- **Security:** 74 adversarial guard cases — DML, DDL, `ATTACH`, transaction
  control, `load_extension`, unsafe pragmas, CTEs with writes, malformed and
  multi-statement text, timeouts and cancellation — plus hash invariance and
  per-statement denial attribution.
- **Services:** real sample database, real pandas, real ReportLab/openpyxl output
  verified by reopening the files.
- **GUI:** offscreen Qt with a real `MainWindow`; assertions on model state and
  widget text rather than pixels.
- **Persistence:** settings re-read from disk, metadata CRUD, workspace lifecycle.

The suite is I/O-heavy (about six minutes under coverage), so it is documented as a
two-pass run with `coverage combine`.

## 12. Performance

Measured in this repository's Linux container, not on Windows:

| Measurement | Result |
| --- | --- |
| Startup → window shown | 0.67 s |
| Working set after startup | 164 MB (baseline 293 MB before lazy imports) |
| Working set after 40 queries | 167 MB |
| Analytics + PDF session | 283 MB (pandas + ReportLab loaded) |
| Guarded query, small table | 0.66–2.9 ms |
| Guard overhead per statement | 0.05–0.39 ms |

Startup and idle memory improved by importing pandas, ReportLab and openpyxl only
when those features are used. The analytics peak is an accepted trade-off and is
documented rather than hidden.

## 13. Limitations

- **Read-only by design.** There is no way to edit data; use a dedicated editor.
- SQLite only — no PostgreSQL, MySQL or SQL Server.
- Windows and macOS execution is pending verification; all numbers are Linux.
- Query cancellation is cooperative and cannot interrupt a statement that never
  yields to the progress handler before the timeout fires.
- Comparison is schema-level, not row-level.
- The offline assistant handles a fixed set of question shapes and says so.

## 14. Future improvements

- A query plan visualiser beyond raw `EXPLAIN QUERY PLAN` rows.
- Row-level diff for the comparison screen.
- Export of the ER diagram as SVG/PNG.
- Optional read-write mode behind an explicit confirmation and a backup copy.
- Attach-free cross-database joins via an in-memory copy.

## 15. A worked example

1. `python main.py --sample` opens the deterministic retail sample database.
2. **Schema**: the ER diagram shows `customers → orders → order_items`, with real
   foreign keys read from the file.
3. **SQL Studio**: type `SELECT c.name, COUNT(o.id) AS orders FROM customers c LEFT
   JOIN orders o ON o.customer_id = c.id GROUP BY c.id ORDER BY orders DESC LIMIT 10`,
   press **Run** (`Ctrl+Enter`). The grid shows ten rows and the elapsed time.
4. Try `DELETE FROM orders` — the run is refused, the error names the statement and
   the denied operation, and the file hash is unchanged.
5. **Data**: pick `products`, page through it, filter `WHERE price > 50`, export the
   page as CSV.
6. **Analytics**: profile `order_items` — nulls, distinct counts, a quantity
   histogram and correlations — then export the PDF.
7. **History**: the two successful statements are listed with real durations; reopen
   one and save the other as a favourite.
