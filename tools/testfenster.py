#!/usr/bin/env python3
"""Testfenster aus dem Quellcode mit KOPIEN der Daten UND der PGN-Dateien.

Nur den Datenordner zu kopieren reicht nicht: ``settings.json`` zeigt auf die echten PGN-Dateien,
und der Editor schreibt dorthin zurück. Sprache, Farben und Zugangsschlüssel (Mac-Einstellungen)
bleiben die echten.

    python3 tools/testfenster.py            # Kopie anlegen und App starten
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REAL = Path.home() / "Library" / "Application Support" / "Opening Trainer"


def prepare(real_data: Path, dest: Path) -> Path:
    """Legt ``dest/daten`` und ``dest/pgn`` an und biegt alle PGN-Quellen auf die Kopien um."""
    data = dest / "daten"
    shutil.copytree(real_data, data)
    settings_path = data / "settings.json"
    if not settings_path.exists():
        return data
    settings = json.loads(settings_path.read_text(encoding="utf-8"))

    def copy(source: str, slot: str) -> str:
        src = Path(source).expanduser()
        target = dest / "pgn" / slot / src.name
        if not source or not src.exists():
            return ""
        target.parent.mkdir(parents=True, exist_ok=True)
        if src.is_dir():
            target.mkdir(exist_ok=True)
            for pgn in src.glob("*.pgn"):
                shutil.copy2(pgn, target / pgn.name)
        else:
            shutil.copy2(src, target)
        return str(target)

    copies = [copy(s, str(i)) for i, s in enumerate(settings.get("pgn_sources") or [])]
    settings["pgn_sources"] = [c for c in copies if c]
    for key in ("last_pgn_path", "last_pgn_folder"):     # alte Einzelfelder (Rückfall)
        if settings.get(key):
            settings[key] = copy(settings[key], key)
    settings_path.write_text(json.dumps(settings, ensure_ascii=False, indent=2), encoding="utf-8")
    return data


def main() -> None:
    dest = Path(tempfile.mkdtemp(prefix="ot-testfenster-"))
    data = prepare(REAL, dest)
    log = dest / "fenster.log"
    with log.open("w") as out:
        proc = subprocess.Popen([sys.executable, str(ROOT / "qt_main.py")], cwd=ROOT, stdout=out, stderr=out,
                                env={**os.environ, "OPENING_TRAINER_DATA_DIR": str(data)},
                                start_new_session=True)
    print(f"Testfenster PID {proc.pid} · Kopie: {dest}")


if __name__ == "__main__":
    main()
