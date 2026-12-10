"""Spaced-repetition schedule keyed by POSITION (epd) instead of by line.

Same ``Card`` and ``scheduler.review`` SM-2 logic as ``schedule_store`` — only
the key changes from ``(source, line)`` to ``board.epd()``. Because transposed
positions share one epd, they share one card: drilling a position in any line
updates the same schedule entry. ``due_positions`` mirrors ``due_lines``.
"""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Any

from opening_trainer.atomic_io import atomic_write_text, entry_list, finish_load, read_json_object
from opening_trainer.scheduler import Card, card_from_raw, is_due, is_new, new_card


# Höchstens so viele NEUE Stellungen je Seite und Tag (Achim 2026-12-07: 5; vorher 10).
NEW_PER_DAY = 5

# Neue Stellungen PAUSIEREN, solange mehr als so viele Wiederholungen fällig sind
# (Achim 2026-12-08, Redteam + Anki-Regel »im Rückstand keine Neuen«: mit 10 neuen am
# Tag wuchs der Rückstau in der Durchrechnung von 302 auf ~380, ohne sank er auf ~150).
NEW_PAUSE_BACKLOG = 60


def new_limit_for_backlog(due_reviews: int, limit: int = NEW_PER_DAY,
                          pause_at: int | None = None) -> int:
    """Tageslimit für neue Stellungen: 0, solange mehr als ``pause_at`` (Standard
    ``NEW_PAUSE_BACKLOG``) Wiederholungen fällig sind, sonst ``limit``."""
    if pause_at is None:
        pause_at = NEW_PAUSE_BACKLOG
    return 0 if due_reviews > pause_at else limit


class PositionScheduleStore:
    damaged = False   # beim Laden war etwas kaputt (siehe finish_load)
    skipped = 0

    def __init__(self) -> None:
        self.cards: dict[str, Card] = {}

    def card_for(self, epd: str) -> Card:
        return self.cards.get(epd, new_card())

    def set_card(self, epd: str, card: Card) -> None:
        self.cards[epd] = card

    def introduced_on(self, book, today: date) -> int:
        """Wie viele Stellungen aus ``book`` wurden heute neu gelernt?"""
        stamp = today.isoformat()
        return sum(1 for epd in book
                   if not is_new(self.card_for(epd)) and self.card_for(epd).introduced == stamp)

    def due_positions(self, book, today: date, new_limit: int = NEW_PER_DAY,
                      introduced_today: int | None = None) -> list[str]:
        """Heute fällige Stellungen (EPDs): zuerst fällige (überfälligste zuerst),
        dann eine begrenzte Zahl neuer. ``book`` ist ein iterierbares von EPDs
        (z. B. ``position_book.build_position_book(...)``)."""
        reviews: list[tuple[str, str]] = []
        news: list[str] = []
        # ``introduced_today`` = None: selbst in ``book`` zählen. Wer nur einen AUSSCHNITT
        # übergibt (eine Eröffnung), rechnet das Tageslimit vorher aus und gibt 0 mit.
        if introduced_today is None:
            book = list(book)
            introduced_today = self.introduced_on(book, today)
        for epd in book:
            card = self.card_for(epd)
            if is_new(card):
                news.append(epd)
            else:
                if is_due(card, today):
                    reviews.append((card.due, epd))
        reviews.sort(key=lambda item: item[0])
        ordered = [epd for _, epd in reviews]
        # Limit gilt je TAG (Entscheidung 2026-12-06), nicht je Übungsrunde.
        ordered.extend(news[: max(0, new_limit - introduced_today)])
        return ordered

    def to_dict(self) -> dict:
        return {
            "cards": [
                {
                    "epd": epd,
                    "interval_days": card.interval_days,
                    "ease": card.ease,
                    "due": card.due,
                    "reps": card.reps,
                    "last_reviewed": card.last_reviewed,
                    **({"introduced": card.introduced} if card.introduced else {}),
                }
                for epd, card in self.cards.items()
            ]
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "PositionScheduleStore":
        store = cls()
        raws, store.skipped = entry_list(data, "cards")
        store.skipped = int(store.skipped)
        for raw in raws:
            try:
                store.cards[str(raw["epd"])] = card_from_raw(raw)
            except (KeyError, TypeError, ValueError):
                store.skipped += 1          # nur diese eine Karte verwerfen
        return store

    def save(self, path: str | Path) -> None:
        atomic_write_text(path, json.dumps(self.to_dict(), ensure_ascii=False, indent=2))

    @classmethod
    def load(cls, path: str | Path) -> "PositionScheduleStore":
        """Lädt tolerant: ein beschädigter Eintrag wird übersprungen (nicht der ganze
        Speicher verworfen); bei jedem Schaden bleibt eine »….defekt«-Kopie liegen."""
        data, damaged = read_json_object(path)
        store = cls.from_dict(data or {})
        return finish_load(store, path, damaged or store.skipped > 0)
