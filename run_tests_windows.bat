@echo off
REM NEXUS - run the full test suite, coverage and lint on Windows.
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo No virtual environment found. Run setup_windows.bat first.
    pause
    exit /b 1
)
echo Running the suite in two passes so coverage is merged without a long single run.
".venv\Scripts\python.exe" -m coverage erase
".venv\Scripts\python.exe" -m coverage run -m pytest tests/test_view_actions.py -q
if errorlevel 1 goto :fail
".venv\Scripts\python.exe" -m coverage run --append -m pytest -q --ignore=tests/test_view_actions.py
if errorlevel 1 goto :fail
".venv\Scripts\python.exe" -m coverage report --show-missing
".venv\Scripts\python.exe" -m ruff check src tests main.py
if errorlevel 1 goto :fail
echo.
echo All NEXUS checks passed.
pause
exit /b 0
:fail
echo.
echo Checks failed. Review the output above.
if /i not "%~1"=="/quiet" pause
exit /b 1
