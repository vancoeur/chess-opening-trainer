from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from opening_trainer.atomic_io import atomic_write_text, entry_list, finish_load, read_json_object

_SEP = "\t"


class LineNotes:
    """Speichert je Eröffnung (Quelle + Name) einen freien Merktext.

    Persönliche Notizen („typischer Plan: …", „Vorsicht auf f7"), lokal
    gespeichert. Leere/nur-Leerzeichen-Notizen werden entfernt statt gespeichert.
    Rein und testbar — kein UI-Bezug.
    """

    damaged = False   # beim Laden war etwas kaputt (siehe atomic_io.finish_load)
    skipped = 0

    def __init__(self) -> None:
        self.notes: dict[str, str] = {}

    @staticmethod
    def _key(source_name: str, line_name: str) -> str:
        return f"{source_name}{_SEP}{line_name}"

    def note_of(self, source_name: str, line_name: str) -> str:
        """Notiztext oder leerer String, wenn keine Notiz existiert."""
        return self.notes.get(self._key(source_name, line_name), "")

    def has_note(self, source_name: str, line_name: str) -> bool:
        return bool(self.note_of(source_name, line_name))

    def set_note(self, source_name: str, line_name: str, text: str) -> None:
        """Setzt die Notiz; leerer/whitespace-Text löscht sie."""
        key = self._key(source_name, line_name)
        cleaned = (text or "").strip()
        if cleaned:
            self.notes[key] = cleaned
        else:
            self.notes.pop(key, None)

    def to_dict(self) -> dict:
        out = []
        for key, note in self.notes.items():
            source_name, line_name = key.split(_SEP, 1)
            out.append({"source_name": source_name, "line_name": line_name, "note": note})
        return {"notes": out}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "LineNotes":
        store = cls()
        raws, bad = entry_list(data, "notes")
        store.skipped = int(bad)
        for raw in raws:
            try:
                text = str(raw.get("note", "")).strip()
                if text:
                    store.notes[cls._key(str(raw["source_name"]), str(raw["line_name"]))] = text
            except (KeyError, TypeError, ValueError, AttributeError):
                store.skipped += 1
        return store

    def save(self, path: str | Path) -> None:
        atomic_write_text(path, json.dumps(self.to_dict(), ensure_ascii=False, indent=2))

    @classmethod
    def load(cls, path: str | Path) -> "LineNotes":
        """Lädt tolerant: ein beschädigter Eintrag wird übersprungen (nicht der ganze
        Speicher verworfen); bei jedem Schaden bleibt eine »….defekt«-Kopie liegen."""
        data, damaged = read_json_object(path)
        store = cls.from_dict(data or {})
        return finish_load(store, path, damaged or store.skipped > 0)
