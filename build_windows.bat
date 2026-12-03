@echo off
REM NEXUS - build a standalone Windows executable with PyInstaller.
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo No virtual environment found. Run setup_windows.bat first.
    pause
    exit /b 1
)
".venv\Scripts\python.exe" -m pip install "pyinstaller>=6.6"
if errorlevel 1 goto :fail
if exist build rmdir /s /q build
if exist dist rmdir /s /q dist
".venv\Scripts\python.exe" -m PyInstaller --noconfirm nexus.spec
if errorlevel 1 goto :fail
echo.
echo Build complete: dist\NEXUS\NEXUS.exe
echo Copy the whole dist\NEXUS folder to distribute the application.
pause
exit /b 0
:fail
echo.
echo Build failed. Review the PyInstaller output above.
pause
exit /b 1
