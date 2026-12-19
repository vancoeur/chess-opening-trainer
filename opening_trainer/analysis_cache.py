"""Zwischenspeicher für Stockfish-Ergebnisse je Stellung (rein, ohne Qt).

Die Repertoire-Prüfung läuft jede Variante von der Grundstellung bis zum Ende
durch. Varianten mit gemeinsamem Stamm (und Zugumstellungen) erreichen dieselben
Stellungen immer wieder — ohne Zwischenspeicher würde Stockfish sie jedes Mal neu
rechnen. Hier wird jedes Ergebnis EINMAL abgelegt und wiederverwendet; als Datei im
Datenordner gespeichert, setzt eine abgebrochene Prüfung beim nächsten Lauf dort
fort, wo sie aufgehört hat.

Schlüssel (Format 2) = Engine-Fingerabdruck (Name, Binärdatei, neuronales Netz,
ergebnisrelevante UCI-Optionen, MultiPV — ``engine_analysis.engine_fingerprint``)
+ Suchtiefe + Stellungsschlüssel (EPD + 50-Züge-Zähler,
``engine_analysis.position_key``). Analysiert wird die reine Stellung ohne
Zugverlauf, daher spielt der Weg dorthin keine Rolle. Bewertungen werden in
Weiß-Sicht gespeichert (``engine_eval.Evaluation.to_dict``).
"""
from __future__ import annotations

import json
from pathlib import Path

from opening_trainer.atomic_io import atomic_write_text

MAX_ENTRIES = 50_000        # Deckel, damit die Datei nicht unbegrenzt wächst
FORMAT_VERSION = 2          # v1-Einträge (Schlüssel ohne 50-Züge-Zähler/Netz/Optionen) gelten nicht mehr
_SEP = "|"


def _key(engine_id: str, depth: int, pos_key: str) -> str:
    return f"{engine_id}{_SEP}{int(depth)}{_SEP}{pos_key}"


def _clean_eval(raw) -> dict | None:
    """Gespeicherte Bewertung (Weiß-Sicht): {"cp": n} oder {"mate": n, "winning": b}."""
    if not isinstance(raw, dict):
        return None
    try:
        if "mate" in raw:
            return {"mate": int(raw["mate"]), "winning": bool(raw.get("winning", False))}
        return {"cp": int(raw["cp"])}
    except (KeyError, TypeError, ValueError):
        return None


def cached_position_keys(cache, depth: int, multipv: int | None = None, clear_hash: bool | None = None,
                         engine_ids=None) -> set:
    """Stellungsschlüssel mit vollständiger Analyse bei dieser Tiefe oder tiefer. ``engine_ids`` =
    Kennungen, unter denen der Lauf sucht (None = unbekannt, dann zählt jede)."""
    out = set()
    for k, entry in cache.entries.items():
        parts = k.split(_SEP, 2)
        if len(parts) == 3 and parts[1].isdigit() and int(parts[1]) >= int(depth) \
                and (engine_ids is None or parts[0] in engine_ids):
            a = entry.get("analysis") if isinstance(entry, dict) else None
            if isinstance(a, dict) and a.get("complete") \
                    and (multipv is None or a.get("multipv", multipv) == multipv) \
                    and (clear_hash is None or bool(a.get("hash_cleared")) == clear_hash):
                out.add(parts[2])
    return out


