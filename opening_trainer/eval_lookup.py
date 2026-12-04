"""Bewertungsbalken an allen Brettern — reine Logik (kein Qt).

* ``eval_tuple``: gespeicherte Bewertung (Weiß-Sicht, ``engine_eval.Evaluation.to_dict``)
  -> ``(cp, mate)`` wie ``EvalBar.set_eval`` sie braucht.
* ``evals_from_cache_entries``: liest aus dem Speicher der Theorieanalyse
  (``analysis_cache.json``) je Stellung die Bewertung der TIEFSTEN Rechnung — so
  zeigt der Balken dort sofort den gründlich gerechneten Wert statt neu zu rechnen.
* ``terminal_eval``: Matt/Patt/Remis ohne Engine.
* ``bar_state``: Wann ist der Balken zu sehen? Beim Üben verrät er sonst die Antwort.
"""
from __future__ import annotations

import chess

SHOW = "show"        # Bewertung zeigen
BLANK = "blank"      # Balken grau (Antwort noch offen — nichts verraten)
HIDDEN = "hidden"    # Balken aus (Blitz oder per Menü abgeschaltet)


def eval_tuple(d) -> tuple[int, int] | None:
    if not isinstance(d, dict):
        return None
    try:
        if "mate" in d:
            m = int(d["mate"])
            if m == 0:                       # Matt steht schon auf dem Brett
                m = 1 if d.get("winning") else -1
            return 0, m
        return int(d["cp"]), 0
    except (KeyError, TypeError, ValueError):
        return None


def evals_from_cache_entries(entries) -> dict[str, tuple[int, int]]:
    """Stellungsschlüssel (``engine_analysis.position_key``) -> (cp, mate) der tiefsten
    gespeicherten Rechnung. Unlesbare Einträge werden still übergangen."""
    out: dict[str, tuple[int, int]] = {}
    depth_of: dict[str, int] = {}
    if not isinstance(entries, dict):
        return out
    for key, entry in entries.items():
        if not isinstance(key, str) or not isinstance(entry, dict):
            continue
        parts = key.rsplit("|", 2)
        if len(parts) != 3:
            continue
        try:
            depth = int(parts[1])
        except ValueError:
            continue
        pos = parts[2]
        ev = None
        an = entry.get("analysis")
        if isinstance(an, dict) and an.get("complete") and an.get("candidates"):
            first = an["candidates"][0]
            if isinstance(first, dict):
                ev = eval_tuple(first.get("eval"))
        if ev is None:
            ev = eval_tuple(entry.get("eval"))
        if ev is None:
            continue
        if depth >= depth_of.get(pos, -1):
            depth_of[pos] = depth
            out[pos] = ev
    return out


def terminal_eval(board: chess.Board) -> tuple[int, int] | None:
    """Bewertung ohne Engine, wenn die Partie zu Ende ist (Weiß-Sicht)."""
    if board.is_checkmate():
        return 0, (-1 if board.turn == chess.WHITE else 1)
    if board.is_stalemate() or board.is_insufficient_material():
        return 0, 0
    return None


def bar_state(enabled: bool, blitz: bool = False, answer_open: bool = False) -> str:
    """Sichtbarkeit des Balkens.

    * per Menü aus oder im Blitz (60 Sekunden, nichts soll ablenken) -> aus
    * beim Üben, solange die Antwort noch offen ist -> grau (verrät nichts)
    * sonst -> Bewertung zeigen
    """
    if not enabled or blitz:
        return HIDDEN
    if answer_open:
        return BLANK
    return SHOW
