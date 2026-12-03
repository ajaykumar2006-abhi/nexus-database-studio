@echo off
REM Create a virtual environment and install NEXUS's dependencies.
setlocal
cd /d "%~dp0"
where py >nul 2>nul
if %errorlevel%==0 (
    set PYTHON=py -3
) else (
    set PYTHON=python
)
%PYTHON% -m venv .venv
if errorlevel 1 goto :fail
".venv\Scripts\python.exe" -m pip install --upgrade pip
".venv\Scripts\python.exe" -m pip install -r requirements-dev.txt
if errorlevel 1 goto :fail
echo.
echo Setup complete. Start NEXUS with run.bat or run checks with test.bat.
pause
exit /b 0
:fail
echo.
echo Setup failed. Ensure Python 3.11+ is installed and on PATH.
pause
exit /b 1
