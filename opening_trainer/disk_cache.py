"""Rechenergebnisse über den Neustart merken (reine Beschleunigung).

Ohne Ordner (``set_dir`` nie aufgerufen) passiert nichts. Jede Datei trägt einen Schlüssel;
passt er nicht oder ist sie unlesbar, wird neu gerechnet — falsche Daten kann es so nicht geben.
"""
from __future__ import annotations

import json
from pathlib import Path

from opening_trainer.atomic_io import atomic_write_text

_DIR: Path | None = None


def set_dir(path) -> None:
    global _DIR
    _DIR = None if path is None else Path(path)


def directory() -> Path | None:
    return _DIR


def load(name: str, key: str):
    if _DIR is None:
        return None
    try:
        data = json.loads((_DIR / name).read_text(encoding="utf-8"))
        return data["value"] if data["key"] == key else None
    except (OSError, ValueError, KeyError, TypeError):
        return None


def save(name: str, key: str, value) -> None:
    if _DIR is None:
        return
    try:
        atomic_write_text(_DIR / name, json.dumps({"key": key, "value": value}, ensure_ascii=False,
                                                  separators=(",", ":")))
    except OSError:
        pass
