"""Rückgängig für den Repertoire-Editor (reine Logik, kein Qt).

Vor jeder Änderung legt der Editor einen Schnappschuss des Kapitels ab
(``RepertoireTree.to_dict()``) samt dem Knoten, auf dem er stand, und einer kurzen
Beschreibung (»Zug löschen: 5…Nf6«). ``undo`` gibt den letzten Schnappschuss zurück.
Begrenzt auf ``limit`` Schritte, damit der Speicher bei langen Sitzungen nicht wächst.
"""
from __future__ import annotations

import copy
from dataclasses import dataclass


@dataclass(frozen=True)
class Snapshot:
    tree_id: str
    tree_data: dict
    node_id: str | None
    label: str


class EditHistory:
    def __init__(self, limit: int = 30) -> None:
        self.limit = limit
        self._steps: list[Snapshot] = []

    def push(self, tree, node_id: str | None, label: str) -> None:
        data = copy.deepcopy(tree.to_dict())
        self._steps.append(Snapshot(tree.id, data, node_id, label))
        del self._steps[:-self.limit]

    def can_undo(self) -> bool:
        return bool(self._steps)

    def last_label(self) -> str:
        return self._steps[-1].label if self._steps else ""

    def pop(self) -> Snapshot | None:
        return self._steps.pop() if self._steps else None

    def forget_tree(self, tree_id: str) -> None:
        """Ein gelöschtes Kapitel kann nicht mehr Ziel eines Rückgängig sein."""
        self._steps = [s for s in self._steps if s.tree_id != tree_id]
