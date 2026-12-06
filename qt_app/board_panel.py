"""Brett-Rahmen für ALLE Bretter: Bewertungsbalken links, Drehknopf darunter.

* ``BoardPanel`` setzt ein vorhandenes ``BoardView`` zusammen mit einer
  ``EvalBar`` und einem Drehknopf ins Layout. Der Balken dreht mit dem Brett mit.
* ``EvalService`` liefert die Bewertungen für alle Bretter über EINE eigene
  Stockfish-Instanz im Hintergrund:
    - gerechnet wird nur für Bretter, die gerade SICHTBAR sind, und immer nur die
      zuletzt gezeigte Stellung (schnelles Durchklicken staut keine Rechnungen auf);
    - Stellungen, die die Theorieanalyse schon gründlich gerechnet hat, kommen
      sofort aus deren Speicher (``analysis_cache.json``), ohne neue Rechnung;
    - einmal gerechnete Stellungen merkt er sich für die Sitzung.
* Sichtbarkeit je Brett: ``set_state(SHOW|BLANK|HIDDEN)`` (siehe
  ``opening_trainer.eval_lookup.bar_state``) — beim Üben grau, solange die Antwort
  offen ist, im Blitz aus.
"""
from __future__ import annotations

import atexit
import json
import weakref
from pathlib import Path

import chess
from PySide6 import QtCore, QtWidgets

from opening_trainer.eval_lookup import BLANK, HIDDEN, SHOW, evals_from_cache_entries, terminal_eval
from qt_app.board_view import BoardView, EvalBar
from qt_app.i18n import t

EVAL_DEPTH = 12          # kurze Rechnung: Orientierung, nicht Theorie (die rechnet gründlich)
EVAL_MAX_SECONDS = 3.0   # Obergrenze je Stellung; mit python-chess' Zeitpuffer hängt nie etwas ewig
MAX_RESTARTS = 3         # so oft wird eine abgestürzte/hängende Engine neu gestartet
_DEBOUNCE_MS = 120       # erst rechnen, wenn die Stellung kurz stehen bleibt
_MAX_KNOWN = 20_000


def pos_key(board: chess.Board) -> str:
    """Gleicher Stellungsschlüssel wie die Theorieanalyse (``engine_analysis.position_key``)."""
    return f"{board.epd()} hmc{board.halfmove_clock}"


class _EvalWorker(QtCore.QObject):
    """Rechnet im Hintergrund-Thread mit eigener Stockfish-Instanz."""

    evaluated = QtCore.Signal(str, int, int)   # key, cp (Weiß), mate
    failed = QtCore.Signal(str)                # key

    def __init__(self, depth: int = EVAL_DEPTH, max_seconds: float = EVAL_MAX_SECONDS,
                 engine_timeout: float = 10.0) -> None:
        super().__init__()
        self._depth = depth
        self._max_seconds = max_seconds
        self._engine_timeout = engine_timeout
        self._engine = None
        self._broken = False
        self._restarts = 0
        self.closing = False          # vom Haupt-Thread gesetzt: keine neue Engine mehr starten

    def _start_engine(self):
        if self._engine is None and not self._broken and not self.closing:
            import chess.engine
            from qt_app.engine import find_stockfish
            sf = find_stockfish()
            if sf is None:
                self._broken = True
                return None
            try:
                self._engine = chess.engine.SimpleEngine.popen_uci(str(sf), timeout=self._engine_timeout)
            except Exception:  # noqa: BLE001
                self._broken = True
                return None
        return self._engine

    @QtCore.Slot(str, str)
    def evaluate(self, key: str, fen: str) -> None:
        import chess.engine
        engine = self._start_engine()
        if engine is None:
            self.failed.emit(key)
            return
        try:
            info = engine.analyse(chess.Board(fen),
                                  chess.engine.Limit(depth=self._depth, time=self._max_seconds))
            score = info["score"].white()
            mate = score.mate() or 0
            cp = 0 if mate else (score.score() or 0)
            self.evaluated.emit(key, int(cp), int(mate))
        except Exception as exc:  # noqa: BLE001
            if self._engine_is_dead(exc):
                self._drop_engine()
            self.failed.emit(key)

    @staticmethod
    def _engine_is_dead(exc: Exception) -> bool:
        """Abgestürzt oder hängt (Zeitgrenze überschritten) — nicht bloß eine
        ungültige Stellung."""
        import asyncio
        import concurrent.futures
        import chess.engine
        return isinstance(exc, (chess.engine.EngineTerminatedError, asyncio.TimeoutError,
                                concurrent.futures.TimeoutError, TimeoutError))

    def _drop_engine(self) -> None:
        """Tote Engine wegwerfen; beim nächsten Mal neu starten — höchstens
        ``MAX_RESTARTS``-mal, danach bleibt der Balken für diese Sitzung leer."""
        eng, self._engine = self._engine, None
        if eng is not None:
            try:
                eng.close()
            except Exception:  # noqa: BLE001
                pass
        self._restarts += 1
        if self._restarts > MAX_RESTARTS:
            self._broken = True

    @QtCore.Slot()
    def shutdown(self) -> None:
        if self._engine is not None:
            try:
                self._engine.quit()
            except Exception:  # noqa: BLE001
                pass
            self._engine = None


