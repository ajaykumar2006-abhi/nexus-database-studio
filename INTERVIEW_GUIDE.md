# NEXUS — technical interview guide

Everything here maps to code in this repository: `src/security/guard.py`,
`src/services/query_service.py`, `src/database/introspection.py`, the views under
`src/ui/views/`, and the 256-test suite. Numbers come from the measured runs in
`docs/TESTING.md`, `docs/benchmarks.json` and the security audit.

---

## Project brief

**Problem statement.** Opening an unfamiliar SQLite file is a small task with a
large failure mode: one mistyped statement can modify or drop data, pasted scripts
can contain several statements, and most graphical tools either need a server, cost
money, or quietly allow writes. There is also no safe, offline way to see what is
inside a database, run real SQL against it, and keep a record of what was run.

**Objectives.**

- Make read-only access structural, not a matter of user discipline.
- Show schema, columns, indexes, foreign keys and row counts without guessing.
- Run real SQL with validation, row, byte and time limits and paged results.
- Profile columns and compare two schemas without modifying either file.
- Keep local query history and saved queries, and export results and profiles.
- Work offline with no server, account, telemetry or paid service.

**Technologies and libraries.**

| Layer | Choice | Why |
| --- | --- | --- |
| Language | Python 3.11+ | Typing, dataclasses, bundled SQLite. |
| UI | PySide6 / Qt 6 | Multi-panel layout, model-backed tables, offscreen tests. |
| SQL parsing | sqlglot | Dialect-aware AST for validation and formatting. |
| Analysis | pandas (lazy) | Column profiles, histograms and correlations. |
| Exports | openpyxl, ReportLab (lazy) | Excel and vector PDF output. |
| Metadata | SQLite (stdlib) | History and saved queries in a separate file. |
| Tests | pytest, pytest-qt, coverage.py | Unit, security and GUI coverage. |

**System architecture.** Five layers, dependencies pointing downward from the UI:

- `core/` — settings, models and logging.
- `database/` — `introspection.py` (schema reads, previews, overview) and
  `metadata_store.py` (NEXUS's own history and saved queries).
- `security/` — `guard.py`, the only module that opens a user database.
- `services/` — query service, analytics, comparison, natural-language assist,
  exports, workspace and benchmarks.
- `ui/` — `MainWindow`, eight views, the SQL editor, schema tree and results grid.

`ui/context.py` builds one `AppContext` in `src/app.py`; every view receives it, so
no view constructs its own service, and opening a database anywhere updates every
screen through `WorkspaceManager` signals.

**Frontend and backend.** The frontend is the Qt window: a schema tree on the left,
a tabbed workspace (Studio, Results, Analytics, Comparison, History, Settings) and a
status bar. The backend is the guard, introspection, the threaded query service, the
pandas analytics service and the export writers. The UI never imports `sqlite3` for
user data and never builds a connection itself.

**End-to-end workflow.**

1. The user opens a `.db` file; `validate_database_file()` checks the path and the
   SQLite header and rejects anything that is not a database.
2. `open_read_only()` opens it through a `file:...?mode=ro` URI with
   `PRAGMA query_only=ON`, so writes fail at the SQLite level as well as in the
   statement allowlist.
3. `read_schema()` fills the tree with tables, columns, indexes and foreign keys.
4. The editor validates SQL with sqlglot as it is typed; execution runs on a worker
   thread through `run_guarded()`.
5. Results stream back into a paged grid and are recorded in `query_history`.
6. Analytics profiles a table with pandas; comparison diffs two schema snapshots;
   exports write CSV, Excel or PDF from the same result object.

**Core functions and algorithms.**

- `validate_database_file()` — path and header validation before anything opens.
- `open_read_only()` / `ReadOnlyDatabase` — read-only URI, allowlisted statement
  types, `max_rows`, `max_bytes` and a progress-handler deadline.
- `validate_sql()` and `format_sql()` — sqlglot AST checks for statement type and
  multiple statements, then formatting from the same tree.
- `read_schema()` — `sqlite_master` plus `PRAGMA table_info`, `index_list` and
  `foreign_key_list`, with quoted identifiers.
- `compare_schemas()` — set difference over tables and columns to produce a
  structured `SchemaDiff`.
- `AnalyticsService` — pandas profiling: null counts, distinct counts, ranges,
  histograms and correlations, with column type classification.
- Results are paged with `LIMIT`/`OFFSET`; exports reuse the same `QueryResult`.

**Database structure.** NEXUS touches two kinds of database. The user's file is
opened read-only and never migrated. NEXUS's own metadata file has two tables:
`query_history` (`id`, `ts`, `database`, `sql`, `duration_ms`, `row_count`, `status`,
`error`, indexed on `ts DESC`) and `saved_queries` (`id`, `name`, `database`, `sql`,
`created_at`, `updated_at`). The bundled sample database has five related tables —
`customers`, `products`, `orders`, `order_items`, `employees` — with foreign keys
and indexes, clearly labelled as sample data.

**Important source files.**

| File | Responsibility |
| --- | --- |
| `src/security/guard.py` | The only path to a user database; read-only, allowlist, limits. |
| `src/database/introspection.py` | Schema, table previews and database overview. |
| `src/services/query_service.py` | Validation, formatting and threaded execution. |
| `src/services/analytics.py` | pandas column profiling. |
| `src/services/comparison.py` | Schema diff between two databases. |
| `src/services/exports.py` | CSV, Excel, JSON and PDF writers. |
| `src/ui/main_window.py` | Navigation, workspace state and shutdown. |
| `tests/test_guard_security.py` | Adversarial read-only proof. |

---

## 1. The 30-second introduction

> NEXUS is a Python desktop SQLite studio built on PySide6. You open a database,
> inspect its schema and relationships, write SQL, browse and profile tables, and
> export results — while the tool guarantees it cannot modify your database. The
> guarantee is enforced twice: the file is opened with SQLite's `mode=ro`, and a
> deny-by-default authorizer rejects anything that is not a read. It is 256 tests at
> 93 % coverage, including 74 adversarial security cases that verify the database is
> byte-identical afterwards.

## 2. The one-minute explanation

> The problem: SQLite files are everywhere, but opening an unfamiliar one in a
> general SQL tool is risky because that tool will happily run `DROP TABLE` if you
> paste it. NEXUS makes inspection the safe path.
>
> The architecture has four layers with one rule: **only one module may open a user
> database** — `security/guard.py`. Everything else goes through it. Two layers of
> defence: `sqlglot` validation produces readable errors before execution, and SQLite
> itself enforces read-only through `mode=ro`, `query_only`, `trusted_schema=off` and
> an authorizer that only allows SELECT/READ/FUNCTION/RECURSIVE and an allowlist of
> information pragmas. Validation is deliberately *not* trusted for safety.
>
> Execution runs on a short-lived worker thread per query with a request id, so the
> editor stays responsive, cancellation is possible, and results cannot be attributed
> to the wrong tab. Limits — 5,000 rows, 64 MiB, 15 seconds — prevent a query from
> exhausting the machine. Schema introspection feeds one shared set of dataclasses
> used by the tree, ER diagram, completion, assistant and comparison, so there is no
> second source of truth.

## 3. The three-minute technical explanation

> **Opening a file.** `validate_database_file()` checks it is a regular file, has a
> plausible size, begins with `SQLite format 3\0`, is readable, and passes
> `PRAGMA quick_check`. Then `ReadOnlyDatabase` opens
> `file:/abs/path?mode=ro`, sets `query_only=ON` and `trusted_schema=OFF`, and
> installs the authorizer.
>
> **The authorizer.** SQLite calls it with an action code, arguments and the
> database name. The allowlist is five codes — SELECT, READ, FUNCTION, RECURSIVE,
> PRAGMA. PRAGMA is further restricted to twenty information pragmas such as
> `table_info`, `index_list` and `foreign_key_list`; anything else, including
> `journal_mode` or `writable_schema`, is refused. Function names that can reach the
> filesystem or native code — `load_extension`, `readfile`, `writefile` — are refused
> with the function name recorded, which is the behaviour the UI reports.
>
> **Execution.** `QueryService.submit()` takes a snapshot of the current limits and
> starts a daemon thread. The worker opens its own guarded connection inside a
> `with` block, fetches `max_rows + 1` rows so truncation is detectable, measures
> elapsed time, and closes. `resultReady(result, request_id)` goes back to the GUI
> thread; the studio ignores ids it did not submit. Cancellation is a
> `threading.Event` polled by the progress handler every 2,000 VM instructions, and
> the handler also enforces the deadline.
>
> **Introspection.** `sqlite_master` plus `PRAGMA table_info/index_list/
> foreign_key_list` produce `SchemaSnapshot`, `TableInfo`, `ColumnInfo`,
> `IndexInfo` and `ForeignKeyInfo`. Those objects feed the schema tree, the ER
> diagram, editor completion, the rule-based assistant, and database comparison.
>
> **Analytics and exports.** pandas is imported inside the analytics function and
> ReportLab/openpyxl inside the export functions. That laziness is why startup memory
> is 165 MB instead of 293 MB; the trade-off is a ~283 MB peak while pandas is
> loaded, which is documented rather than hidden. Exports write from the result
> model, so what you export is what the query returned.

## 4. Five-minute live demonstration script

1. **(30 s) Start.** `python main.py --sample`. "Workspace screen, sample database
   with real table counts. NEXUS's own history lives in a separate SQLite file; your
   database is opened read-only."
2. **(40 s) Query.** SQL Studio, `SELECT name, email FROM customers LIMIT 20`,
   `Ctrl+Enter`. "Real execution time, request-id-scoped result, and the statement is
   recorded in history."
3. **(60 s) Refuse a write.** `DELETE FROM customers;` → blocked. "Two layers: sqlglot
   rejects it, and if that were bypassed, `mode=ro` plus the authorizer would. The
   suite asserts the file hash is unchanged."
4. **(40 s) Schema.** "ER diagram from real foreign keys; columns, indexes and the
   stored CREATE statement. Completion in the editor reads the same models."
5. **(50 s) Limits and cancellation.** Run a deliberately expensive query over a
   cross join and press Cancel. "Cooperative cancel through the progress handler,
   with a hard deadline behind it."
6. **(50 s) Analytics.** Profile `order_items`. "pandas, imported lazily: nulls,
   distinct counts, histogram, correlations — then a PDF export."
7. **(30 s) Quality.** "256 tests, 93 % coverage, guard module at 92.6 %, 74
   adversarial security cases, Ruff clean."

## 5. Questions and answers

### Project and problem

**1. What is NEXUS?**
A read-only SQLite management and SQL studio: schema exploration, guarded query
execution, data browsing, profiling, comparison, history and exports.

**2. What problem does it solve?**
Inspecting an unfamiliar SQLite file safely, and answering questions about it with
real SQL rather than a proprietary query builder. Existing tools either need a
server, cost money, or risk modifying the file.

**3. Who is it for?**
Developers debugging local app state, analysts checking an extract, students
learning SQL, support engineers reading a customer's database dump.

**4. Why read-only?**
The primary risk in opening a stranger's database is accidental modification
(typos, pasted scripts, `ON CONFLICT` semantics). Read-only makes the dangerous case
impossible instead of merely discouraged. Editing is a separate product decision.

**5. What is the single most important design rule?**
Only `security/guard.py` opens a user database. Every query path — UI, tests,
benchmarks, exports — goes through that boundary, which is what makes the security
tests meaningful.

### Technology

**6. Why sqlglot?**
It parses a wide SQL dialect into an AST, so validation can say "this is a DELETE"
or "this is two statements" with a precise message, and the formatter works from the
AST. It is advisory only; enforcement is SQLite's.

**7. Why PySide6?**
Native widgets, resizable multi-panel layouts, a real table view with paging and
sorting, and an offscreen platform that makes GUI testing possible in CI.

**8. Why pandas?**
Profiling is inherently columnar: null counts, distinct counts, ranges, histograms
and correlations are one-liners on a DataFrame. Writing them by hand would be more
code and slower.

**9. Why is pandas imported lazily?**
It costs about 121 MB of resident memory just to import. Most sessions are SQL-only,
so the import is deferred until the analytics screen is used.

**10. Why openpyxl and ReportLab for exports?**
Excel is what people ask for; ReportLab produces a vector PDF with no system
dependency. Both are imported only inside the export path.

**11. Why SQLite for NEXUS's own metadata?**
The tool manages SQLite, so using it for history keeps the dependency surface at
zero and gives atomic writes, indexes and WAL for free.

### Architecture

**12. Describe the layers.**
`core` (config, models, logging) → `database` (introspection, metadata) →
`security` (the guard) → `services` (query, analytics, exports, comparison,
assistant, workspace) → `ui`. Dependencies point downward; the UI never imports
`sqlite3`.

**13. What is `AppContext` and why does it exist?**
A single object built in `src/app.py` holding settings, paths, workspace manager,
metadata store and query service. Every view receives it, so opening a database on
one screen is visible everywhere through `WorkspaceManager` signals, and no view
constructs its own service.

**14. How does the UI avoid blocking?**
Queries run on a worker thread and return through queued signals; introspection and
exports run off the GUI thread or are short enough not to matter; the editor's
validation is synchronous but cheap.

**15. Why one connection per query instead of a pool?**
A query is short-lived and the file is read-only, so opening a connection is cheap
and closing it in a `with` block guarantees no leaked handle or stale schema. Pools
matter for high concurrency; a desktop studio has one active statement per tab.

**16. How would you add a database engine other than SQLite?**
`database/introspection.py` and `security/guard.py` are the only engine-aware
modules. A driver interface would sit behind them; the views, models and export
layer would not change.

### Python and OOP

**17. How do you model schema metadata?**
Frozen-ish dataclasses (`SchemaSnapshot`, `TableInfo`, `ColumnInfo`, `IndexInfo`,
`ForeignKeyInfo`) with explicit fields and helper methods such as primary-key
detection. They are the single shared vocabulary across five features.

**18. How are settings managed?**
`SettingsManager` keeps a dict, validates and clamps every numeric value on load,
writes atomically through a temporary file plus replace, and notifies listeners.
Corrupt JSON falls back to defaults.

**19. What typing style is used?**
`from __future__ import annotations`, `list[str]`/`dict[str, Any]`, `Path` for
filesystem values, and explicit return types on service boundaries. Ruff enforces
unused imports and import order.

**20. How is the SQL editor implemented?**
A `QPlainTextEdit` subclass with a `QSyntaxHighlighter` for keywords, strings,
numbers and comments, plus schema-aware completion driven by the current
`SchemaSnapshot`.

**21. How do you generate the ER diagram?**
The diagram is computed from real `ForeignKeyInfo` edges, laid out in deterministic
columns, and painted directly with QPainter — no layout engine dependency.

### Security

**22. Walk me through the defence layers.**
File validation → `mode=ro` URI → `query_only`/`trusted_schema=off` → deny-by-default
authorizer → row/byte/time limits → cooperative cancel. Validation is a usability
layer in front, not a security layer.

**23. Why not rely on parsing alone?**
Parsers have dialect gaps and edge cases; SQLite's C-level authorizer sees the
actual operation, including ones a parser might normalise away. Defence in depth:
either layer alone would be a single point of failure.

**24. How do you prove the database is unchanged?**
The suite computes a SHA-256 of the sample database before and after running all
adversarial statements and asserts equality. That is a stronger claim than "the
statement returned an error".

**25. What about `ATTACH`, `PRAGMA` and extension loading?**
All denied. `ATTACH`/`DETACH` are not in the action allowlist; `PRAGMA` is limited
to twenty information-only names; `load_extension` and the file-reading/writing
functions are refused by name and recorded.

**26. What about CTEs that write, or multi-statement strings?**
`WITH … DELETE` is refused by the authorizer because the underlying action is a
write; multi-statement text is rejected by validation because Python's `execute()`
would raise `ProgrammingError` anyway — the validator turns that into a clear
message.

**27. What are the residual risks?**
Application-level protection without database accounts; cooperative cancellation; a
maliciously crafted database file is still parsed by SQLite itself, so opening
untrusted files is an OS-level trust decision; and exports contain confidential data.

### Testing

**28. How is the guard tested?**
74 parametrized adversarial cases covering DML, DDL, transaction control, `ATTACH`,
extension loading, unsafe pragmas, CTEs, malformed text and multi-statement input,
plus timeout, cancellation and denial attribution, plus the hash invariance check.

**29. How are exports tested?**
They are written to `tmp_path` and reopened: CSV parsed, JSON loaded, XLSX read with
openpyxl, PDF checked for its header and page count. A success return value is never
trusted on its own.

**30. How is the GUI tested?**
Offscreen Qt with a real `MainWindow`: open the sample database, run a query, check
the grid's model, switch screens, trigger a blocked statement and assert the error
text. Assertions target model state, not pixels.

**31. Why does the suite take six minutes?**
It executes real queries, real pandas profiles, real PDF and Excel generation across
256 tests. That is the cost of testing integration instead of mocking it; the run is
documented as a two-pass coverage run.

### Performance

**32. Where did the memory improvement come from?**
Deferring pandas, ReportLab and openpyxl imports: 293 MB → 165 MB after startup. The
trade-off is the analytics peak of ~283 MB while pandas is loaded.

**33. How do you measure query performance?**
`python main.py --benchmark` runs real guarded queries against the sample database
and records elapsed time and guard overhead; small queries measure 0.66–2.9 ms with
0.05–0.39 ms of guard overhead.

**34. How is the result grid kept fast with thousands of rows?**
A `QAbstractTableModel` over the result's row list, with paging in the Data screen
and view-level sorting, so the widget never builds one item per cell.

**35. What prevents a runaway query from freezing the app?**
Worker thread, row cap, 64 MiB byte cap, progress-handler deadline, cancel event.

### Challenges and decisions

**36. Hardest bug you fixed here?**
Sorting a result column containing mixed types raised a comparison error in the
table model. The fix normalises `None` and mixed types into a sort key with a type
rank, and a regression test covers it.

**37. A design decision you would defend under pressure?**
Separating validation from enforcement, and documenting that validation is not the
security boundary. It is honest, testable, and it means a parser bug is not a
vulnerability.

**38. Something you would change?**
The analytics peak. A streaming/chunked profiling path would cut it, at the cost of
losing convenient DataFrame operations; the current trade-off is documented.

### Limitations and future

**39. What can NEXUS not do?**
Edit data, connect to non-SQLite engines, diff rows (schema only), or guarantee
interruption of a statement that never yields to the progress handler. Windows and
macOS execution is pending verification.

**40. What would you build next?**
Row-level data diff, ER diagram export, a plan visualiser, and an optional
read-write mode behind an explicit confirmation with an automatic backup.

## 6. Likely follow-up questions

- "Show me where a database is opened." → `security/guard.py::ReadOnlyDatabase.open`.
- "What happens if the authorizer throws?" → It returns `SQLITE_DENY`; the exception
  path is covered by tests and surfaces as an `UnsafeQueryError`.
- "How do you know which statements were denied?" → `denied_operations` records the
  statement keyword and, for function refusals, the function name.
- "Why is there both `mode=ro` and `query_only`?" → `mode=ro` is enforced by the
  file layer, `query_only` by the connection; together they close different gaps
  (for example a connection that reopens the file).
- "What is the actual row/byte/time budget?" → 5,000 rows, 64 MiB, 15 seconds,
  all configurable.
- "How would you test a hostile database file?" → Fuzz the file and run
  introspection in a subprocess with resource limits; today only the SQL surface is
  adversarial-tested.

## 7. Files to read before the interview

| File | Why it matters |
| --- | --- |
| `src/security/guard.py` | The whole security boundary: validation, URI, pragmas, authorizer, limits. |
| `src/services/query_service.py` | Threading, request ids, cancellation, limit snapshotting. |
| `src/database/introspection.py` | How schema metadata is read and normalised. |
| `src/services/exports.py` | CSV/JSON/XLSX/PDF writing from the result model. |
| `src/services/analytics.py` | pandas profiling and the compact-label logic. |
| `src/services/nl_assist.py` | The rule-based, offline SQL assistant. |
| `src/ui/views/studio.py` | Editor, validation chip, run/cancel, result wiring. |
| `tests/test_guard_security.py` | 74 adversarial cases — read this before any security question. |
| `docs/benchmarks.json` | Exact measured timings and memory. |
