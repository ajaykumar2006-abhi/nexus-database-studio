# Security policy — NEXUS

## Supported versions

| Version | Supported |
| --- | --- |
| 1.1.x | Yes |
| 1.0.x | Security fixes only |

Report vulnerabilities privately to the maintainer in `pyproject.toml`. Do not open
a public issue and do not attach confidential database files. Acknowledgement
within seven days.

## Threat model

NEXUS opens databases that may be untrusted (downloads, application files, backups)
and lets a user run SQL that may be hostile or simply wrong. The primary security
goal is that **opening and querying a database cannot modify it**, and that a query
cannot escape its execution budget. It is not a sandbox for malicious SQLite
extensions and it does not defend against a compromised operating system.

## The read-only boundary

Every user database is opened in exactly one place, `src/security/guard.py`:

1. **File validation** — regular file, minimum size, `SQLite format 3` header,
   `PRAGMA quick_check`, readable by the current user.
2. **URI mode** — `file:/abs/path?mode=ro`; SQLite itself refuses writes.
3. **Connection pragmas** — `query_only=ON`, `trusted_schema=OFF`.
4. **Deny-by-default authorizer** — allows `SELECT`/`READ`, a fixed set of
   read-only pragmas and safe functions; denies `ATTACH`, `DETACH`, DDL, DML,
   `VACUUM`, `REINDEX`, `load_extension`, `writefile`, `readfile` and unsafe
   pragmas. Denials are recorded for audit and error messages.
5. **Limits** — configurable row cap (default 5,000), progress-handler timeout
   (default 15 s) and cooperative cancellation.

Validation via `sqlglot` produces readable errors and is **not** relied on for
safety; the authorizer and the read-only connection are the enforcement points.
Tested adversarially in `tests/test_guard.py`, including a SHA-256 check that the
sample database is byte-identical after the full suite.

## Identifiers and values

Studio-generated SQL quotes identifiers with doubled quotes; user-provided filter
values are only accepted as part of a validated `SELECT` expression, never string
concatenated into a statement without validation. Column and table names shown in
the UI come from introspection, not from user text.

## Local data

NEXUS stores settings, query history, saved queries and logs in the per-user data
directory. History contains SQL text and database paths; it can be cleared from the
History screen. NEXUS makes **no network requests** and has no accounts, telemetry
or cloud dependencies. The offline assistant is rule-based and never sends text
anywhere.

## Exports and reports

Exports are written only to paths chosen by the user. PDF/Excel/CSV files contain
query text and result data; treat them as confidential if the database is.

## Known boundaries

- Application-level protection only; there are no database user accounts.
- Query cancellation is cooperative — a statement that never yields to SQLite's
  progress handler cannot be interrupted until the timeout fires.
- `mode=ro` protects the file, not other files the SQLite library may read through
  a database that embeds absolute paths; SQLite extensions are blocked.
- Windows/macOS execution is pending verification (see
  `WINDOWS_VALIDATION_REPORT.md`).