_LIVE_SERVICES: "weakref.WeakSet" = weakref.WeakSet()


@atexit.register
def _shutdown_all_services() -> None:
    """Programmende ohne geordnetes Schließen (z. B. Testlauf): laufende Rechen-
    Threads beenden — ein noch laufender QThread bricht sonst das Programm ab."""
    for svc in list(_LIVE_SERVICES):
        try:
            svc.shutdown()
        except Exception:  # noqa: BLE001
            pass


class EvalService(QtCore.QObject):
    """Gemeinsamer Bewertungsdienst aller Bretter (lebt im Haupt-Thread)."""

    _requested = QtCore.Signal(str, str)

    def __init__(self, parent=None, cache_path=None, enabled: bool = True,
                 worker_factory=None) -> None:
        super().__init__(parent)
        self.enabled = bool(enabled)
        self._cache_path = Path(cache_path) if cache_path else None
        self._cache_mtime = None
        self._from_theory: dict[str, tuple[int, int]] = {}
        self._known: dict[str, tuple[int, int]] = {}
        self._panels: list = []
        self._worker_factory = worker_factory or _EvalWorker
        self._thread = None
        self._worker = None
        self._busy = False
        self._wanted: tuple[str, str] | None = None
        self.engine_requests = 0          # für Tests/Diagnose: wie oft wirklich gerechnet wurde
        _LIVE_SERVICES.add(self)

    # --- Bretter ------------------------------------------------------------
    def register(self, panel) -> None:
        self._panels = self._live_panels()     # Bretter einer alten Oberfläche (Sprachwechsel) abmelden
        self._panels.append(panel)

    def _live_panels(self) -> list:
        """Nur Bretter, deren Qt-Objekt noch existiert — nach einem Sprachwechsel
        sind die alten gelöscht; ein Aufruf auf sie bräche die Verteilung ab."""
        from shiboken6 import isValid
        out = []
        for p in self._panels:
            try:
                if isValid(p) and (getattr(p, "bar", None) is None or isValid(p.bar)):
                    out.append(p)
            except TypeError:
                out.append(p)                  # kein Qt-Objekt (Tests) -> behalten
        return out

    def set_enabled(self, on: bool) -> None:
        self.enabled = bool(on)
        self._panels = self._live_panels()
        for p in self._panels:
            p.refresh()

    # --- Nachschlagen --------------------------------------------------------
    def _theory_evals(self) -> dict:
        p = self._cache_path
        if p is None:
            return self._from_theory
        try:
            mtime = p.stat().st_mtime
        except OSError:
            return self._from_theory
        if mtime != self._cache_mtime:
            self._cache_mtime = mtime
            try:
                data = json.loads(p.read_text(encoding="utf-8"))
                self._from_theory = evals_from_cache_entries(
                    data.get("entries", {}) if isinstance(data, dict) else {})
            except Exception:  # noqa: BLE001  (kaputte/halbe Datei: einfach ohne)
                self._from_theory = {}
        return self._from_theory

    def lookup(self, board: chess.Board) -> tuple[int, int] | None:
        key = pos_key(board)
        hit = self._theory_evals().get(key) or self._known.get(key)
        if hit is not None:
            return hit
        return terminal_eval(board)

    # --- Rechnen -------------------------------------------------------------
    def request(self, board: chess.Board) -> None:
        """Nur die zuletzt angefragte Stellung wird gerechnet."""
        if not self.enabled:
            return
        key = pos_key(board)
        if self.lookup(board) is not None:
            self._deliver(key, *self.lookup(board))
            return
        self._wanted = (key, board.fen())
        if not self._busy:
            self._send_next()

    def _ensure_worker(self) -> None:
        if self._worker is not None:
            return
        self._worker = self._worker_factory()
        if isinstance(self._worker, QtCore.QObject) and self._worker_factory is _EvalWorker:
            self._thread = QtCore.QThread(self)
            self._worker.moveToThread(self._thread)
            self._thread.start()
        self._requested.connect(self._worker.evaluate)
        self._worker.evaluated.connect(self._on_evaluated)
        self._worker.failed.connect(self._on_failed)

    def _send_next(self) -> None:
        if self._wanted is None:
            return
        key, fen = self._wanted
        self._wanted = None
        if key in self._known:
            self._deliver(key, *self._known[key])
            self._send_next()
            return
        self._ensure_worker()
        self._busy = True
        self.engine_requests += 1
        self._requested.emit(key, fen)

    def _on_evaluated(self, key: str, cp: int, mate: int) -> None:
        self._busy = False
        if len(self._known) >= _MAX_KNOWN:
            self._known.clear()
        self._known[key] = (cp, mate)
        self._deliver(key, cp, mate)
        self._send_next()

    def _on_failed(self, _key: str) -> None:
        self._busy = False
        self._send_next()

    @staticmethod
    def _kill_engine(worker) -> None:
        eng = getattr(worker, "_engine", None)
        if eng is None:
            return
        worker._engine = None
        try:
            eng.close()
        except Exception:  # noqa: BLE001
            pass

    def _deliver(self, key: str, cp: int, mate: int) -> None:
        self._panels = self._live_panels()
        for p in self._panels:
            p.receive(key, cp, mate)

    def shutdown(self) -> None:
        """Beim Programmende: nie auf eine (evtl. hängende) Rechnung warten.

        Die Engine wird vom Haupt-Thread aus sofort beendet (``close`` bricht eine
        laufende Rechnung ab), dann der Thread mit Zeitgrenze gestoppt. Früher
        wartete ein blockierender Aufruf auf das Ende der Rechnung — bei einer
        hängenden Engine fror damit das Beenden der App ein."""
        if self._worker is not None and self._thread is not None:
            worker = self._worker
            worker.closing = True
            self._kill_engine(worker)
            self._thread.quit()
            if not self._thread.wait(3000):
                self._thread.terminate()
                self._thread.wait(1000)
            self._kill_engine(worker)        # falls der Thread sie gerade noch gestartet hatte
            self._thread = None
        elif self._worker is not None and hasattr(self._worker, "shutdown"):
            self._worker.shutdown()
        self._worker = None


