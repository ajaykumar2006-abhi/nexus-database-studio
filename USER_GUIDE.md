# NEXUS — user guide

A hands-on manual for installing NEXUS and using every screen. No database
administration experience is needed; if you can write a `SELECT`, you can use it.

- **Time to first query:** about four minutes.
- **Offline:** yes. NEXUS never makes a network request.
- **Your databases are never modified.** Everything is opened read-only.

---

## 1. What you need

| Requirement | Detail |
| --- | --- |
| Python | 3.11, 3.12 or 3.13 (3.12 recommended). Windows: tick **Add python.exe to PATH** during installation. |
| Disk | ~450 MB for the environment (pandas and PySide6 are the large parts). |
| Display | 1280×720 minimum; 1366×768 or larger recommended. |
| A database | Any SQLite file, or use the built-in sample (no file needed). |

Check Python:

```powershell
py --version
```

## 2. Get the files

Unzip `NEXUS_Final_Release.zip` to a folder you own, for example
`C:\Users\<you>\Projects\nexus-database-studio`.

## 3. Install (Windows 11, PowerShell)

```powershell
cd "$HOME\Projects\nexus-database-studio"
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

If you prefer an activated shell:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\.venv\Scripts\Activate.ps1
```

Or run **`setup.bat`** once, then **`run.bat`**; **`test.bat`** runs the test suite,
coverage report and lint check.

### macOS / Linux

```bash
cd nexus-database-studio
./setup.sh
./launch.sh --sample
```

## 4. Launch

```powershell
cd "$HOME\Projects\nexus-database-studio"
.\.venv\Scripts\python.exe main.py --sample
```

| Flag | Purpose |
| --- | --- |
| `--sample` | Create (once) and open the bundled retail sample database. |
| `--open .\data\app.db` | Open a specific SQLite file at startup. |
| `--data-dir .\demo-data` | Use an isolated profile (settings, history, sample). |
| `--reset-settings` | Restore defaults, then start. |
| `--version` | Print the version and exit. |
| `--benchmark` | Measure startup and query timings, write `docs\benchmarks.json`, exit. |

## 5. Five-minute demonstration

1. **Start** with `--sample`. The **Workspace** screen shows the sample database
   card with its table count and size.
2. Open **SQL Studio** and type:
   ```sql
   SELECT name, email FROM customers ORDER BY name LIMIT 20;
   ```
   Press **`Ctrl+Enter`**. Twenty rows appear, with the real execution time in the
   status area.
3. Prove the safety boundary: replace the statement with
   ```sql
   DELETE FROM customers;
   ```
   The run control refuses it and the error names the denied operation. The
   database file is unchanged.
4. Open **Schema**. The ER diagram draws the real foreign keys; click a table to see
   columns, indexes and its `CREATE` statement.
5. Open **Data**, choose `products`, set the filter to `price > 50`, and page
   through the result. Export the page as CSV.
6. Open **Analytics**, profile `order_items`, and read the null counts, distinct
   counts and the quantity histogram. Export the PDF.
7. Open **History**: both statements are listed with durations and row counts.
   Reopen the first one, then **Save query** to keep it.
8. Open **Settings** and read the guard summary: read-only URI, `query_only`,
   `trusted_schema=off`, deny-by-default authorizer, row cap and timeout.

## 6. Screen-by-screen reference

### Workspace

Cards for every open database: path, size, table count, row estimate and when it was
opened. Buttons: **Open database…**, **Load sample database**, **Close**, and the
recent-files list. Clicking a card makes that database active for every other
screen.

### SQL Studio

- Tabbed editor with SQL syntax highlighting and schema-aware completion
  (`Ctrl+Space`).
- A validation chip updates as you type: green for a single read-only statement,
  red with the reason otherwise (write keyword, multiple statements, unparsable).
- **Format** re-prints the statement with sqlglot; **Explain** shows the query plan;
  **Run** executes; **Cancel** stops a long statement.
- Results: sortable grid, cell copy, row count, elapsed time and a truncation
  notice when the row cap is hit.
- **Export** offers CSV, JSON, Excel and PDF.
- **Ask (offline)** turns a supported question into SQL, shows it for review, and
  only inserts it if you accept.

### Schema

Left: the table list. Right: the selected table's columns (name, type, not-null,
default, primary key), indexes, foreign keys and the stored `CREATE` statement.
The **Diagram** tab lays out tables and their foreign-key edges.

