"""Bewertungsbalken: eine hängende oder abstürzende Engine legt die App nicht lahm.

Regression (Red-Team 2026-12-05):
* Antwortete Stockfish auf »go« nie, fror das Beenden der App ein (blockierender
  Aufruf wartete ohne Zeitgrenze auf die Rechnung).
* Stürzte Stockfish ab, blieb der Balken für die ganze Sitzung leer (tote Engine
  wurde nie ersetzt).
Geprüft mit kleinen Schein-Engines (Python-Skripte, die UCI nur vortäuschen).
"""
import os
import sys
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import chess  # noqa: E402
from PySide6 import QtCore, QtWidgets  # noqa: E402

import qt_app.board_panel as bp  # noqa: E402
import qt_app.engine as qe  # noqa: E402

_app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

_FAKE = '''#!{py}
import sys
for line in sys.stdin:
    c = line.strip()
    if c == "uci": print("id name Fake\\nuciok", flush=True)
    elif c == "isready": print("readyok", flush=True)
    elif c.startswith("go"): {on_go}
    elif c == "quit": sys.exit(0)
'''


def _fake_engine(tmp_path, monkeypatch, on_go):
    f = tmp_path / "fake_sf.py"
    f.write_text(_FAKE.format(py=sys.executable, on_go=on_go))
    f.chmod(0o755)
    monkeypatch.setattr(qe, "find_stockfish", lambda: f)
    return f


def _collect(worker):
    got = {"ok": [], "failed": []}
    worker.evaluated.connect(lambda k, cp, m: got["ok"].append(k))
    worker.failed.connect(lambda k: got["failed"].append(k))
    return got


def test_hanging_engine_times_out_and_is_replaced(tmp_path, monkeypatch):
    _fake_engine(tmp_path, monkeypatch, "pass   # antwortet nie")
    w = bp._EvalWorker(max_seconds=0.2, engine_timeout=0.5)
    got = _collect(w)
    t0 = time.monotonic()
    w.evaluate("k", chess.Board().fen())
    assert time.monotonic() - t0 < 5
    assert got["failed"] == ["k"]
    assert w._engine is None and w._restarts == 1 and not w._broken


def test_crashing_engine_is_restarted_then_given_up(tmp_path, monkeypatch):
    _fake_engine(tmp_path, monkeypatch, "sys.exit(1)   # stürzt ab")
    w = bp._EvalWorker(max_seconds=0.2, engine_timeout=2.0)
    got = _collect(w)
    for i in range(bp.MAX_RESTARTS + 1):
        w.evaluate(f"k{i}", chess.Board().fen())
    assert len(got["failed"]) == bp.MAX_RESTARTS + 1
    assert w._broken                      # nach MAX_RESTARTS Neustarts: aufgeben, nicht endlos


def test_shutdown_does_not_wait_for_hanging_engine(tmp_path, monkeypatch):
    _fake_engine(tmp_path, monkeypatch, "pass   # antwortet nie")
    svc = bp.EvalService(enabled=True)
    b = chess.Board()
    b.push_san("h4")
    svc.request(b)
    end = time.monotonic() + 1.0
    while time.monotonic() < end:          # Worker hat die (hängende) Rechnung begonnen
        _app.processEvents()
        time.sleep(0.02)
    assert svc._busy
    t0 = time.monotonic()
    svc.shutdown()
    assert time.monotonic() - t0 < 5       # früher: blieb für immer hängen
    assert svc._thread is None
