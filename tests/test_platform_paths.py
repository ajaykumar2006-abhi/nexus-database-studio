"""Platform-specific data-directory resolution (Windows, macOS, Linux)."""

from __future__ import annotations

import sys

from src.core import config


def test_windows_localappdata_path(monkeypatch, tmp_path):
    monkeypatch.delenv("NEXUS_DATA_DIR", raising=False)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "AppData"))
    monkeypatch.setattr(sys, "platform", "win32")
    assert config._platform_data_dir() == tmp_path / "AppData" / "NexusStudio"


def test_windows_falls_back_to_home(monkeypatch, tmp_path):
    monkeypatch.delenv("NEXUS_DATA_DIR", raising=False)
    monkeypatch.delenv("LOCALAPPDATA", raising=False)
    monkeypatch.delenv("APPDATA", raising=False)
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(config.Path, "home", classmethod(lambda cls: tmp_path))
    assert config._platform_data_dir() == tmp_path / "NexusStudio"


def test_macos_application_support_path(monkeypatch, tmp_path):
    monkeypatch.delenv("NEXUS_DATA_DIR", raising=False)
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(config.Path, "home", classmethod(lambda cls: tmp_path))
    expected = tmp_path / "Library" / "Application Support" / "NexusStudio"
    assert config._platform_data_dir() == expected


def test_linux_respects_xdg_data_home(monkeypatch, tmp_path):
    monkeypatch.delenv("NEXUS_DATA_DIR", raising=False)
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "xdg"))
    assert config._platform_data_dir() == tmp_path / "xdg" / "nexus-studio"
