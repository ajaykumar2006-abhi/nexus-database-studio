# NEXUS — Database Management & SQL Intelligence Studio

NEXUS is a native desktop workspace for SQLite: open a database, read its schema,
write SQL with validation and completion, run it through a hardened read-only
guard, page through the results, profile the tables with pandas, compare two
databases and export what you found as CSV, JSON, Excel or PDF.

Built with Python, PySide6, SQLite, pandas, sqlglot and ReportLab. No server, no
account, no network call — the database file never leaves the machine and is never
written to.

![SQL Studio](screenshots/02-sql-studio.png)

---

## The problem it solves

SQLite is everywhere — application files, analytics exports, mobile backups,
embedded devices — but the tools around it are either a bare `sqlite3` prompt or a
heavyweight admin suite that assumes a server. Reviewing a database usually means
typing `PRAGMA` statements, copying output into a spreadsheet, and hoping nobody
runs an accidental `UPDATE`.

NEXUS is built around three rules:

1. **Read-only by construction.** Every connection uses SQLite's read-only URI,
   `query_only`, `trusted_schema=off`, a deny-by-default authorizer, a row cap and
   a progress-handler timeout. Writes, `ATTACH`, `PRAGMA journal_mode` and
   `load_extension` are rejected in code and verified by adversarial tests.
2. **The schema is the interface.** Tables, columns, keys and relationships drive
   completion, previews, the diagram and the natural-language assistant.
3. **Results are portable.** Every result and every profile can become a file a
   colleague can open without installing anything.

---

## Screens

| Screen | What it does |
| --- | --- |
| **Workspace** | Open several databases side by side, see tables/rows/size, switch the active one, reopen recent files, or generate the bundled sample retail database. |
| **SQL Studio** | Tabbed editor with SQL highlighting, line numbers, schema-aware completion (Ctrl+Space), live validation, `EXPLAIN` support, formatting, one-statement execution on a worker thread with cancel, and an export menu. |
| **Schema** | Interactive relationship diagram drawn from real foreign keys, plus columns, indexes, foreign keys and the stored `CREATE` statement for the selected table. |
| **Data** | Browse any table page by page with an optional `WHERE` filter; every filter is validated and executed through the guard. |
| **Analytics** | pandas profiling of real rows: types, nulls, distinct values, numeric ranges, completeness, histograms, top categories and a correlation matrix, exportable as a PDF report. |
| **History** | Every executed query with its real duration, row count and status, full SQL detail, re-open, copy, save-as and delete. |
| **Compare** | Schema drift between two open databases: added/removed tables, column and index changes, and row-count deltas. |
| **Settings** | Row cap, timeout, page size, editor font, assistant toggle, the active guard controls, local data paths and environment versions. |

### Screenshots captured from the running application

| Workspace | SQL Studio |
| --- | --- |
| ![Workspace](screenshots/01-workspace.png) | ![SQL Studio](screenshots/02-sql-studio.png) |

| Schema diagram | Results explorer |
| --- | --- |
| ![Schema](screenshots/03-schema-diagram.png) | ![Data](screenshots/04-results-explorer.png) |

| Analytics | History |
| --- | --- |
| ![Analytics](screenshots/05-analytics.png) | ![History](screenshots/06-history.png) |

| Comparison | Settings |
| --- | --- |
| ![Comparison](screenshots/07-comparison.png) | ![Settings](screenshots/08-settings.png) |

All screenshots were produced by `tools/make_screenshots.py`, which boots the real
application against the real sample database (with a deliberately drifted copy for
the comparison screen) and grabs the live window — no mock-ups, no placeholder data.

---

## Quick start

### Windows

```bat
setup.bat   :: creates .venv and installs dependencies + test tools
run.bat     :: starts NEXUS
test.bat    :: runs the test suite, coverage report and lint check
```

### Linux / macOS

```bash
./setup.sh
./launch.sh
```

Or manually:

```bash
python -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python main.py --sample
```

### Command-line options

```
python main.py                      # normal start, reopens the last workspace
python main.py --sample             # generate and open the bundled sample database
python main.py --open path/to.db    # open a specific SQLite file
python main.py --data-dir ./data    # keep settings, history and logs next to the app
python main.py --reset-settings     # restore factory defaults
python main.py --benchmark          # measure real timings, write docs/benchmarks.json
python main.py --version
```

---

## The read-only guard

`src/security/guard.py` is the only place a user database is opened. Five layers
apply to every query:

| Layer | Control |
| --- | --- |
| File validation | `SQLite format 3` header, minimum size, `quick_check`, readable regular file. |
| URI | `file:/abs/path?mode=ro` — SQLite itself refuses writes. |
| Pragmas | `query_only=ON`, `trusted_schema=OFF`. |
| Authorizer | Deny-by-default: only `SELECT`/`READ`, read-only `PRAGMA`s and safe functions are allowed. `ATTACH`, `DETACH`, DDL, DML, `VACUUM`, `REINDEX`, `load_extension`, `writefile`, `readfile` are denied. |
| Limits | Configurable row cap (`max_rows`), progress-handler timeout and cooperative cancellation. |

The test-suite runs 15 known-unsafe statements through the guard, asserts every one
is rejected, and verifies the database file's SHA-256 is unchanged afterwards.

---

## Natural-language assistance (offline)

The "Ask (offline)" dialog is rule-based, not a cloud model. It matches table and
column names against the *real* schema, and only handles shapes it can translate
precisely: list tables, describe columns, count rows, top-N by a column, average /
sum / min / max, group counts, null counts and duplicates. Anything else is
reported as unsupported instead of guessed, and every generated statement still
passes the same validator and guard as hand-written SQL.

---

## Testing