### Data

Table selector, `WHERE` filter box, page size, previous/next navigation and export.
The filter is validated before it is applied; an invalid expression is reported, not
executed.

### Analytics

Choose a table, then read per-column type, non-null count, null count, distinct
count, numeric range or top categories, plus a histogram and a correlation matrix
for numeric columns. **Export PDF** writes the profile.

### History

Two tabs: **Executed** (statement, database, time, duration, rows, status) and
**Saved**. Actions: reopen in the studio, copy, save, delete. History is NEXUS's own
data and can be cleared here.

### Compare

Pick two open databases. The screen reports tables added/removed, column type and
nullability changes, index changes and row-count deltas. It is schema-level; row
values are not diffed.

### Settings

| Setting | Default | Meaning |
| --- | --- | --- |
| Row cap | 5,000 | Maximum rows returned per query; results are marked truncated. |
| Query timeout | 15 s | Progress-handler deadline; the statement is aborted. |
| Page size | 100 | Rows per page in the Data screen. |
| Editor font size | 13 | SQL editor text size. |
| Autocomplete | on | Schema-aware completion in the editor. |
| Offline assistant | on | Show the Ask (offline) control. |
| Confirm overwrite | on | Ask before replacing an existing export file. |

The guard summary panel lists exactly what is enforced, and the data paths are
shown so you can find your history and logs.

## 7. Limits and what happens when you hit them

- **Row cap** — you get the first N rows and a visible "limited to N rows" notice.
  Raise the cap in Settings if you genuinely need more; the byte cap (64 MiB per
  result set) still applies.
- **Timeout** — the query is aborted and recorded as failed. Cancel is cooperative:
  a statement that never yields to SQLite's progress handler finishes when the
  deadline fires.
- **Large exports** — export writes what the result model holds, so raise the row
  cap before exporting a big table, or page through it.

## 8. Where your data lives

| OS | Folder |
| --- | --- |
| Windows | `%LOCALAPPDATA%\NexusStudio` |
| macOS | `~/Library/Application Support/NexusStudio` |
| Linux | `~/.local/share/nexus-studio` |

Contents: `settings.json`, `nexus.db` (history and saved queries), `logs\`,
`samples\` and exported files you created. Override with `--data-dir` or
`NEXUS_DATA_DIR`. Your own database files are never copied or modified.

## 9. Keyboard reference

| Shortcut | Action |
| --- | --- |
| `Ctrl+K` | Command palette |
| `Ctrl+Enter` | Run statement |
| `Ctrl+T` / `Ctrl+W` | New / close editor tab |
| `Ctrl+Space` | Schema completion |
| `Ctrl+Shift+F` | Format SQL |
| `Ctrl+S` | Save query |
| `Ctrl+1` … `Ctrl+8` | Switch screen |

## 10. Troubleshooting

| Symptom | Cause and fix |
| --- | --- |
| "Not a SQLite database" | The file has no SQLite header. Check the extension and the source. |
| "Database is locked" | Another process has an exclusive lock. Close it and retry; NEXUS itself only reads. |
| Query blocked with "not allowed" | You wrote a write/DDL statement or an unsafe pragma. NEXUS is read-only by design. |
| "Only one statement at a time" | Remove the second statement or run them separately. |
| Query times out | Raise the timeout in Settings or add a `WHERE`/`LIMIT` to narrow it. |
| Results look short | The row cap truncated them; the notice in the result header says so. |
| Analytics is slow on first use | pandas loads on demand the first time; subsequent profiles are fast. |
| Excel export fails | `openpyxl` must be installed (`pip install -r requirements.txt`) and the target file must not be open in Excel. |
| `ModuleNotFoundError: PySide6` | You are running a different interpreter. Use `.\.venv\Scripts\python.exe`. |
| Fonts look wrong | The bundled fonts failed to load; Qt substituted a system font. Reinstall the app folder intact. |

## 11. Closing safely

Close the window or press `Ctrl+Q`. NEXUS closes every guarded connection (each was
opened in a `with` block), writes window geometry and splitter sizes, and stops the
query worker. There is nothing to flush to your databases because nothing was
written to them.

## 12. Uninstalling

Delete the app folder and the per-user data folder from section 8. No registry
entries, services or system-wide changes are made.
