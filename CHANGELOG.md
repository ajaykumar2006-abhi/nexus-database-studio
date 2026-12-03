# Changelog

All notable changes to NEXUS are recorded here, following
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and semantic versioning.

## [Unreleased] — production hardening pass (2026-11-30)

### Changed
- **Memory 293 MB → 165 MB.** pandas and ReportLab are imported on demand
  (`services/analytics.py`, `services/exports.py`); the benchmark JSON now records
  `rss_after_start_mb` and `peak_rss_after_full_workload_mb` separately.
- Guard: transactions/savepoints denied, non-read-only `pragma_*` table functions
  refused, 64 MiB byte cap, multi-statement failures converted to guard errors, and
  denial text that names the offending function.
- Histogram labels are compact (`k`/`M`), use eight bins and suppress collisions.
- Settings' guard summary reports the real limits instead of stale widget values.
- Minimum window size 1024 × 640; schema panel scrolls; contrast, focus and
  accessible names unified.

### Added
- `tests/test_guard_security.py` (74 adversarial cases: hash invariance, budgets,
  cancellation, deadlines) and `tests/test_widgets_deep.py` (19 widget cases).
  Suite total 163 → **256 tests**, coverage 90.0% → **93.0%**.

### Fixed
- `ResultModel.sort` raised `TypeError` on mixed float/str columns.
- Status bar clipped the application version text.
- A refused `SELECT load_extension(...)` no longer reports a generic statement type.

## [1.1.0] — 2026-11-30

### Added

- Action-level test suite (`tests/test_view_actions.py`, 14 tests): offline
  assistant dialog (supported and unsupported questions), empty-editor and
  no-database errors, tab lifecycle, save/export in CSV, JSON, Excel and PDF with
  the exported files reopened and validated, assistant-disabled behaviour, history
  copy/save/open/delete/clear, saved-query actions, filtered browsing and paging.
- Shell test suite (`tests/test_ui_shell.py`, 15 tests): menu commands, about and
  guard dialogs, command palette, sample loading, settings application, window
  geometry persistence, recent-file deduplication, listener unsubscribe and
  platform data-directory resolution.
- Guard edge cases (6 tests): directory/tiny/corrupt files, idempotent open/close,
  failing progress callbacks and audit records for refused operations.
- Architecture diagram, user guide, installation guide, testing guide,
  troubleshooting guide, security policy and contributing guide.

### Changed

- Test count 123 → **163**; line coverage 83.1% → **90.0%** (4,760 statements).
- Benchmarks re-measured: cold start **1.65 s** (was 2.46 s), introspection 3.1 ms,
  guarded queries 0.29–1.99 ms, schema preview 0.44 ms.

### Fixed

- **Guard error attribution.** After one refused statement, later refusals were
  reported using the first denial in the audit list (for example a blocked
  `load_extension` was reported as `PRAGMA journal_mode`). Each execution now
  reports only the denials it triggered, and statements refused by SQLite before
  the authorizer is reached are recorded as `blocked by SQLite authorization`.

## [1.0.0] — 2026-11-29

### Added

- Initial release: multi-database workspace, read-only authorizer guard, schema
  explorer and ER diagram, tabbed SQL editor with completion and formatting,
  EXPLAIN plans, paged results with filters, pandas analytics, history and saved
  queries, database comparison, CSV/JSON/Excel/PDF exports, offline assistant,
  123 tests at 83.1%.
