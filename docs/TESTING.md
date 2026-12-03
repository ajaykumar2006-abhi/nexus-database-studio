# Testing NEXUS

## Commands

```bash
pip install -r requirements-dev.txt
QT_QPA_PLATFORM=offscreen coverage run -m pytest -q
coverage report --show-missing
ruff check src tests main.py
```

The UI-heavy suite is slow (real queries, PDF exports and a window per GUI test).
If a single command exceeds your terminal timeout, run the suite in batches with
`coverage run --append` and report once at the end.

## Measured result (2026-11-30)

| Metric | Result |
| --- | --- |
| Tests | **256 passed**, 0 failed, 0 skipped |
| Line coverage | **93.0%** of `src/` (4,941 statements, 346 missed) |
| Lint | Ruff clean under `E,F,W,I,UP,B` |
| Critical modules | metadata store 100%, exports 97.8%, models 98.4%, comparison 93.1%, guard **92.6%** |

Coverage excludes `src/app.py` (bootstrap/benchmark) and `src/services/benchmarks.py`.

## Security testing

`tests/test_guard.py` is the most important suite. It asserts that

- 15 known-unsafe statements (`DELETE`, `UPDATE`, `ATTACH`, `VACUUM`, unsafe
  pragmas, `load_extension`, …) are rejected;
- the sample database's SHA-256 is unchanged after all guard tests;
- unsafe statements are recorded in the audit list with the correct reason;
- directory, tiny, text and corrupt database files are refused;
- the row cap truncates, the timeout interrupts and cancellation raises
  `QueryCancelledError`;
- `open()` is idempotent, `close()` is safe to call twice, and errors in a
  user-supplied progress callback cannot break a query.

`tests/test_platform_paths.py` verifies Windows, macOS and Linux data-directory
resolution without executing on those platforms.

## What else is covered

| Area | File |
| --- | --- |
| Schema reading, table previews, row counts | `test_introspection.py` |
| Query validation, execution, cancellation, formatting | `test_query_service.py` |
| CSV/JSON/Excel/PDF files reopened and inspected | `test_exports.py` |
| pandas profiling, histograms, correlations, PDF report | `test_analytics.py` |
| Schema drift and row-count comparison | `test_comparison.py` |
| Offline assistant rules and refusals | `test_nl_assist.py` |
| Settings, metadata CRUD, workspace lifecycle | `test_persistence.py` |
| Full window: every screen, query run, paging, compare, settings | `test_gui.py` |
| Dialogs, exports, history actions, menu commands, shell | `test_view_actions.py`, `test_ui_shell.py` |

## Test design rules

- Assert real output: query rows, stored history entries, PNG/PDF/XLSX bytes.
- Never whitelist a write to make a test pass. If a statement should be blocked,
  the test asserts the refusal.
- GUI tests always run offscreen, use an isolated data directory and a freshly
  generated sample database.
- Timing assertions use medians with generous bounds; the benchmark script, not the
  unit suite, owns performance numbers.

## Screenshots and benchmarks

`tools/make_screenshots.py` drives the real window against the sample database and
a deliberately drifted copy for the comparison screen. `python main.py --benchmark`
measures startup, introspection, guarded queries (with direct-SQLite comparison),
profiling, exports and history writes, writing `docs/benchmarks.json`.
