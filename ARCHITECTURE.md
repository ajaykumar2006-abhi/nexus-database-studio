# NEXUS architecture

This document explains how NEXUS is put together, where the security boundary sits,
and how the UI stays responsive while the database is being queried.

## Layers

```
main.py → src/app.py (composition root, CLI, benchmark mode)
                    │
      ┌─────────────┼───────────────┬──────────────────┐
      │             │               │                  │
   core/        database/       security/          services/
   config       introspection   guard              query_service
   models       metadata_store                     analytics, exports
   logging                                         comparison, nl_assist
                                                   workspace, sample_db
                                                   benchmarks
                    │
                   ui/
                   theme, widgets, views/*, main_window, context
```

| Layer | Responsibility | May import |
| --- | --- | --- |
| `core` | Data structures, settings persistence, logging | stdlib |
| `database` | Schema reading, NEXUS's own metadata SQLite | `core`, `security` |
| `security` | The single read-only connection factory and authorizer | stdlib |
| `services` | Query execution, analytics, exports, comparison, NL assistance, workspace state | everything below |
| `ui` | Widgets, screens, navigation, commands | all of the above |

`ui` never opens a SQLite file itself. `services` never renders. That is what makes
the security tests meaningful: they exercise the same code path the UI uses.

## The security boundary

```
                 ┌──────────────────────────────┐
 user SQL ──────►│ services.query_service        │ 1. sqlglot parse
 (GUI)           │   validate_sql()              │    one statement only
                 └──────────────┬───────────────┘    read-only roots only
                                │ validated text
                 ┌──────────────▼───────────────┐
                 │ security.guard.ReadOnlyDatabase│ 2. mode=ro URI
                 │   open()                      │    query_only, trusted_schema
                 │   set_authorizer()            │    deny-by-default
                 │   set_progress_handler()      │    timeout + cancel
                 │   execute()                   │    row cap
                 └──────────────┬───────────────┘
                                │ columns, rows, truncated, elapsed
                 ┌──────────────▼───────────────┐
                 │ QueryService worker thread    │ 3. resultReady signal
                 └──────────────┬───────────────┘
                                │ queued signal
                 ┌──────────────▼───────────────┐
                 │ StudioView → ResultsGrid      │ 4. paginated table
                 └──────────────────────────────┘
```

Key properties:

- Validation and enforcement are separate. `validate_sql` produces readable errors
  and is not trusted for safety; the authorizer is.
- The authorizer whitelist is small: SELECT/READ actions, a fixed set of read-only
  pragmas, and functions except an explicit dangerous list.
- Each query gets its own connection, closed in a `with` block. The database file is
  opened with `mode=ro`, so even a hypothetical authorizer bug cannot write.
- The guard records every denied action, which the tests assert and the UI can show.

## Threading model

```
GUI thread                              worker thread (per query)
──────────                              ─────────────────────────
StudioView.run_current()
  ctx.queries.submit(path, sql)
  ────────────────────────────────────► QueryService._execute()
                                           ReadOnlyDatabase(...)
                                           execute(sql)
  ◄──── resultReady(object, request_id) ──  (Qt queued signal)
  ResultsGrid.set_result()
  MetadataStore.add_history()
```

- One short-lived `threading.Thread` per query (`daemon=True`), so the editor stays
  interactive and a slow statement never freezes the window.
- `startedQuery`, `resultReady`, `queryFailed` and `cancelled` all carry a request
  id. The studio only reacts to requests it submitted, which keeps programmatic
  queries (benchmarks, tests) from being recorded twice.
- Cancellation is cooperative: `QueryService.cancel()` sets a `threading.Event`
  that the guard's progress handler observes every 2,000 VM instructions.

## Application context

Views never construct services. `src/app.py::create_context` builds one
`AppContext` (settings, paths, workspaces, metadata, query service, assistant) and
`MainWindow` attaches the callbacks (`notify`, `navigate`, `studio_open_sql`). Every
screen receives the same context, so opening a database on one screen is visible on
all the others through `WorkspaceManager` signals.

## Data model

NEXUS keeps two kinds of state apart:

| State | Location | Contents |
| --- | --- | --- |
| User databases | wherever the user keeps them | opened `mode=ro`, never written |
| NEXUS metadata | `AppPaths.metadata_db` | query history, saved queries |
| Preferences | `AppPaths.settings_file` (JSON, atomic write) | limits, layout, recents |
| Logs | `AppPaths.log_dir` | rotating text log |

`SchemaSnapshot` / `TableInfo` / `ColumnInfo` / `IndexInfo` / `ForeignKeyInfo`
(`core/models.py`) are the shared vocabulary: introspection fills them, the tree,
diagram, completion, assistant and comparison consume them. There is no second
schema cache with different semantics.

## UI composition

```
MainWindow
├── top bar        logo · title · active-database chip · palette · open
├── nav bar        8 screens · guard chip
├── splitter
│   ├── schema panel   SchemaTree (filter, context menu, previews)
│   └── stack          Workspace | Studio | Schema | Data |
│                      Analytics | History | Compare | Settings
└── status bar     active file · limits · version
```

- One `QStackedWidget`, one set of views, created eagerly. Each view exposes
  `on_show()` so it can refresh from the current context without owning global state.
- The studio keeps its own editor tabs; one shared `ResultsGrid` shows the result of
  the last query the studio submitted.
- Everything is styled by one QSS sheet (`ui/theme.py`) with tokens; fonts are loaded
  from `assets/fonts` at startup.
- The command palette (Ctrl+K) is a filtered list of the same actions the menus wire
  up — one implementation, two entry points.

## Extension points

| To add… | Touch |
| --- | --- |
| A new screen | create `ui/views/<name>.py` exposing `title`, `subtitle`, `key`, `on_show()`; add it to `VIEW_CLASSES` |
| An export format | add a branch in `services/exports.export_result` and a menu entry in the studio |
| A read-only pragma | add it to `READ_ONLY_PRAGMAS` in `security/guard.py` and the validator will follow automatically |
| A new assistant rule | add a branch in `services/nl_assist.NaturalLanguageAssistant.explain`, before the generic sample-rows fallback |
| Another file format | `database/introspection.py` is the only module that knows SQLite system tables |

## Testing strategy

- **Security**: parametrized adversarial statements, file-hash invariance, timeout
  and cancellation.
- **Services**: real sample database, real pandas, real ReportLab/openpyxl output
  verified by reading the files back.
- **GUI**: offscreen Qt, a real `MainWindow`, real signals; assertions look at model
  state and widget text rather than pixels.
- **Persistence**: settings re-read from disk, metadata CRUD, workspace lifecycle.

Screenshots are produced by `tools/make_screenshots.py`, which reuses the same
bootstrap and views — so a layout regression is visible in CI artefacts rather than
only in a manual run.
