"""Hintergrund-Prüfung der Befunde (``opening_trainer.finding_check``): eine nach der anderen, gemerkt."""
from __future__ import annotations

import time
from dataclasses import asdict
from functools import lru_cache

import chess
from PySide6 import QtCore

from opening_trainer import finding_check as fc
from opening_trainer import proposals as pr


@lru_cache(maxsize=4096)
def _epd(fen: str) -> str:
    return chess.Board(fen).epd()


class FindingChecker(QtCore.QObject):
    changed = QtCore.Signal()               # ein Ergebnis ist da
    stepped = QtCore.Signal()

    def __init__(self, center) -> None:
        super().__init__(center)
        self.center = center
        self.settings = fc.Settings()
        self.store = fc.CheckStore.load(self.path())
        self.failed: dict[str, str] = {}
        self._queue: list[tuple] = []
        self._wanted: list[tuple] = []
        self._thread = self._worker = self._engine = self._job = None
        self.running: str | None = None
        self.step = 0
        self.busy = lambda: False           # läuft gerade die Theorieanalyse?
        self._timer = QtCore.QTimer(self)
        self._timer.setInterval(3000)
        self._timer.timeout.connect(self._next)

    def path(self):
        return self.center._data_dir() / fc.FILE_NAME

    def result(self, fen: str, old_uci: str) -> dict | None:
        x = self.store.items.get(self.key(fen, old_uci))
        if x is not None and x.get("games") is None:            # ohne Meisterdaten geprüft
            token = bool(getattr(self.center.win, "_lichess_token", "") or self.center.masters_override)
            if token and not x.get("had_token"):
                return None                                     # Token ist jetzt da: gleich nachholen
            if not token and x.get("settings") == asdict(self.settings):
                return x                                        # ohne Token brächte Nachrechnen nichts Neues
        return self.store.get(_epd(fen), old_uci, self.settings)

    def want(self, jobs=None) -> None:
        """Diese Befunde prüfen: [(fen, dein Zug, Kandidaten)], wichtigste zuerst. Ohne Angabe bleiben
        die zuletzt verlangten."""
        if jobs is not None:
            self._wanted = list(jobs)
        jobs = list(self._wanted)
        active = self.running if self._job is not None else None      # unterbrochen = muss wieder in die Reihe
        for x in self.center.store.open_items():      # auch schon gespeicherte Vorschläge prüfen
            if not x.get("instructional"):
                jobs.append((pr.board_after(x["path_uci"]).fen(), x["old_uci"], [x["new_uci"]]))
        seen = set()
        jobs = [j for j in jobs if not (self.key(j[0], j[1]) in seen or seen.add(self.key(j[0], j[1])))]
        jobs = [j for j in jobs if self.key(j[0], j[1]) not in self.failed and self.key(j[0], j[1]) != active]
        done = {self.key(f, o): self.result(f, o) for f, o, _c in jobs}
        self._queue = [j for j in jobs if done[self.key(j[0], j[1])] is None]
        # ältere Ergebnisse kennen nur 6 Züge der Fortsetzung: zuletzt nachrechnen, solange gilt das alte weiter
        self._queue += [j for j in jobs if (done[self.key(j[0], j[1])] or {"line_plies": 1}).get("line_plies") is None]
        self._next()

    @staticmethod
    def key(fen: str, old_uci: str) -> str:
        return fc.key(_epd(fen), old_uci)

    def waiting(self) -> int:
        return len(self._queue) + (self.running is not None)

    def _next(self) -> None:
        if self._thread is not None or getattr(self.center.win, "_threads_stopped", False) or not self._queue:
            self._timer.stop()
            return
        if self.busy() or self.center.running_id is not None:
            self._timer.start()             # Analyse und gespeicherte Vorschläge haben Vorrang
            return
        self._timer.stop()
        self._job = fen, old, cands = self._queue.pop(0)
        self.running, self.step = self.key(fen, old), 0
        s, center, color = self.settings, self.center, chess.Board(fen).turn

        token = bool(getattr(center.win, "_lichess_token", "") or center.masters_override)

        def job(should_stop, progress):
            masters, store_fresh = center._masters_fn()      # hier, nicht im Fenster: lädt eine große Datei
            eng, adapter, close = center.open_engine(color)
            self._engine = eng
            try:
                return {**fc.check(fen, old, cands, adapter, masters, s, should_stop, progress), "had_token": token}
            finally:
                self._engine = None
                store_fresh()
                close()
        from qt_app.proposals_ui import _Worker
        self._thread = QtCore.QThread(self)
        self._worker = _Worker(self.running, job)
        self._worker.moveToThread(self._thread)
        self._thread.started.connect(self._worker.run)
        self._worker.finished.connect(self._done)
        self._worker.failed.connect(self._fail)
        self._worker.progress.connect(self._progress)
        self._thread.start()

    def _progress(self, _k: str, n: int) -> None:
        if n >= self.step + 5 or n < self.step:
            self.step = n
            self.stepped.emit()

    def _teardown(self) -> None:
        if self._thread is not None:
            self._thread.quit()
            self._thread.wait(5000)
        self._thread = self._worker = None
        self.running = None

    def _halt(self) -> None:
        """Laufende Rechnung sofort abbrechen — die Engine schließen, sonst wartet man auf ihre Suche."""
        if self._worker is not None:
            self._worker.stop()
        eng = self._engine
        if eng is not None and hasattr(eng, "close"):
            try:
                eng.close()
            except Exception:  # noqa: BLE001
                pass

    def pause(self) -> None:
        """Platz machen (Theorieanalyse oder gespeicherter Vorschlag); der Befund kommt wieder an die Reihe."""
        if self._thread is not None and self._job is not None:
            self._queue.insert(0, self._job)
            self._job = None                # unterbrochen
            self._halt()

    def retry(self, fen: str, old_uci: str) -> None:
        self.failed.pop(self.key(fen, old_uci), None)

    def _done(self, k: str, res) -> None:
        if self._worker is None or k != self._worker.pid:
            return                          # verspätete Meldung einer abgebrochenen Rechnung
        k = self.running
        self._queue = [j for j in self._queue if self.key(j[0], j[1]) != k]
        self._teardown()
        self.store.items[k] = res
        try:
            self.store.save(self.path())
        except OSError:
            pass                            # nur ein Zwischenspeicher
        self.changed.emit()
        self._next()

    def _fail(self, k: str, msg: str) -> None:
        if self._worker is None or k != self._worker.pid:
            return
        k = self.running
        self._teardown()
        if msg:
            self.failed[k] = msg            # in dieser Sitzung nicht endlos wiederholen
        self.changed.emit()
        self._next()

    def wait_idle(self, timeout_ms: int = 60000) -> bool:
        """Für Tests: warten, bis nichts mehr geprüft wird."""
        end = time.monotonic() + timeout_ms / 1000
        while (self._thread is not None or self._queue) and time.monotonic() < end:
            QtCore.QCoreApplication.processEvents(QtCore.QEventLoop.AllEvents, 50)
            time.sleep(0.005)
        return self._thread is None and not self._queue

    def shutdown(self) -> None:
        self._timer.stop()
        self._queue.clear()
        self._halt()
        if self._thread is not None:
            self._thread.quit()
            if not self._thread.wait(15000):
                self._thread.terminate()
                self._thread.wait()
        self._thread = self._worker = self._engine = self._job = None
        self.running = None


