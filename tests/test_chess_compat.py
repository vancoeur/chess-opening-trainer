"""Eine weggeworfene, hängende Engine darf keinen Hintergrund-Faden zurücklassen
(python-chess 1.11.2 + Python 3.14: InvalidStateError beim Aufräumen; die
Testreihe beendete sich deshalb nicht — 2026-12-09)."""
import sys
import threading
import time

import chess
import chess.engine

import opening_trainer  # noqa: F401  — installiert die Absicherung

_FAKE = '''#!{py}
import sys
for line in sys.stdin:
    c = line.strip()
    if c == "uci": print("id name Fake\\nuciok", flush=True)
    elif c == "isready": print("readyok", flush=True)
    elif c == "quit": sys.exit(0)
'''


def test_dropped_hanging_engine_leaves_no_thread(tmp_path):
    f = tmp_path / "fake_sf.py"
    f.write_text(_FAKE.format(py=sys.executable))
    f.chmod(0o755)
    eng = chess.engine.SimpleEngine.popen_uci(str(f), timeout=0.5)
    name = f"SimpleEngine (pid={eng.transport.get_pid()})"
    try:
        eng.analyse(chess.Board(), chess.engine.Limit(time=0.1))
    except Exception:  # noqa: BLE001 — Zeitgrenze erwartet
        pass
    eng.close()
    end = time.monotonic() + 5
    while time.monotonic() < end and any(t.name == name for t in threading.enumerate()):
        time.sleep(0.05)
    assert not any(t.name == name for t in threading.enumerate())
