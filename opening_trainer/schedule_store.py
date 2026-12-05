from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Any

from opening_trainer.atomic_io import atomic_write_text, entry_list, finish_load, read_json_object
from opening_trainer.scheduler import Card, card_from_raw, is_due, is_new, new_card


class ScheduleStore:
    """Speichert den Lernplan (Spaced Repetition) je Variante als lokales JSON.

    Schlüssel ist (Quelle, Variantenname) – identisch zur Statistik.
    """

    damaged = False   # beim Laden war etwas kaputt (siehe finish_load)
    skipped = 0

    def __init__(self) -> None:
        self.cards: dict[tuple[str, str], Card] = {}

    def card_for(self, source_name: str, line_name: str) -> Card:
        return self.cards.get((source_name, line_name), new_card())

    def set_card(self, source_name: str, line_name: str, card: Card) -> None:
        self.cards[(source_name, line_name)] = card

    def due_lines(self, lines, today: date, new_limit: int = 10) -> list:
        """Heute zu wiederholende Linien: zuerst fällige (überfälligste zuerst),
        dann eine begrenzte Zahl neuer Linien. Nur trainierbare (mit Zügen)."""
        reviews: list[tuple[str, Any]] = []
        news: list = []
        for line in lines:
            if not getattr(line, "moves_uci", None):
                continue
            card = self.card_for(line.source_name, line.name)
            if is_new(card):
                news.append(line)
            elif is_due(card, today):
                reviews.append((card.due, line))

        reviews.sort(key=lambda item: item[0])
        ordered = [line for _, line in reviews]
        ordered.extend(news[: max(0, new_limit)])
        return ordered

    def to_dict(self) -> dict:
        return {
            "cards": [
                {
                    "source_name": source,
                    "line_name": name,
                    "interval_days": card.interval_days,
                    "ease": card.ease,
                    "due": card.due,
                    "reps": card.reps,
                    "last_reviewed": card.last_reviewed,
                }
                for (source, name), card in self.cards.items()
            ]
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ScheduleStore":
        store = cls()
        raws, store.skipped = entry_list(data, "cards")
        store.skipped = int(store.skipped)
        for raw in raws:
            try:
                store.cards[(str(raw["source_name"]), str(raw["line_name"]))] = card_from_raw(raw)
            except (KeyError, TypeError, ValueError):
                store.skipped += 1          # nur diese eine Karte verwerfen
        return store

    def save(self, path: str | Path) -> None:
        atomic_write_text(path, json.dumps(self.to_dict(), ensure_ascii=False, indent=2))

    @classmethod
    def load(cls, path: str | Path) -> "ScheduleStore":
        """Lädt tolerant: ein beschädigter Eintrag wird übersprungen (nicht der ganze
        Speicher verworfen); bei jedem Schaden bleibt eine »….defekt«-Kopie liegen."""
        data, damaged = read_json_object(path)
        store = cls.from_dict(data or {})
        return finish_load(store, path, damaged or store.skipped > 0)
