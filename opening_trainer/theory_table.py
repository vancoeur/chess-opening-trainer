"""Reine Helfer für die Ergebnistabelle der Theorieanalyse (kein Qt).

- Zugfolgen »wie im Buch«: aus »1.e4 1…c5 2.c3 2…d5« wird »1.e4 c5 2.c3 d5«.
- Gruppierung der Zeilen nach Kapiteln: wichtigstes Kapitel zuerst, innerhalb
  eines Kapitels nach der gewählten Spalte sortiert.
"""
from __future__ import annotations

import re
from typing import Callable, Iterable, TypeVar

_NUM = re.compile(r"^(\d+)(\.\.\.|…|\.)(.+)$")

T = TypeVar("T")


def book_path(path: str) -> str:
    """Zugfolge im Buchstil. Schwarzzüge verlieren ihre Nummer, wenn der Weißzug
    derselben Nummer direkt davorsteht (»1.e4 1…c5« → »1.e4 c5«); ein Schwarzzug
    am Anfang behält sie (»5…Bg4«)."""
    out: list[str] = []
    prev_white_no = None
    for tok in (path or "").split():
        m = _NUM.match(tok)
        if not m:
            out.append(tok)
            prev_white_no = None
            continue
        no, dots, san = m.groups()
        if dots == ".":
            out.append(tok)
            prev_white_no = no
        else:
            out.append(san if prev_white_no == no else f"{no}…{san}")
            prev_white_no = None
    return " ".join(out)


def numbered(move_number: int, san: str, white: bool) -> str:
    """Zug mit Nummer: »5.Nf3« (Weiß) bzw. »5…Bg4« (Schwarz)."""
    if not san:
        return "—"
    return f"{move_number}{'.' if white else '…'}{san}"


def book_line(path: str, move_number: int, san: str, white: bool) -> str:
    """Zugfolge bis zur Stellung plus der Zug in ihr, im Buchstil
    (»1.e4 c5 2.c3 d5 … 5.Nf3«)."""
    if not san:
        return book_path(path)
    return book_path(f"{path or ''} {numbered(move_number, san, white)}")


def group_by_chapter(rows: Iterable[T], chapter: Callable[[T], str], rank: Callable[[T], int],
                     sort_key: Callable[[T], object] | None = None,
                     descending: bool = True) -> list[tuple[str, list[T]]]:
    """Zeilen nach Kapitel bündeln.

    Reihenfolge der Kapitel: höchste Wichtigkeit (``rank``) zuerst, bei Gleichstand
    in der Reihenfolge des ersten Auftretens. Innerhalb eines Kapitels nach
    ``sort_key`` (stabil — Gleichstände behalten ihre Reihenfolge)."""
    groups: dict[str, list[T]] = {}
    for r in rows:
        groups.setdefault(chapter(r) or "", []).append(r)
    order = list(groups)
    order.sort(key=lambda c: -max(rank(r) for r in groups[c]))       # stabil: erstes Auftreten
    result = []
    for c in order:
        items = groups[c]
        if sort_key is not None:
            items = sorted(items, key=sort_key, reverse=descending)
        result.append((c, items))
    return result
