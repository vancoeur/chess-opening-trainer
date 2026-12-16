"""Merkzettel »so sah alles beim letzten Abgleich PGN → Bäume aus«.

Der Abgleich liest alle PGN-Dateien ein und speichert die Bäume neu (bei großen Repertoires
mehrere Sekunden). Hat sich nichts geändert, ist sein Ergebnis identisch — dann entfällt er.
Im Zweifel (Zettel fehlt, unlesbar, irgendetwas anders) wird ganz normal abgeglichen.
"""
from __future__ import annotations

import hashlib
import json
import sys
from dataclasses import asdict
from pathlib import Path

from opening_trainer.atomic_io import atomic_write_text
from opening_trainer.pgn_errors import PgnIssue

FORMAT = 1


def _stat(path: Path) -> list:
    try:
        st = path.stat()
    except OSError:
        return [str(path), None]
    return [str(path), st.st_size, st.st_mtime_ns]


def _program_files() -> list:
    """Ändert sich das Programm (neuer Stand, neues Bundle), wird einmal neu abgeglichen."""
    if getattr(sys, "frozen", False):
        return [_stat(Path(sys.executable))]
    return [_stat(p) for p in sorted(Path(__file__).parent.glob("*.py"))]


def signature(sources, sides: dict, state_files) -> str:
    """``sources``: PGN-Dateien und -Ordner; ``state_files``: Dateien, die der Abgleich liest/schreibt."""
    pgns = []
    for src in sources:
        p = Path(src)
        files = sorted(f for f in p.glob("*.pgn") if f.is_file()) if p.is_dir() else [p]
        pgns.append([str(src), [_stat(f) for f in files]])
    data = [FORMAT, pgns, sorted((str(k), str(v)) for k, v in sides.items()),
            [_stat(Path(f)) for f in state_files], _program_files()]
    return hashlib.sha256(json.dumps(data).encode("utf-8")).hexdigest()


def load(path, sig: str) -> list | None:
    """Die beim letzten Abgleich gemeldeten PGN-Probleme — oder None: neu abgleichen."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        if data["signature"] != sig:
            return None
        return [PgnIssue(**i) for i in data["issues"]]
    except (OSError, ValueError, KeyError, TypeError):
        return None


def save(path, sig: str, issues) -> None:
    try:
        atomic_write_text(Path(path), json.dumps({"signature": sig, "issues": [asdict(i) for i in issues]},
                                                 ensure_ascii=False))
    except OSError:
        pass
