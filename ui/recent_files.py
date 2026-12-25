"""The recently opened LAS files and sessions, kept in the settings for the start page."""

import json
import os
from typing import Dict, List

from PyQt6.QtCore import QSettings

KEY = "recent/files"
LIMIT = 8
KINDS = ("las", "session")


def _settings() -> QSettings:
    return QSettings(QSettings.defaultFormat(), QSettings.Scope.UserScope, "Petrophyter Team",
                     "Petrophyter")


def _same(a: str, b: str) -> bool:
    return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


def recent_files() -> List[Dict[str, str]]:
    """Newest first: ``{"path": ..., "kind": "las" | "session"}``. A damaged entry is dropped."""
    try:
        entries = json.loads(_settings().value(KEY, "[]", type=str))
    except (TypeError, ValueError):
        return []
    if not isinstance(entries, list):
        return []
    return [{"path": e["path"], "kind": e["kind"]} for e in entries
            if isinstance(e, dict) and isinstance(e.get("path"), str) and e["path"]
            and e.get("kind") in KINDS][:LIMIT]


def _store(entries: List[Dict[str, str]]):
    _settings().setValue(KEY, json.dumps(entries[:LIMIT]))


def add_recent(path: str, kind: str):
    """Put a file at the head of the list."""
    if not path or kind not in KINDS:
        return
    path = os.path.abspath(path)
    _store([{"path": path, "kind": kind}]
           + [e for e in recent_files() if not _same(e["path"], path)])


def remove_recent(path: str):
    _store([e for e in recent_files() if not _same(e["path"], path)])


def clear_recent():
    _settings().remove(KEY)
