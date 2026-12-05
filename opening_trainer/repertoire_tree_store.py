"""Persists repertoire trees as local JSON — the app-owned source of truth.

Mirrors the other stores' ``to_dict``/``from_dict``/``save``/``load`` pattern;
each tree serializes via ``RepertoireTree.to_dict``. File: ``repertoire_trees.json``.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from opening_trainer.atomic_io import atomic_write_text, entry_list, finish_load, read_json_object
from opening_trainer.repertoire_tree import RepertoireTree


class RepertoireTreeStore:
    damaged = False   # beim Laden war etwas kaputt (siehe atomic_io.finish_load)
    skipped = 0

    def __init__(self) -> None:
        self.trees: dict[str, RepertoireTree] = {}

    def add(self, tree: RepertoireTree) -> None:
        self.trees[tree.id] = tree

    def remove(self, tree_id: str) -> None:
        self.trees.pop(tree_id, None)

    def get(self, tree_id: str) -> RepertoireTree | None:
        return self.trees.get(tree_id)

    def all(self) -> list[RepertoireTree]:
        return list(self.trees.values())

    def by_side(self, side: str) -> list[RepertoireTree]:
        return [t for t in self.trees.values() if t.side == side]

    def to_dict(self) -> dict:
        return {"trees": [t.to_dict() for t in self.trees.values()]}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "RepertoireTreeStore":
        store = cls()
        raws, bad = entry_list(data, "trees")
        store.skipped = int(bad)
        for raw in raws:
            try:
                tree = RepertoireTree.from_dict(raw)
            except (KeyError, TypeError, ValueError, AttributeError, RecursionError):
                store.skipped += 1          # nur dieses eine Kapitel verwerfen
                continue
            store.trees[tree.id] = tree
        return store

    def save(self, path: str | Path) -> None:
        atomic_write_text(path, json.dumps(self.to_dict(), ensure_ascii=False, indent=2))

    @classmethod
    def load(cls, path: str | Path) -> "RepertoireTreeStore":
        """Lädt tolerant: ein beschädigter Eintrag wird übersprungen (nicht der ganze
        Speicher verworfen); bei jedem Schaden bleibt eine »….defekt«-Kopie liegen."""
        data, damaged = read_json_object(path)
        store = cls.from_dict(data or {})
        return finish_load(store, path, damaged or store.skipped > 0)
