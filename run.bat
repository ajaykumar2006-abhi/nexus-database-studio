@echo off
REM NEXUS - start the application with the project's virtual environment.
REM Works from any directory, including paths with spaces.
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo No virtual environment found in "%CD%".
    echo Run setup.bat first, then start NEXUS again.
    pause
    exit /b 1
)
".venv\Scripts\python.exe" main.py %*
set "EXITCODE=%errorlevel%"
if not "%EXITCODE%"=="0" (
    echo.
    echo NEXUS exited with code %EXITCODE%.
    pause
)
endlocal & exit /b %EXITCODE%
