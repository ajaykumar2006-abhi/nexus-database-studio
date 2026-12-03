# Troubleshooting NEXUS

## "Not a SQLite database" or "malformed"

NEXUS checks the file header and runs `PRAGMA quick_check` before opening. This
message means the file is not SQLite, is encrypted, is truncated or is corrupt.
Verify it with `sqlite3 file.db "PRAGMA quick_check;"` outside NEXUS. Encrypted
databases are not supported.

## "Database is locked"

Another process holds a write lock. NEXUS opens `mode=ro`, so it waits up to five
seconds for the lock to clear. Close the other application (or its transaction) and
retry. Read-only queries do not create locks themselves.

## A query is blocked

The guard only runs a single read-only statement. `DELETE`, `UPDATE`, `CREATE`,
`ATTACH`, `VACUUM`, unsafe pragmas and `load_extension` are refused by SQLite's
authorizer, not by a keyword filter. Review the message: it names the operation
that was denied. Multiple statements separated by semicolons are rejected.

## A query runs too long

Execution is bounded by **Settings → Query timeout** (default 15 s) and the row cap
(default 5,000). Use **Cancel** for cooperative cancellation; a statement that never
yields to SQLite's progress handler stops at the timeout instead. Lower the row cap
for very wide results.

## Results are truncated

The grid stops at the configured row cap and shows a truncation notice. Increase the
cap in Settings if the machine has memory to spare, or add `LIMIT`/aggregation to the
query. Paging in the Data screen uses the page size, not the row cap.

## Export fails

- Choose a writable folder; a file open in Excel cannot be replaced on Windows.
- PDF requires ReportLab, Excel requires openpyxl — both ship in requirements.
- The error dialog names the reason; the log in the data folder has the traceback.

## The window does not start (Linux)

Install the Qt/X11 runtime (`libegl1 libgl1 libxkbcommon-x11-0 libxcb-cursor0`) or
use `QT_QPA_PLATFORM=offscreen` for tests. On macOS, reinstall PySide6 inside the
virtual environment if the Cocoa plugin is missing.

## Reset NEXUS

```bash
python main.py --reset-settings
```

This resets preferences only. Delete the metadata database in the data folder to
clear history and saved queries; user databases are never touched.

## Report a bug

Include OS, Python, PySide6 and SQLite versions, the exact SQL (redact data), the
error text and the log excerpt. Do not send confidential databases or exports.
