# Contributing to NEXUS

## Setup

```bash
cd NEXUS
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
python main.py --sample
```

`setup.sh` / `setup_windows.bat` do the same automatically. Tests and screenshots
run with `QT_QPA_PLATFORM=offscreen`.

## Non-negotiable architecture rules

- **One place opens user databases:** `src/security/guard.py`. The UI and services
  must never call `sqlite3.connect` on a user file.
- Read-only mode stays the default. A new allowed pragma goes into
  `READ_ONLY_PRAGMAS` and is covered by an adversarial test; never broaden the
  authorizer to "allow everything except…".
- Validation (`sqlglot`) and enforcement (authorizer + `mode=ro`) stay separate.
  Treat the validator as a UX feature, not as the security boundary.
- Writes must be explicitly authorised by the user and remain outside the normal
  studio path. Do not add silent write helpers.
- UI never opens SQLite; services never render widgets. Views receive the shared
  `AppContext` and refresh in `on_show()`.
- New screens expose `title`, `subtitle`, `key`, `on_show()` and are registered in
  `VIEW_CLASSES` with a navigation entry.
- Never fabricate schema, results, statistics or query timings. Sample data is
  generated deterministically and labelled as sample data.

## Verifying a change

```bash
QT_QPA_PLATFORM=offscreen coverage run -m pytest -q
coverage report --show-missing
ruff check src tests main.py
python main.py --benchmark --data-dir /tmp/nexus-bench
python tools/make_screenshots.py        # only if the UI changed
```

The full suite is I/O-heavy (real queries, PDFs, offscreen windows) and takes
several minutes. Keep coverage at or above 90% and Ruff clean. A guard change must
also re-run `tests/test_guard.py` and the database-hash invariance test.

## Tests

- Backend tests use the real sample database created by `sample_db.py`.
- Export tests read the produced file back (CSV header, JSON payload, XLSX zip
  entries, `%PDF` header) instead of asserting only that a function returned.
- GUI tests use the `window`, `ctx`, `sample_db` and `pump` fixtures; modal dialogs
  are monkeypatched at the class used by the view.
- Add a regression test with every bug fix, especially in the guard.

## Pull requests

Describe the user-visible change, the security impact (if any) and the commands you
ran. Do not commit databases containing real data, `.venv`, caches or exported
reports. Contributions are accepted under the MIT licence.
