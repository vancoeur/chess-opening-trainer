"""Testhilfe: alle eigenen Stellungen als »schon gelernt« in den Lernplan schreiben.
Blitz fragt nur Gelerntes ab (Achims Wahl 2026-12-05)."""
from datetime import date, timedelta

import chess

from opening_trainer.scheduler import Card
from opening_trainer.tree_session import build_user_position_index


def learn_all(win) -> int:
    due = (date.today() + timedelta(days=5)).isoformat()
    n = 0
    for side, color in (("white", chess.WHITE), ("black", chess.BLACK)):
        for epd in build_user_position_index(win.tree_store.by_side(side), color):
            win.position_schedule.set_card(epd, Card(interval_days=5, due=due, reps=2))
            n += 1
    return n
