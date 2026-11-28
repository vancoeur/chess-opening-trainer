"""Zwischenspeicher für Stockfish-Ergebnisse je Stellung (rein, ohne Qt).

Die Repertoire-Prüfung läuft jede Variante von der Grundstellung bis zum Ende
durch. Varianten mit gemeinsamem Stamm (und Zugumstellungen) erreichen dieselben
Stellungen immer wieder — ohne Zwischenspeicher würde Stockfish sie jedes Mal neu
rechnen. Hier wird jedes Ergebnis EINMAL abgelegt und wiederverwendet; als Datei im
Datenordner gespeichert, setzt eine abgebrochene Prüfung beim nächsten Lauf dort
fort, wo sie aufgehört hat.

Schlüssel = Engine-Name + Suchtiefe + Stellung (EPD, also ohne Zugzähler). Ein
anderes Stockfish oder eine andere Tiefe ergibt einen anderen Schlüssel; alte
Einträge werden dann einfach nicht mehr benutzt. Werte immer aus Sicht der Seite,
die in der Stellung am Zug ist: ``cp`` in Centibauern, ``mate`` = Matt in N
(positiv: die ziehende Seite setzt matt, negativ: sie wird matt gesetzt).
"""
from __future__ import annotations

import json
from pathlib import Path

from opening_trainer.atomic_io import atomic_write_text

MAX_ENTRIES = 50_000        # Deckel, damit die Datei nicht unbegrenzt wächst
_SEP = "|"


def _key(engine_name: str, depth: int, epd: str) -> str:
    return f"{engine_name}{_SEP}{int(depth)}{_SEP}{epd}"


def _clean_eval(raw) -> dict | None:
    """Ein gespeicherter Wert {cp, mate} — oder None, wenn er unbrauchbar ist."""
    if not isinstance(raw, dict):
        return None
    try:
        cp = int(raw.get("cp", 0))
        mate = raw.get("mate")
        mate = int(mate) if mate is not None else None
    except (TypeError, ValueError):
        return None
    return {"cp": cp, "mate": mate}


class AnalysisCache:
    def __init__(self) -> None:
        self.entries: dict[str, dict] = {}
        self.hits = 0               # wie oft ein Ergebnis wiederverwendet wurde (für die Anzeige)

    # --- Zugriff ---------------------------------------------------------
    def best(self, engine_name: str, depth: int, epd: str) -> tuple[str, dict] | None:
        """(bester Zug als UCI, Bewertung) — oder None, wenn noch nicht berechnet."""
        entry = self.entries.get(_key(engine_name, depth, epd))
        if not entry or "best" not in entry:
            return None
        self.hits += 1
        return entry["best"], {"cp": entry["cp"], "mate": entry.get("mate")}

    def move(self, engine_name: str, depth: int, epd: str, move_uci: str) -> dict | None:
        """Bewertung nach genau diesem Zug — oder None."""
        entry = self.entries.get(_key(engine_name, depth, epd))
        if not entry:
            return None
        val = entry.get("moves", {}).get(move_uci)
        if val is None:
            return None
        self.hits += 1
        return dict(val)

    def put_best(self, engine_name: str, depth: int, epd: str, best_uci: str,
                 cp: int, mate: int | None) -> None:
        entry = self.entries.setdefault(_key(engine_name, depth, epd), {})
        entry.update({"best": best_uci, "cp": int(cp), "mate": mate})
        self._trim()

    def put_move(self, engine_name: str, depth: int, epd: str, move_uci: str,
                 cp: int, mate: int | None) -> None:
        entry = self.entries.setdefault(_key(engine_name, depth, epd), {})
        entry.setdefault("moves", {})[move_uci] = {"cp": int(cp), "mate": mate}
        self._trim()

    def _trim(self) -> None:
        overflow = len(self.entries) - MAX_ENTRIES
        if overflow > 0:                      # älteste Einträge zuerst raus
            for k in list(self.entries)[:overflow]:
                del self.entries[k]

    # --- Speichern / Laden -----------------------------------------------
    def to_dict(self) -> dict:
        return {"version": 1, "entries": self.entries}

    @classmethod
    def from_dict(cls, data) -> "AnalysisCache":
        cache = cls()
        entries = data.get("entries") if isinstance(data, dict) else None
        if not isinstance(entries, dict):
            return cache
        for key, raw in entries.items():
            if not isinstance(key, str) or not isinstance(raw, dict):
                continue
            entry: dict = {}
            if isinstance(raw.get("best"), str):
                ev = _clean_eval(raw)
                if ev is not None:
                    entry.update({"best": raw["best"], **ev})
            moves = raw.get("moves")
            if isinstance(moves, dict):
                clean = {m: ev for m, v in moves.items()
                         if isinstance(m, str) and (ev := _clean_eval(v)) is not None}
                if clean:
                    entry["moves"] = clean
            if entry:
                cache.entries[key] = entry
        cache._trim()
        return cache

    @classmethod
    def load(cls, path: str | Path) -> "AnalysisCache":
        """Ein kaputter oder fehlender Zwischenspeicher ist kein Problem: dann wird
        eben neu gerechnet (leerer Speicher statt Absturz)."""
        p = Path(path)
        if not p.exists():
            return cls()
        try:
            return cls.from_dict(json.loads(p.read_text(encoding="utf-8")))
        except (OSError, ValueError, UnicodeDecodeError):
            return cls()

    def save(self, path: str | Path) -> None:
        """Speichert atomar und FÜHRT ZUSAMMEN: was ein anderer gleichzeitiger Lauf
        (z. B. Partie-Analyse neben der Repertoire-Prüfung) schon geschrieben hat,
        bleibt erhalten; bei gleichem Schlüssel gewinnt der eigene, neuere Stand."""
        disk = AnalysisCache.load(path)
        for key, entry in self.entries.items():
            merged = disk.entries.get(key, {})
            moves = {**merged.get("moves", {}), **entry.get("moves", {})}
            merged = {**merged, **entry}
            if moves:
                merged["moves"] = moves
            disk.entries.pop(key, None)       # ans Ende: gilt als frisch beim Kürzen
            disk.entries[key] = merged
        disk._trim()
        self.entries = disk.entries
        atomic_write_text(path, json.dumps(disk.to_dict(), ensure_ascii=False))
