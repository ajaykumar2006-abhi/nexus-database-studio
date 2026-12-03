"""Render NEXUS application icons from the runtime-drawn logo."""

from __future__ import annotations

import os
import struct
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(PROJECT_ROOT))

from PySide6.QtWidgets import QApplication  # noqa: E402

from src.ui import theme  # noqa: E402


def main() -> int:
    app = QApplication.instance() or QApplication([])
    del app
    assets = PROJECT_ROOT / "assets"
    assets.mkdir(exist_ok=True)
    sizes = (16, 24, 32, 48, 64, 128, 256)
    png_paths = []
    for size in sizes:
        pixmap = theme.app_logo(size)
        path = assets / f"icon-{size}.png"
        assert pixmap.save(str(path), "PNG")
        png_paths.append(path)
    theme.app_logo(256).save(str(assets / "icon.png"), "PNG")

    # Build a multi-resolution .ico by embedding PNG payloads (ICO supports PNG).
    payloads = [path.read_bytes() for path in png_paths]
    header = struct.pack("<HHH", 0, 1, len(payloads))
    directory = b""
    offset = 6 + 16 * len(payloads)
    body = b""
    for size, data in zip(sizes, payloads, strict=True):
        dimension = 0 if size >= 256 else size
        directory += struct.pack("<BBBBHHII", dimension, dimension, 0, 0, 1, 32, len(data), offset)
        offset += len(data)
        body += data
    (assets / "icon.ico").write_bytes(header + directory + body)
    print(f"wrote icons: {', '.join(path.name for path in png_paths)} and icon.ico")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
