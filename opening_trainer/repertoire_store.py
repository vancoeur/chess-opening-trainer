from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from opening_trainer.atomic_io import atomic_write_text, finish_load, read_json_object
from opening_trainer.repertoire import LineKey, Repertoire, RepertoireCategory


class RepertoireStore:
    """Speichert Repertoire-Kategorien als lokales JSON."""

    damaged = False   # beim Laden war etwas kaputt (siehe atomic_io.finish_load)

    def __init__(self, repertoire: Repertoire | None = None) -> None:
        self.repertoire = repertoire or Repertoire()

    def to_dict(self) -> dict:
        categories = []
        for category in self.repertoire.categories:
            entry: dict[str, Any] = {
                "name": category.name,
                "line_keys": [
                    {
                        "source_name": key.source_name,
                        "line_name": key.line_name,
                    }
                    for key in category.line_keys
                ],
            }
            if category.side:
                entry["side"] = category.side
            categories.append(entry)
        return {"categories": categories}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "RepertoireStore":
        categories: list[RepertoireCategory] = []

        for raw_category in data.get("categories", []):
            line_keys = [
                LineKey(
                    source_name=str(raw_key["source_name"]),
                    line_name=str(raw_key["line_name"]),
                )
                for raw_key in raw_category.get("line_keys", [])
            ]
            categories.append(
                RepertoireCategory(
                    name=str(raw_category["name"]),
                    line_keys=line_keys,
                    side=str(raw_category.get("side", "")),
                )
            )

        return cls(Repertoire(categories=categories))

    def save(self, path: str | Path) -> None:
        atomic_write_text(path, json.dumps(self.to_dict(), ensure_ascii=False, indent=2))

    @classmethod
    def load(cls, path: str | Path) -> "RepertoireStore":
        """Lädt tolerant; ist die Datei unbrauchbar, bleibt eine »….defekt«-Kopie
        liegen und ``damaged`` ist gesetzt (Hinweis beim Start)."""
        data, damaged = read_json_object(path)
        try:
            store = cls.from_dict(data or {})
        except (KeyError, TypeError, ValueError, AttributeError):
            store, damaged = cls(), True
        return finish_load(store, path, damaged)
