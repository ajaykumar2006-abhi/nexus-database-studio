@echo off
REM NEXUS - run the test suite, coverage report and lint check.
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo No virtual environment found. Run setup.bat first.
    pause
    exit /b 1
)
".venv\Scripts\python.exe" -m pytest -q
if errorlevel 1 goto :fail
".venv\Scripts\python.exe" -m coverage report --show-missing
if errorlevel 1 goto :fail
".venv\Scripts\python.exe" -m ruff check src tests main.py
if errorlevel 1 goto :fail
echo.
echo All NEXUS tests and lint checks passed.
pause
exit /b 0
:fail
echo.
echo Checks failed. Review the output above.
pause
exit /b 1