class AnalysisCache:
    """Nur VOLLSTÄNDIGE Analysen gehören hier hinein (Aufrufer prüft das vor
    ``put_*``). Schlüssel = Engine-Fingerabdruck (Name, Binärdatei, Netz,
    Optionen, MultiPV) + Suchtiefe + Stellungsschlüssel (EPD + 50-Züge-Zähler)."""

    def __init__(self) -> None:
        self.entries: dict[str, dict] = {}
        self._depths: tuple = (-1, [])
        self.hits = 0               # wie oft ein Ergebnis wiederverwendet wurde (für die Anzeige)

    # --- Zugriff ---------------------------------------------------------
    def best(self, engine_id: str, depth: int, pos_key: str) -> tuple[str, dict] | None:
        """(bester Zug als UCI, Bewertung Weiß-Sicht als dict) — oder None."""
        entry = self.entries.get(_key(engine_id, depth, pos_key))
        if not entry or "best" not in entry or "eval" not in entry:
            return None
        self.hits += 1
        return entry["best"], dict(entry["eval"])

    def move(self, engine_id: str, depth: int, pos_key: str, move_uci: str) -> dict | None:
        """Bewertung (Weiß-Sicht) nach genau diesem Zug — oder None."""
        entry = self.entries.get(_key(engine_id, depth, pos_key))
        if not entry:
            return None
        val = entry.get("moves", {}).get(move_uci)
        if val is None:
            return None
        self.hits += 1
        return dict(val)

    def put_best(self, engine_id: str, depth: int, pos_key: str, best_uci: str, ev: dict) -> None:
        entry = self.entries.setdefault(_key(engine_id, depth, pos_key), {})
        entry.update({"best": best_uci, "eval": dict(ev)})
        self._trim()

    def put_move(self, engine_id: str, depth: int, pos_key: str, move_uci: str, ev: dict) -> None:
        entry = self.entries.setdefault(_key(engine_id, depth, pos_key), {})
        entry.setdefault("moves", {})[move_uci] = dict(ev)
        self._trim()

    # --- vollständige MultiPV-Analysen (Theorie-Modus) ----------------------
    def analysis(self, engine_id: str, depth: int, pos_key: str) -> dict | None:
        """Gespeicherte VOLLSTÄNDIGE ``PositionAnalysis`` (als dict) oder None. Eine tiefere Analyse
        derselben Engine gilt auch: genauer ist nie ein Grund, flacher neu zu rechnen."""
        for d in [int(depth)] + self._deeper(int(depth)):
            data = (self.entries.get(_key(engine_id, d, pos_key)) or {}).get("analysis")
            if isinstance(data, dict) and data.get("complete"):
                self.hits += 1
                return data
        return None

    def _deeper(self, depth: int) -> list[int]:
        """Vorhandene größere Suchtiefen, die tiefste zuerst."""
        if len(self.entries) != self._depths[0]:
            found = {k.split(_SEP, 2)[1] for k in self.entries if k.count(_SEP) >= 2}
            self._depths = (len(self.entries), sorted((int(x) for x in found if x.isdigit()), reverse=True))
        return [d for d in self._depths[1] if d > depth]

    def put_analysis(self, engine_id: str, depth: int, pos_key: str, analysis: dict) -> bool:
        """Legt eine Analyse NUR ab, wenn sie vollständig ist. Rückgabe: abgelegt?"""
        if not isinstance(analysis, dict) or not analysis.get("complete"):
            return False
        entry = self.entries.setdefault(_key(engine_id, depth, pos_key), {})
        entry["analysis"] = analysis
        if int(depth) not in self._depths[1]:
            self._depths = (-1, [])
        self._trim()
        return True

    def root_move(self, engine_id: str, depth: int, pos_key: str, move_uci: str) -> dict | None:
        """Per root_moves gerechneter Einzelzug (Candidate-dict) oder None."""
        entry = self.entries.get(_key(engine_id, depth, pos_key))
        val = (entry or {}).get("root_moves", {}).get(move_uci)
        if val is None:
            return None
        self.hits += 1
        return val

    def put_root_move(self, engine_id: str, depth: int, pos_key: str, move_uci: str,
                      candidate: dict, complete: bool) -> bool:
        if not complete:
            return False
        entry = self.entries.setdefault(_key(engine_id, depth, pos_key), {})
        entry.setdefault("root_moves", {})[move_uci] = candidate
        self._trim()
        return True

    def _trim(self) -> None:
        overflow = len(self.entries) - MAX_ENTRIES
        if overflow > 0:                      # älteste Einträge zuerst raus
            for k in list(self.entries)[:overflow]:
                del self.entries[k]

    # --- Speichern / Laden -----------------------------------------------
    def to_dict(self) -> dict:
        return {"version": FORMAT_VERSION, "entries": self.entries}

    @classmethod
    def from_dict(cls, data) -> "AnalysisCache":
        cache = cls()
        if not isinstance(data, dict) or data.get("version") != FORMAT_VERSION:
            return cache                      # altes/fremdes Format: neu rechnen statt falsch wiederverwenden
        entries = data.get("entries")
        if not isinstance(entries, dict):
            return cache
        for key, raw in entries.items():
            if not isinstance(key, str) or not isinstance(raw, dict):
                continue
            entry: dict = {}
            ev = _clean_eval(raw.get("eval"))
            if isinstance(raw.get("best"), str) and ev is not None:
                entry.update({"best": raw["best"], "eval": ev})
            moves = raw.get("moves")
            if isinstance(moves, dict):
                clean = {m: e for m, v in moves.items()
                         if isinstance(m, str) and (e := _clean_eval(v)) is not None}
                if clean:
                    entry["moves"] = clean
            if isinstance(raw.get("analysis"), dict) and raw["analysis"].get("complete"):
                entry["analysis"] = raw["analysis"]
            if isinstance(raw.get("root_moves"), dict):
                entry["root_moves"] = {m: v for m, v in raw["root_moves"].items()
                                       if isinstance(m, str) and isinstance(v, dict)}
            if entry:
                cache.entries[key] = entry
        cache._trim()
        return cache

    damaged = False      # True, wenn die Datei beim Laden unlesbar war

    @staticmethod
    def looks_truncated(path: str | Path) -> bool:
        """Schnelle Startprüfung ohne die (große) Datei zu parsen: eine abgeschnittene
        JSON-Datei endet nicht mit »}«."""
        p = Path(path)
        try:
            if not p.exists() or p.stat().st_size == 0:
                return p.exists()
            with open(p, "rb") as fh:
                fh.seek(max(0, p.stat().st_size - 64))
                return not fh.read().rstrip().endswith(b"}")
        except OSError:
            return False

    @classmethod
    def load(cls, path: str | Path) -> "AnalysisCache":
        """Ein kaputter, alter oder fehlender Zwischenspeicher ist kein Problem:
        dann wird eben neu gerechnet (leerer Speicher statt Absturz)."""
        p = Path(path)
        if not p.exists():
            return cls()
        try:
            return cls.from_dict(json.loads(p.read_text(encoding="utf-8")))
        except (OSError, ValueError, UnicodeDecodeError):
            # Unlesbar: vorher eine Kopie »….defekt« ablegen — sonst überschreibt das
            # nächste Speichern Stunden an Rechenarbeit ersatzlos.
            from opening_trainer.atomic_io import keep_damaged_copy
            try:
                keep_damaged_copy(p)
            except OSError:
                pass
            cache = cls()
            cache.damaged = True
            return cache

    def save(self, path: str | Path) -> None:
        """Speichert atomar und FÜHRT ZUSAMMEN: was ein anderer gleichzeitiger Lauf
        (z. B. Partie-Analyse neben der Repertoire-Prüfung) schon geschrieben hat,
        bleibt erhalten; bei gleichem Schlüssel gewinnt der eigene, neuere Stand."""
        disk = AnalysisCache.load(path)
        for key, entry in self.entries.items():
            merged = disk.entries.get(key, {})
            moves = {**merged.get("moves", {}), **entry.get("moves", {})}
            roots = {**merged.get("root_moves", {}), **entry.get("root_moves", {})}
            merged = {**merged, **entry}
            if moves:
                merged["moves"] = moves
            if roots:
                merged["root_moves"] = roots
            disk.entries.pop(key, None)       # ans Ende: gilt als frisch beim Kürzen
            disk.entries[key] = merged
        disk._trim()
        self.entries = disk.entries
        atomic_write_text(path, json.dumps(disk.to_dict(), ensure_ascii=False))
