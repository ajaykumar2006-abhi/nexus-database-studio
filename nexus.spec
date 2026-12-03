# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller build definition for NEXUS.

Build on Windows:   pyinstaller nexus.spec
The result is dist/NEXUS/NEXUS.exe (one-folder build, fastest startup).

Note: executables are only produced on the platform they are built on. This
spec was verified to build on Linux; Windows must be built on Windows.
"""

from pathlib import Path

block_cipher = None
project = Path(SPECPATH)

a = Analysis(
    ["main.py"],
    pathex=[str(project)],
    binaries=[],
    datas=[
        (str(project / "assets"), "assets"),
    ],
    hiddenimports=["pandas", "openpyxl", "reportlab", "sqlglot", "PySide6.QtSvg"],
    hookspath=[],
    runtime_hooks=[],
    excludes=[
        "tkinter",
        "matplotlib",
        "PySide6.QtWebEngineWidgets",
        "PySide6.Qt3DCore",
        "PySide6.QtMultimedia",
    ],
    cipher=block_cipher,
    noarchive=False,
)
pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="NEXUS",
    debug=False,
    strip=False,
    upx=False,
    console=False,
    icon=str(project / "assets" / "icon.ico") if (project / "assets" / "icon.ico").exists() else None,
)
coll = COLLECT(exe, a.binaries, a.zipfiles, a.datas, strip=False, upx=False, name="NEXUS")