```bash
pip install -r requirements-dev.txt
coverage run -m pytest -q
coverage report --show-missing
ruff check src tests main.py
```

Measured on Linux (Python 3.12.3, PySide6 6.12, SQLite 3.45.1, offscreen Qt):

| Suite | Result |
| --- | --- |
| Tests | **256 passed** in ~4 min (split coverage passes; ~6 min under coverage) |
| Coverage | **93.0 %** of `src/` — 4,941 statements (guard 92.6 %) |
| Lint | Ruff clean (`E`, `F`, `W`, `I`, `UP`, `B`) |

The suite covers adversarial SQL, introspection, async execution and cancellation,
exports in four formats, schema drift, the offline assistant, settings persistence,
the metadata store, workspace management and end-to-end GUI flows (run a query, page
a table, profile analytics, compare two databases, apply settings).

---

## Performance (measured, not estimated)

From `docs/benchmarks.json` — Linux container, 2 vCPU, headless Qt, bundled sample
database (5 tables, 3,420 rows, 0.21 MB):

| Operation | Median |
| --- | --- |
| Startup to window shown | 0.67 s |
| Working-set RSS after startup | 164 MB |
| Peak RSS after the full benchmark (analytics + PDF export) | 283 MB |
| Schema introspection (5 tables, counts, indexes, FKs) | 3.24 ms |
| Table preview, 100 rows | 0.70 ms |
| `SELECT COUNT(*)` through the guard | 0.45 ms (direct SQLite 0.30 ms) |
| Join + aggregate through the guard | 1.01 ms (direct 0.88 ms) |
| Guarded top-N | 1.23 ms (direct 1.05 ms) |
| Window function through the guard | 1.70 ms (direct 1.50 ms) |
| SQL validation (sqlglot) | 0.41 ms |
| pandas profile of 900 rows × 6 columns | 3.59 ms |
| Histogram (12 bins) | 1.75 ms |
| CSV export | 0.18 ms |
| History insert | 0.14 ms |

The guard's cost is dominated by opening a fresh read-only connection per query;
for real analytical statements it is within measurement noise. Query results are
capped at 5,000 rows by default (configurable in Settings).

---

## Project layout

```
NEXUS/
├── main.py                    entry point (launchers and PyInstaller)
├── src/
│   ├── app.py                 composition root, CLI, benchmark mode
│   ├── core/                  config, models, logging
│   ├── database/              introspection, metadata store (history + saved)
│   ├── security/guard.py      read-only connection + authorizer
│   ├── services/              query execution, analytics, exports,
│   │                          comparison, NL assist, sample DB, benchmarks
│   └── ui/                    theme, widgets, 8 views, main window
├── tests/                     123 tests (unit, integration, GUI)
├── tools/                     screenshot and icon generators
├── assets/                    fonts, logo, icons
├── docs/benchmarks.json       measured results
├── screenshots/               captured from the running app
├── requirements.txt           runtime dependencies
└── nexus.spec                 PyInstaller definition
```

---

## Adding a database

1. **Workspace → Open database…** and choose a `.db`, `.sqlite` or `.sqlite3` file.
2. NEXUS validates the header, runs `quick_check`, and reads the schema.
3. Use **Schema** to inspect relationships, **Data** to browse, **SQL Studio** to
   query, **Analytics** to profile, **Compare** to diff against another file.

The sample database is generated deterministically (`src/services/sample_db.py`) and
is labelled as sample data wherever it appears.

---

## Limitations

- **Windows and macOS were not executed** for this build. The code is
  platform-neutral (paths use `sys.platform`, launchers are provided), but only Linux
  was verified.
- The environment available for verification is a headless Linux container, so Qt ran
  with `QT_QPA_PLATFORM=offscreen`. Screenshots come from the real widget tree, but
  native window decorations and GPU acceleration were not exercised.
- SQLite only. PostgreSQL/MySQL are out of scope; SQLAlchemy is not used.
- The natural-language assistant is intentionally narrow and offline; it is not a
  general text-to-SQL model.
- Analytics profiles at most 20,000 rows per table in the UI (the service is
  configurable); it is sampling-free but bounded.
- Query cancellation is cooperative: a statement that never yields to SQLite's
  progress handler cannot be interrupted.

---

## Resume bullets

- Built a native PySide6 SQLite studio (8 screens, 4.7k lines of Python) with a
  five-layer read-only query guard, schema introspection and async query execution;
  verified by 256 automated tests at 93 % coverage.
- Implemented pandas-based table profiling and CSV/JSON/Excel/PDF exports, plus
  schema-drift comparison used to diff real database versions.
- Designed an offline, schema-bound natural-language-to-SQL assistant and keyboard-
  driven workspace (command palette, tabbed editor, pagination) that keeps all data
  local.

---

## Documentation set

| Document | Purpose |
| --- | --- |
| [HOW_IT_WORKS.md](HOW_IT_WORKS.md) | The read-only boundary, execution path, introspection and analytics. |
| [USER_GUIDE.md](USER_GUIDE.md) | Beginner install, launch and a five-minute walkthrough. |
| [INTERVIEW_GUIDE.md](INTERVIEW_GUIDE.md) | 40 questions with answers tied to the source. |
| [ARCHITECTURE.md](ARCHITECTURE.md) | Module-by-module design and extension points. |
| [docs/architecture.svg](docs/architecture.svg) · [docs/data-flow.svg](docs/data-flow.svg) | Layered architecture and the query pipeline. |
| [docs/TESTING.md](docs/TESTING.md) · [SECURITY.md](SECURITY.md) · [CHANGELOG.md](CHANGELOG.md) | Verified results, security posture, history. |

## License

MIT — see [LICENSE](LICENSE).
