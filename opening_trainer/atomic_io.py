"""Atomares Schreiben von Textdateien.

Erst in eine Temp-Datei IM SELBEN Ordner schreiben, durchsynchronisieren und dann
per ``os.replace`` an ihren Platz schieben (ein atomarer Rename auf einem Dateisystem).
So bleibt bei Absturz, Stromausfall oder voller Platte mitten im Schreiben die
bisherige Datei unversehrt — statt sie als halbe/leere Datei zu hinterlassen, aus der
die Stores dann kommentarlos einen LEEREN Speicher laden (= Datenverlust).
"""
from __future__ import annotations

import os
import tempfile
from pathlib import Path


def atomic_write_text(path: str | Path, text: str, encoding: str = "utf-8") -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(p.parent), prefix=p.name + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding=encoding) as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, p)                 # atomarer Austausch: die alte Datei bleibt bis hierher gültig
    except BaseException:
        try:
            os.unlink(tmp)                 # halbe Temp-Datei aufräumen, Original nie anfassen
        except OSError:
            pass
        raise


def keep_damaged_copy(path: str | Path) -> None:
    """Legt von einer unlesbaren Speicherdatei eine Kopie »<name>.defekt« daneben,
    bevor die App mit leerem Speicher weitermacht — so überschreibt das nächste
    Speichern die (evtl. noch rettbaren) Daten nicht ersatzlos. Fehler dabei werden
    geschluckt: die Sicherung darf den Start nie verhindern."""
    import shutil
    from datetime import datetime
    p = Path(path)
    target = p.with_name(p.name + ".defekt")
    try:
        if target.exists():
            if target.read_bytes() == p.read_bytes():
                return                       # dieselbe Sicherung liegt schon da
            # eine ältere Sicherung nie überschreiben — sie bekommt einen Zeitstempel,
            # die neueste liegt immer unter »….defekt«
            stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
            older = p.with_name(f"{p.name}.defekt-{stamp}")
            n = 1
            while older.exists():
                n += 1
                older = p.with_name(f"{p.name}.defekt-{stamp}-{n}")
            target.rename(older)
        shutil.copyfile(p, target)
    except OSError:
        pass


def read_json_object(path: str | Path) -> tuple[dict | None, bool]:
    """Liest eine JSON-Speicherdatei, die ein Objekt enthalten muss.

    Rückgabe ``(daten, beschädigt)``: fehlt die Datei → ``(None, False)``;
    unlesbar (kaputtes JSON, falsche Zeichenkodierung, kein Objekt) → ``(None, True)``."""
    import json
    p = Path(path)
    if not p.exists():
        return None, False
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):          # JSONDecodeError/UnicodeDecodeError sind ValueError
        return None, True
    if not isinstance(data, dict):
        return None, True
    return data, False


def entry_list(data: dict, key: str) -> tuple[list, bool]:
    """Die Liste ``data[key]``; fehlt sie → leer. Ist sie keine Liste → ``([], True)``."""
    raw = data.get(key, [])
    if not isinstance(raw, list):
        return [], True
    return raw, False


def finish_load(store, path: str | Path, damaged: bool):
    """Gemeinsamer Abschluss aller Speicher-Ladefunktionen: war die Datei (ganz oder
    in einzelnen Einträgen) beschädigt, eine Sicherungskopie »….defekt« ablegen und
    ``store.damaged = True`` setzen — die App zeigt dann beim Start einen Hinweis.
    So kann das nächste Speichern die alten Daten nie ersatzlos überschreiben."""
    if damaged:
        keep_damaged_copy(path)
        store.damaged = True
    return store