class BoardPanel(QtWidgets.QWidget):
    """Brett + Bewertungsbalken (links, bündig mit dem 8×8-Feld) + Drehknopf."""

    def __init__(self, board: BoardView, service: EvalService | None = None,
                 eval_bar: EvalBar | None = None, bar_width: int = 28) -> None:
        super().__init__()
        self.board = board
        self.service = service
        # Eigener Balken mit eigener Rechnung (»Gegen Stockfish«): Werte setzt die Seite selbst.
        self._external = eval_bar is not None
        self.bar = eval_bar or EvalBar(height=board.board_pixels(), width=bar_width)
        self._state = SHOW
        self._key = None
        lay = QtWidgets.QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)
        col = QtWidgets.QVBoxLayout()
        col.setContentsMargins(0, board.board_offset(), 0, 0)
        col.setSpacing(6)
        col.addWidget(self.bar, 0, QtCore.Qt.AlignHCenter)
        self.flip_btn = QtWidgets.QPushButton("⇅")
        self.flip_btn.setObjectName("boardflip")
        side = max(24, self.bar.width())
        self.flip_btn.setFixedSize(side, side)
        self.flip_btn.setFocusPolicy(QtCore.Qt.NoFocus)
        self.flip_btn.setToolTip(t("Brett drehen", "Flip board"))
        self.flip_btn.setAccessibleName(t("Brett drehen", "Flip board"))
        self.flip_btn.clicked.connect(board.toggle_flip)
        col.addWidget(self.flip_btn, 0, QtCore.Qt.AlignHCenter)
        col.addStretch(1)
        lay.addLayout(col)
        lay.addWidget(board, 0, QtCore.Qt.AlignTop)
        # Rahmen nimmt höchstens so viel Platz wie das Brett will (Balken bleibt dicht
        # am Brett), darf aber schrumpfen, wenn das Fenster klein ist.
        self.setSizePolicy(QtWidgets.QSizePolicy.Maximum, QtWidgets.QSizePolicy.Maximum)
        # Balkenhöhe folgt dem Brett (auch beim eigenen Balken von »Gegen Stockfish«).
        min_px = board.minimumSizeHint().height() - 2 * board.board_offset()
        if hasattr(self.bar, "set_board_height"):
            self.bar.set_board_height(board.board_pixels(), min_px)
            board.squareSizeChanged.connect(
                lambda _s: self.bar.set_board_height(board.board_pixels(), min_px))
        # Ohne Balken soll das Brett nicht seitlich springen: Platz bleibt reserviert.
        sp = self.bar.sizePolicy()
        sp.setRetainSizeWhenHidden(True)
        self.bar.setSizePolicy(sp)
        self._timer = QtCore.QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(_DEBOUNCE_MS)
        self._timer.timeout.connect(self._ask)
        board.flippedChanged.connect(self.bar.set_flipped)
        board.positionChanged.connect(self.refresh)
        self.bar.set_flipped(board.is_flipped())
        if service is not None:
            service.register(self)
        self._apply_visibility()

    # --- Zustand -------------------------------------------------------------
    def state(self) -> str:
        return self._state

    def set_state(self, state: str) -> None:
        if state not in (SHOW, BLANK, HIDDEN):
            state = SHOW
        if state != self._state:
            self._state = state
            self.refresh()

    def _enabled(self) -> bool:
        return self.service.enabled if self.service is not None else True

    def _apply_visibility(self) -> None:
        self.bar.setVisible(self._enabled() and self._state != HIDDEN)

    def refresh(self) -> None:
        """Neue Stellung oder neuer Zustand: Balken passend füllen/leeren."""
        self._apply_visibility()
        if self._external:
            if self._state == BLANK:
                self.bar.clear()
            return
        self._key = pos_key(self.board.board)
        if not self._enabled() or self._state != SHOW or self.service is None:
            self.bar.clear()
            self._timer.stop()
            return
        hit = self.service.lookup(self.board.board)
        if hit is not None:
            self.bar.set_eval(*hit)
            return
        self.bar.clear()
        self._timer.start()

    def _ask(self) -> None:
        if (self.service is not None and self._state == SHOW and self._enabled()
                and self.isVisible()):
            self.service.request(self.board.board)

    def receive(self, key: str, cp: int, mate: int) -> None:
        if self._external or key != self._key:
            return
        if self._state == SHOW and self._enabled():
            self.bar.set_eval(cp, mate)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        if not self._external and self._state == SHOW and self.bar.isVisible():
            self.refresh()          # Seite wieder sichtbar -> fehlende Bewertung nachholen
