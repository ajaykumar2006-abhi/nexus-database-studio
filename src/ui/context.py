"""Shared application context passed to every NEXUS screen."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from ..core.config import AppPaths, SettingsManager
from ..database.metadata_store import MetadataStore
from ..services.nl_assist import NaturalLanguageAssistant
from ..services.query_service import QueryService
from ..services.workspace import WorkspaceManager


@dataclass
class AppContext:
    settings: SettingsManager
    paths: AppPaths
    workspaces: WorkspaceManager
    metadata: MetadataStore
    queries: QueryService
    assistant: NaturalLanguageAssistant
    notify: Callable[[str, str], None]
    navigate: Callable[[str], None]
    studio_open_sql: Callable[[str], None]
