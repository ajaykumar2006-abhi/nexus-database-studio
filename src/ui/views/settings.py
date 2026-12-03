"""Settings: execution limits, editor defaults, security controls and data paths."""

from __future__ import annotations

import platform
import sqlite3
import sys
from importlib import metadata as importlib_metadata

import PySide6
from PySide6.QtCore import QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QCheckBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ...core.config import APP_NAME, APP_SUBTITLE, APP_VERSION
from ...security.guard import guard_summary
from .. import theme
from ..context import AppContext
from ..widgets.panels import Chip, Panel, make_button


def _distribution_version(name: str) -> str:
    """Read a package version from installed metadata without importing it.

    Importing pandas just to display its version would cost ~100 MB, so the
    About panel reads the distribution metadata instead.
    """

    try:
        return importlib_metadata.version(name)
    except importlib_metadata.PackageNotFoundError:  # pragma: no cover - broken env
        return "not installed"


class SettingsView(QWidget):
    title = "Settings"
    subtitle = "Tune query limits, editor defaults and inspect the read-only guard"
    key = "settings"

    settingsApplied = Signal()

    def __init__(self, ctx: AppContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.ctx = ctx

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(10)

        header = QVBoxLayout()
        header.setSpacing(2)
        title = QLabel("Settings")
        title.setObjectName("PageTitle")
        hint = QLabel("Changes are saved to NEXUS's own configuration file and applied immediately.")
        hint.setObjectName("PageHint")
        header.addWidget(title)
        header.addWidget(hint)
        outer.addLayout(header)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        body = QWidget()
        layout = QVBoxLayout(body)
        layout.setContentsMargins(0, 0, 6, 0)
        layout.setSpacing(10)

        # ----------------------------------------------------------- execution
        execution = Panel()
        execution.add_heading("Query execution")
        form = QFormLayout()
        form.setSpacing(8)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        self.max_rows = QSpinBox()
        self.max_rows.setMaximumWidth(190)
        self.max_rows.setRange(10, 1_000_000)
        self.max_rows.setSingleStep(100)
        self.max_rows.setSuffix(" rows")
        self.max_rows.setToolTip("Hard row cap applied by the guard to every result set")
        form.addRow("Row cap", self.max_rows)

        self.timeout = QSpinBox()
        self.timeout.setMaximumWidth(190)
        self.timeout.setRange(1, 600)
        self.timeout.setSuffix(" s")
        self.timeout.setToolTip("SQLite progress-handler deadline for a single query")
        form.addRow("Query timeout", self.timeout)

        self.page_size = QSpinBox()
        self.page_size.setMaximumWidth(190)
        self.page_size.setRange(10, 5000)
        self.page_size.setSingleStep(10)
        self.page_size.setSuffix(" rows")
        form.addRow("Results page size", self.page_size)

        self.font_size = QSpinBox()
        self.font_size.setMaximumWidth(190)
        self.font_size.setRange(9, 28)
        self.font_size.setSuffix(" pt")
        form.addRow("Editor font size", self.font_size)
        execution.layout().addLayout(form)

        toggles = QHBoxLayout()
        self.autocomplete = QCheckBox("Schema-aware autocompletion")
        self.nl_assist = QCheckBox("Offline natural-language assistant")
        self.reopen = QCheckBox("Reopen last workspace on launch")
        toggles.addWidget(self.autocomplete)
        toggles.addWidget(self.nl_assist)
        toggles.addWidget(self.reopen)
        toggles.addStretch(1)
        execution.layout().addLayout(toggles)

        actions = QHBoxLayout()
        self.apply_button = make_button("Apply settings", primary=True, icon="check")
        self.reset_button = make_button("Reset to defaults", quiet=True)
        actions.addWidget(self.apply_button)
        actions.addWidget(self.reset_button)
        actions.addStretch(1)
        self.saved_chip = Chip("saved", "green")
        self.saved_chip.hide()
        actions.addWidget(self.saved_chip)
        execution.layout().addLayout(actions)
        layout.addWidget(execution)

        # ------------------------------------------------------------ security
        security = Panel()
        security.add_heading("Read-only security guard")
        note = QLabel(
            "Every connection is opened with SQLite's read-only URI, query_only pragma, trusted_schema off, "
            "a deny-by-default authorizer, a row cap and a progress-handler timeout. These controls are "
            "enforced in code and covered by adversarial tests."
        )
        note.setWordWrap(True)
        note.setObjectName("Small")
        security.layout().addWidget(note)
        summary = guard_summary()
        rows = [
            ("Connection", summary["uri_mode"]),
            ("Pragmas", ", ".join(summary["connection_pragmas"])),
            ("Authorizer", summary["authorizer"]),
            ("Blocked statements", ", ".join(summary["denied_write_actions"])),
            ("Blocked functions", ", ".join(summary["denied_functions"])),
            ("Allowed pragmas", ", ".join(summary["allowed_pragmas"])),
            ("Limits", f"{summary['row_cap']} · {summary['timeout']} · {summary['byte_cap']}"),
            ("Cancellation", summary["cancellation"]),
        ]
        grid = QFormLayout()
        grid.setSpacing(6)
        grid.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        for label, value in rows:
            key = QLabel(label.upper())
            key.setObjectName("SectionTitle")
            value_label = QLabel(str(value))
            value_label.setWordWrap(True)
            value_label.setObjectName("Mono")
            value_label.setStyleSheet(f"color: {theme.INK_SOFT}; font-size: 11px; background: transparent;")
            grid.addRow(key, value_label)
        security.layout().addLayout(grid)
        layout.addWidget(security)

        # ---------------------------------------------------------------- data
        data_panel = Panel()
        data_panel.add_heading("Local data")
        self.paths_label = QLabel("")
        self.paths_label.setObjectName("Mono")
        self.paths_label.setWordWrap(True)
        self.paths_label.setStyleSheet(f"color: {theme.INK_SOFT}; font-size: 11px;")
        data_panel.layout().addWidget(self.paths_label)
        data_actions = QHBoxLayout()
        self.open_folder_button = make_button("Open data folder", quiet=True)
        self.clear_history_button = make_button("Clear query history", quiet=True)
        data_actions.addWidget(self.open_folder_button)
        data_actions.addWidget(self.clear_history_button)
        data_actions.addStretch(1)
        data_panel.layout().addLayout(data_actions)
        layout.addWidget(data_panel)

        # --------------------------------------------------------------- about
        about = Panel()
        about.add_heading("About")
        versions = [
            ("Application", f"{APP_NAME} {APP_VERSION} — {APP_SUBTITLE}"),
            ("Python", f"{platform.python_version()} ({platform.system()} {platform.release()})"),
            ("SQLite", sqlite3.sqlite_version),
            ("PySide6 / Qt", f"{PySide6.__version__}"),
            ("pandas", _distribution_version("pandas")),
            ("Executable", sys.executable),
        ]
        about_form = QFormLayout()
        about_form.setSpacing(6)
        about_form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        for label, value in versions:
            key = QLabel(label.upper())
            key.setObjectName("SectionTitle")
            value_label = QLabel(value)
            value_label.setWordWrap(True)
            value_label.setObjectName("Small")
            about_form.addRow(key, value_label)
        about.layout().addLayout(about_form)
        layout.addWidget(about)
        layout.addStretch(1)

        scroll.setWidget(body)
        outer.addWidget(scroll, 1)

        self.apply_button.clicked.connect(self.apply)
        self.reset_button.clicked.connect(self.reset)
        self.clear_history_button.clicked.connect(self._clear_history)
        self.open_folder_button.clicked.connect(self._open_folder)
        self.load()

    # ------------------------------------------------------------------- state
    def load(self) -> None:
        settings = self.ctx.settings
        self.max_rows.setValue(int(settings.get("max_rows", 5000)))
        self.timeout.setValue(int(settings.get("query_timeout_s", 15)))
        self.page_size.setValue(int(settings.get("page_size", 100)))
        self.font_size.setValue(int(settings.get("editor_font_size", 13)))
        self.autocomplete.setChecked(bool(settings.get("autocomplete", True)))
        self.nl_assist.setChecked(bool(settings.get("nl_assist", True)))
        self.reopen.setChecked(bool(settings.get("reopen_last_workspace", True)))
        paths = self.ctx.paths
        self.paths_label.setText(
            f"Settings    {paths.settings_file}\n"
            f"Metadata    {paths.metadata_db}\n"
            f"Logs        {paths.log_dir}\n"
            f"Exports     {paths.export_dir}\n"
            f"Sample DBs  {paths.samples_dir}"
        )

    def apply(self) -> None:
        self.ctx.settings.update(
            {
                "max_rows": self.max_rows.value(),
                "query_timeout_s": self.timeout.value(),
                "page_size": self.page_size.value(),
                "editor_font_size": self.font_size.value(),
                "autocomplete": self.autocomplete.isChecked(),
                "nl_assist": self.nl_assist.isChecked(),
                "reopen_last_workspace": self.reopen.isChecked(),
            }
        )
        self.saved_chip.show()
        self.settingsApplied.emit()
        self.ctx.notify("Settings saved", "green")

    def reset(self) -> None:
        self.ctx.settings.reset()
        self.load()
        self.settingsApplied.emit()
        self.ctx.notify("Settings restored to defaults", "indigo")

    def _clear_history(self) -> None:
        removed = self.ctx.metadata.clear_history()
        self.ctx.notify(f"Removed {removed} history entries", "indigo")

    def _open_folder(self) -> None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.ctx.paths.root)))

    def on_show(self) -> None:
        self.load()
