"""Vorschläge als Anhang — Steuerung + Seite »Offene Vorschläge« (Achim 2026-12-17, Entwürfe E1–E4).

- ``ProposalCenter``: hält ``vorschlaege.json``, rechnet den Vergleich im Hintergrund (ein Vorschlag
  nach dem anderen), nimmt auf / vermerkt / nimmt zurück — immer nur auf ausdrücklichen Wunsch und
  nur in EINEM Kapitel; danach werden die Bäume neu eingelesen.
- ``ProposalsPage``: Liste links (Offen/Erledigt), Brett in der Mitte, Vergleich + Entscheidung rechts.
"""
from __future__ import annotations

import itertools
import time
from pathlib import Path

import chess
from PySide6 import QtCore, QtWidgets

from opening_trainer import proposal_adopt as padopt
from opening_trainer import proposal_analysis as pan
from opening_trainer import proposals as pr
from opening_trainer.comments import is_instructional
from qt_app.board_view import ARROW_BEST, ARROW_MINE, BoardView
from qt_app.i18n import t
from qt_app.move_text import MoveTextView
from qt_app.ui_blocks import RowList, SegSwitch, WrapLabel

PAGE_INDEX = 20


class WrittenError(Exception):
    """Die PGN-Datei IST geändert (mit Sicherung), aber danach ging etwas schief."""


def fmt_cp(item: dict, cp) -> str:
    """Bewertung wie im übrigen Programm und in der Schachliteratur: + = Weiß steht besser."""
    s = pr.cp_text(item, cp)
    return s if t("d", "e") == "d" else s.replace(",", ".").replace("−", "-").replace("Matt", "mate")


def sign_note(white: bool) -> str:
    """Erklärt das Vorzeichen — und was es für die eigene Seite heißt."""
    if white:
        return t("+ = Weiß steht besser. Je weiter im Plus, desto besser für dich.",
                 "+ = White is better. The further above zero, the better for you.")
    return t("+ = Weiß steht besser. Je weiter im Minus, desto besser für dich.",
             "+ = White is better. The further below zero, the better for you.")


def side_word(item: dict, cp) -> str:
    """»Weiß« / »Schwarz« / »gleich« — wer besser steht, in einem Wort hinter der Zahl."""
    if cp is None:
        return ""
    return {"white": t("Weiß", "White"), "black": t("Schwarz", "Black"),
            "even": t("gleich", "even")}[pr.better_side(pr.white_cp(item, cp))]


def master_warning(item: dict) -> str:
    """Warnung direkt am Vorschlag, sobald der NEUE Zug in Meisterpartien kaum vorkommt."""
    g = pr.master_games(item)
    if g is None or g[0] >= g[2]:
        return ""
    new, old, _need = g
    root = item["analysis"].get("root") or {}
    only = (root.get("new_cp") or 0) > (root.get("old_cp") or 0) and new <= old
    if not new and not old and not item["analysis"]["masters"].get("total"):
        return t("⚠ Keine Meisterdaten zu dieser Stellung." + (" Für den Vorschlag spricht nur Stockfish." if only else ""),
                 "⚠ No master data for this position." + (" Only Stockfish speaks for the proposal." if only else ""))
    de = "keine Meisterpartie" if not new else "nur 1 Meisterpartie" if new == 1 else f"nur {new} Meisterpartien"
    en = "no master games" if not new else "only 1 master game" if new == 1 else f"only {new} master games"
    return t(f"⚠ Kaum erprobt: {de} mit {item['new_label']}, {old} mit {item['old_label']}."
             + (" Für den Vorschlag spricht nur Stockfish." if only else ""),
             f"⚠ Hardly tested: {en} with {item['new_label']}, {old} with {item['old_label']}."
             + (" Only Stockfish speaks for the proposal." if only else ""))


def material_text(n: int | None) -> str:
    if n is None:
        return "–"
    if n == 0:
        return t("gleich viel", "level")
    k = abs(n)
    if k == 1:
        return t("1 Bauer weniger", "1 pawn down") if n < 0 else t("1 Bauer mehr", "1 pawn up")
    return t(f"{k} Punkte weniger", f"{k} points down") if n < 0 else t(f"{k} Punkte mehr", f"{k} points up")


def material_warning(item: dict) -> str:
    n = -pr.material_cost(item)
    if not n:
        return ""
    lab = item["new_label"]
    if n == -1:
        return t(f"⚠ {lab} kostet dich einen Bauern (Hauptlinie).", f"⚠ {lab} costs you a pawn (main line).")
    return t(f"⚠ {lab} kostet dich Material im Wert von {-n} Bauern (Hauptlinie).",
             f"⚠ {lab} costs you material worth {-n} pawns (main line).")


_RUN = itertools.count(1)


class _Worker(QtCore.QObject):
    finished = QtCore.Signal(str, object)
    failed = QtCore.Signal(str, str)
    progress = QtCore.Signal(str, int)

    def __init__(self, pid: str, fn) -> None:
        super().__init__()
        # eindeutige Nummer: eine verspätete Meldung eines abgebrochenen Laufs zählt nie für den nächsten
        self.pid, self._fn, self._stop = f"{pid}#{next(_RUN)}", fn, False

    def stop(self) -> None:
        self._stop = True

    @QtCore.Slot()
    def run(self) -> None:
        try:
            res = self._fn(lambda: self._stop, lambda n, _m: self.progress.emit(self.pid, n))
        except pan.Stopped:
            self.failed.emit(self.pid, "")
            return
        except Exception as exc:  # noqa: BLE001
            self.failed.emit(self.pid, "" if self._stop else f"{type(exc).__name__}: {exc}")
            return
        self.finished.emit(self.pid, res)


class ProposalCenter(QtCore.QObject):
    """Alle Vorschläge + Hintergrund-Rechnung + sichere Änderungen an der PGN-Datei."""
    changed = QtCore.Signal()
    stepped = QtCore.Signal()               # nur Fortschritt: Anzeige nicht neu aufbauen

    def __init__(self, win, data_dir_fn) -> None:
        super().__init__(win)
        self._attachments_fresh = False
        self.win = win
        self._data_dir = data_dir_fn
        self.store = pr.ProposalStore.load(self.path())
        self._queue: list[str] = []
        self._thread = None
        self._worker = None
        self._engine = None
        self.running_id: str | None = None
        self.running_step = 0
        self.message = ""
        self.engine_factory = None          # Tests: Ersatz-Engine
        self.masters_override = None        # Tests: Ersatz-Meisterdaten
        self.settings = pan.Settings()
        from qt_app.finding_checker import FindingChecker
        self.checker = FindingChecker(self)

    # ---------- Dateien ----------
    def path(self) -> Path:
        return pr.store_path(self._data_dir())

    def save(self) -> None:
        self.store.save(self.path())
        try:
            pr.write_attachments(self.store, self._data_dir())
        except OSError as exc:
            self.message = t(f"Anhang-PGN nicht geschrieben: {exc}", f"Attachment PGN not written: {exc}")
        self.changed.emit()

    def backup_dir(self) -> Path:
        return self._data_dir() / "PGN-Sicherungen"

    # ---------- Bäume ----------
    def trees_of(self, file: str, teaching: bool = False, side: str | None = None) -> list:
        """Auto-Bäume dieser Datei — nur der passenden Farbe (ein Schwarz-Vorschlag gehört nie in ein
        Weiß-Kapitel), ohne Lehrmaterial."""
        out = [tr for tr in self.win.tree_store.all()
               if tr.headers.get("_auto") == "1" and tr.headers.get("_source") == file
               and (side is None or tr.side == side)]
        return out if teaching else [tr for tr in out if not is_instructional(tr.name)]

    def _index(self, file: str, side: str) -> dict:
        """Stellungs-Verzeichnis je Datei+Farbe, gemerkt solange sich die Bäume nicht ändern."""
        trees = self.trees_of(file, side=side)
        sig = tuple((tr.id, tr.name, len(tr.nodes)) for tr in trees)
        cache = self.__dict__.setdefault("_idx_cache", {})
        hit = cache.get((file, side))
        if hit is None or hit[0] != sig:
            hit = (sig, pr.position_index(trees))
            cache[(file, side)] = hit
        return hit[1]

    def locate(self, item: dict) -> dict:
        return pr.locate_in(item, self._index(item["file"], item["color"]))

    def known_own_moves(self, item: dict) -> dict:
        """{epd: {eigene Züge}} aller Kapitel dieser Farbe in dieser Datei (für das Ende der Linie)."""
        idx = self._index(item["file"], item["color"])
        user = chess.WHITE if item["color"] == "white" else chess.BLACK
        out = {}
        for epd, entries in idx.items():
            if (epd.split()[1] == "w") == (user == chess.WHITE):
                out[epd] = set().union(*(k for _n, k in entries))
        return out

    def counts(self) -> int:
        return len(self.store.open_items())

    # ---------- Anlegen ----------
    def add(self, file: str, color: str, path_uci: list, old_uci: str, new_uci: str, reason: str = "",
            finding_id: str = "", source: str = "") -> tuple[dict, bool]:
        item = pr.new_item(file, path_uci, old_uci, new_uci, color=color, reason=reason,
                           finding_id=finding_id, source=source)
        loc = self.locate(item)
        if loc["orphan"]:
            every = pr.locate(item, self.trees_of(file, teaching=True, side=color))
            if not every["orphan"]:
                raise pr.ProposalError(t("Diese Stellung steht nur in Lehrmaterial (Musterpartien, Pläne) — "
                                         "dort gibt es keine Vorschläge.",
                                         "This position is only in study material (model games, plans) — "
                                         "no proposals there."))
            raise pr.ProposalError(t(f"Die Stellung mit deinem Zug steht nicht (mehr) in »{file}«.",
                                     f"The position with your move is not (any longer) in »{file}«."))
        item["chapters"] = loc["chapters"]
        it, new = self.store.add(item)
        self.save()
        self.enqueue(it["id"])
        return it, new

    # ---------- alte »Übernehmen«-Entscheidungen ----------
    def migrate_legacy(self, theory_page) -> list:
        """Einmalig: bestätigte »Zug ersetzen« -> offene Vorschläge (Sicherung der Revisionsdatei vorher)."""
        from opening_trainer import proposal_legacy as pl
        st = getattr(theory_page, "rev_state", None)
        if st is None or not pl.pending(st):
            return []
        pl.backup(theory_page.rev_state_path())
        items = pl.migrate(st, self.store, self.locate)
        self.save()                         # erst die Vorschläge sichern, dann die alten Bestätigungen ablegen
        theory_page.save_rev_state()
        return items

    # ---------- Hintergrund-Rechnung ----------
    def resume(self) -> None:
        """Nach dem Programmstart: liegengebliebene Rechnungen wieder einreihen."""
        if not self._attachments_fresh and self.store.items:
            self._attachments_fresh = True  # Anhänge aus älteren Fassungen (anderes Vorzeichen) einmal neu schreiben
            try:
                pr.write_attachments(self.store, self._data_dir())
            except OSError:
                pass                        # nächstes Speichern holt es nach
        for x in self.store.items:
            an = x.get("analysis") or {}
            if x["status"] == pr.OPEN and (an.get("state") in (pr.AN_WAITING, pr.AN_RUNNING)
                                           or self._needs_replies(x)):
                self.enqueue(x["id"])
        self.checker.want()               # gespeicherte Vorschläge ohne Sicherheitsprüfung nachprüfen

    def _needs_replies(self, x: dict) -> bool:
        """Fertiger Vergleich, aber »Deine Abspiele« fehlen (vor dem 18.12.2026 gerechnet) oder die
        Datei enthält inzwischen andere Antworten des Gegners."""
        an = x.get("analysis") or {}
        if an.get("state") != pr.AN_DONE or an.get("skipped") or x.get("instructional"):
            return False
        if "replies" not in an:
            return True
        now = {c["uci"] for c in pan.merged_continuation(self.trees_of(x["file"], side=x["color"]), x["epd"],
                                                         x["old_uci"])}
        return bool(now) and now != {r["uci"] for r in an["replies"]["rows"]}

    def enqueue(self, pid: str) -> None:
        if pid not in self._queue and pid != self.running_id:
            self._queue.append(pid)
        self._next()

    def _masters_fn(self):
        if self.masters_override is not None:
            return self.masters_override, lambda: None
        from opening_trainer import opening_db as odb
        cache_path = Path(self.win.analysis_cache_path).parent / "opening_db_cache.json"
        cache = odb.DbCache.load(cache_path)
        profile = odb.DbSettings().profiles()["historisch"]
        token = getattr(self.win, "_lichess_token", "") or ""
        client = odb.ExplorerClient(token) if token else None
        fresh: list = []
        online = [client is not None]

        def masters(board):
            params = profile.params(board.fen())
            r = cache.get(profile.source, params)
            if r is not None or not online[0]:
                return r
            time.sleep(1.0)                       # eine Anfrage nach der anderen, freundlich
            r = client.query(profile, board.fen())
            if r.status in (odb.ST_OK, odb.ST_EMPTY):
                cache.put(r)
                fresh.append(r)
                return r
            online[0] = False                     # Netz/Token/Rate-Limit: ab hier nur Zwischenspeicher
            return None

        def store_fresh():
            if not fresh:
                return
            merged = odb.DbCache.load(cache_path)  # frisch laden: die Theorieseite schreibt evtl. auch
            for r in fresh:
                merged.put(r)
            merged.save(cache_path)

        return masters, store_fresh

    def open_engine(self, color):
        """(Engine, Adapter aus Sicht von ``color``, Schließen) — in Tests die Ersatz-Engine."""
        if self.engine_factory is not None:
            eng = self.engine_factory()
            return eng, eng, lambda: None
        import chess.engine

        from qt_app.engine import find_stockfish
        sf = find_stockfish()
        if sf is None:
            raise RuntimeError(t("Stockfish nicht gefunden", "Stockfish not found"))
        eng = chess.engine.SimpleEngine.popen_uci(str(sf))

        def close():
            try:
                eng.quit()
            except Exception:  # noqa: BLE001
                pass
        return eng, pan.EngineAdapter(eng, color), close

    def _next(self) -> None:
        if self._thread is not None or getattr(self.win, "_threads_stopped", False):
            return
        while self._queue:
            pid = self._queue.pop(0)
            item = self.store.get(pid)
            if item is not None and item["status"] == pr.OPEN and not item.get("instructional") \
                    and ((item.get("analysis") or {}).get("state") != pr.AN_DONE or self._needs_replies(item)):
                break
        else:
            return
        color = chess.WHITE if item["color"] == "white" else chess.BLACK
        his = pan.merged_continuation(self.trees_of(item["file"], side=item["color"]), item["epd"], item["old_uci"])
        masters, store_fresh = self._masters_fn()
        settings = self.settings
        snapshot = dict(item)
        only_replies = self._needs_replies(item)

        def job(should_stop, progress):
            self._engine, adapter, close = self.open_engine(color)
            try:
                if only_replies:
                    return dict(snapshot["analysis"],
                                replies=pan.replies(snapshot, adapter, his, settings, should_stop, progress))
                return pan.analyse(snapshot, adapter, masters, his, settings, should_stop, progress)
            finally:
                self._engine = None
                store_fresh()
                close()

        self.checker.pause()                # nie zwei Rechnungen zugleich
        self.running_id, self.running_step = pid, 0
        if not only_replies:                # ein fertiger Vergleich bleibt stehen, bis die Abspiele da sind
            self.store.set_analysis(pid, {"state": pr.AN_RUNNING})
        self._thread = QtCore.QThread(self)
        self._worker = _Worker(pid, job)
        self._worker.moveToThread(self._thread)
        self._thread.started.connect(self._worker.run)
        self._worker.finished.connect(self._done)
        self._worker.failed.connect(self._failed)
        self._worker.progress.connect(self._progress)
        self._thread.start()
        self.changed.emit()

    def _progress(self, pid: str, n: int) -> None:
        self.running_step = n
        if n % 5 == 0:
            self.stepped.emit()

    def _teardown(self) -> None:
        if self._thread is not None:
            self._thread.quit()
            self._thread.wait(5000)
        self._thread = self._worker = None
        self.running_id = None

    def _done(self, pid: str, res) -> None:
        if self._worker is None or pid != self._worker.pid:
            return                          # verspätete Meldung nach dem Abbruch
        pid = self.running_id
        self._teardown()
        self.store.set_analysis(pid, res)
        self.save()
        self._next()

    def _failed(self, pid: str, msg: str) -> None:
        if self._worker is None or pid != self._worker.pid:
            return
        pid = self.running_id
        self._teardown()
        if ((self.store.get(pid) or {}).get("analysis") or {}).get("state") == pr.AN_DONE:
            pass                            # nur die Abspiele fehlten: der fertige Vergleich bleibt
        elif msg:
            self.store.set_analysis(pid, {"state": pr.AN_FAILED, "error": msg})
        else:
            self.store.set_analysis(pid, {"state": pr.AN_WAITING})       # abgebrochen: beim nächsten Mal weiter
        self.store.save(self.path())
        self.changed.emit()
        self._next()

    def wait_idle(self, timeout_ms: int = 60000) -> bool:
        """Für Tests: warten, bis keine Rechnung mehr läuft."""
        end = time.monotonic() + timeout_ms / 1000
        while (self._thread is not None or self._queue) and time.monotonic() < end:
            QtCore.QCoreApplication.processEvents(QtCore.QEventLoop.AllEvents, 50)
            time.sleep(0.01)
        return self._thread is None

    def shutdown(self) -> None:
        self.checker.shutdown()
        self._queue.clear()
        if self._worker is not None:
            self._worker.stop()
        eng = self._engine
        if eng is not None and hasattr(eng, "close"):
            try:
                eng.close()                 # sonst wartet das Fenster auf das Ende der Suche
            except Exception:  # noqa: BLE001
                pass
        if self._thread is not None:
            self._thread.quit()
            if not self._thread.wait(15000):
                self._thread.terminate()
                self._thread.wait()
        self._thread = self._worker = self._engine = None
        self.running_id = None

    # ---------- Entscheidungen ----------
    def _source_path(self, file: str) -> Path:
        path = self.win._source_file_for(file)
        if path is None:
            raise padopt.AdoptError(t(f"Die Datei »{file}« ist nicht (eindeutig) geladen.",
                                      f"The file »{file}« is not (uniquely) loaded."))
        return path

    def _chapter_tree(self, item: dict, chapter: str):
        found = [x for x in self.trees_of(item["file"], side=item["color"]) if x.name == chapter]
        if len(found) != 1:
            raise padopt.AdoptError(t(f"Kapitel »{chapter}« nicht eindeutig gefunden.",
                                      f"Chapter »{chapter}« not found uniquely."))
        return found[0]

    def _record(self, item: dict, status: str, chapter: str, written: str) -> None:
        """Nach dem Schreiben in die PGN: Vermerk speichern. Scheitert DAS, ehrlich sagen, dass die
        Datei schon geändert ist (sonst hieße es fälschlich »unverändert«)."""
        self.store.set_status(item["id"], status, chapter)
        try:
            self.save()
        except OSError as exc:
            self._after_write()
            raise WrittenError(t(f"{written} — aber die Vorschlagsliste konnte nicht gespeichert werden ({exc}). "
                                 "Die Sicherung der Datei liegt im Ordner »PGN-Sicherungen«.",
                                 f"{written} — but the proposal list could not be saved ({exc}). "
                                 "The file backup is in the folder »PGN-Sicherungen«.")) from exc

    def _after_write(self) -> None:
        try:
            self.win._sync_auto_trees()
            cache = self.win.__dict__.get("_reptree_cache")
            if isinstance(cache, dict):
                cache.clear()
        except Exception:  # noqa: BLE001
            pass

    def plan(self, item: dict, chapter: str, mode: str) -> dict:
        return padopt.plan(item, self._chapter_tree(item, chapter), mode, known=self.known_own_moves(item))

    def adopt(self, item: dict, chapter: str, mode: str) -> dict:
        rec = padopt.adopt(item, self._chapter_tree(item, chapter), self._source_path(item["file"]),
                           self.backup_dir(), mode, known=self.known_own_moves(item))
        item["adopted"] = rec
        self._record(item, pr.ADOPTED, chapter, t(f"In »{chapter}« aufgenommen", f"Adopted into »{chapter}«"))
        self._after_write()
        return rec

    def undo(self, item: dict) -> dict:
        rec = item.get("adopted") or {}
        res = padopt.undo(item, self._chapter_tree(item, rec.get("chapter", "")), self._source_path(item["file"]),
                          self.backup_dir())
        item["adopted"] = None
        item.setdefault("history", []).append({"at": pr.now_iso(), "event": "zurückgenommen", "note": ""})
        self._record(item, pr.OPEN, t("zurückgenommen", "undone"), t("Aufnahme zurückgenommen", "Adoption undone"))
        self._after_write()
        self.enqueue(item["id"])            # rechnet nur, wenn etwas fehlt
        return res

    def note(self, item: dict, chapter: str) -> dict:
        rec = padopt.note(item, self._chapter_tree(item, chapter), self._source_path(item["file"]),
                          self.backup_dir())
        item["noted"] = rec
        self._record(item, pr.NOTED, chapter, t(f"In »{chapter}« vermerkt", f"Noted in »{chapter}«"))
        self._after_write()
        return rec

    def reject(self, item: dict) -> None:
        self.store.set_status(item["id"], pr.REJECTED)
        self.save()

    def reopen(self, item: dict) -> None:
        self.store.set_status(item["id"], pr.OPEN)
        self.save()
        self.enqueue(item["id"])            # rechnet nur, wenn etwas fehlt

    # ---------- Repertoire-Baum (Entwurf E3) ----------
    def markers(self, color: chess.Color) -> dict:
        """{(epd, alter Zug): Vorschlag} — nur offene Vorschläge, deren Stellung samt Zug in ihrer
        eigenen Datei noch steht."""
        side = "white" if color == chess.WHITE else "black"
        out = {}
        for x in self.store.open_items():
            if x["color"] != side or x.get("instructional") or self.locate(x)["orphan"]:
                continue
            out[(x["epd"], x["old_uci"])] = x
        return out

    def decorate(self, groups: list, color: chess.Color) -> list:
        """Kopie der Gruppen mit ◆ am bisherigen Zug und einem Hinweis darunter."""
        marks = self.markers(color)
        if not marks:
            return groups

        def walk(nodes):
            res, hit = [], False
            for n in nodes:
                kids, kh = walk(n.get("children") or [])
                epd = " ".join(n["fen_before"].split()[:4])
                x = marks.get((epd, n["move_uci"]))
                if x is None and not kh:
                    res.append(n)
                    continue
                m = dict(n, children=kids)
                if x is not None:
                    root = (x.get("analysis") or {}).get("root") or {}
                    mm = (x.get("analysis") or {}).get("masters") or {}
                    bits = []
                    if root.get("new_cp") is not None:
                        bits.append(f"Stockfish {fmt_cp(x, root['new_cp'])} {t('statt', 'instead of')} "
                                    f"{fmt_cp(x, root['old_cp'])}, + = {t('Weiß besser', 'White better')}")
                    if mm.get("new_games"):
                        bits.append(f"{mm['new_games']} {t('Meisterpartien', 'master games')}")
                    extra = f" ({' · '.join(bits)})" if bits else ""
                    m["mark"] = "◆"
                    m["note"] = (t(f"Vorschlag wartet: {x['new_label']}{extra} – ansehen unter »Offene Vorschläge«",
                                   f"Proposal waiting: {x['new_label']}{extra} – see »Open proposals«"), x["id"])
                res.append(m)
                hit = True
            return res, hit

        out = []
        for g in groups:
            nodes, hit = walk(g.get("nodes") or [])
            out.append(dict(g, nodes=nodes) if hit else g)
        return out


# ======================================================================================
def _analysis_group(item: dict, key: str) -> dict:
    """Ein Strang der Vergleichsrechnung als Gruppe für ``MoveTextView``."""
    an = item.get("analysis") or {}
    tree = ((an.get("strands") or {}).get(key) or {}).get("tree")
    first = item["new_uci"] if key == "new" else item["old_uci"]
    tree = tree or [{"uci": first, "children": []}]
    board = pr.board_after(item["path_uci"])
    user = board.turn
    h = an.get("horizon_moves", 10)
    counter = [0]

    def build(nodes, b):
        out = []
        for n in nodes:
            mv = chess.Move.from_uci(n["uci"])
            if mv not in b.legal_moves:
                continue
            fen = b.fen()
            white = b.turn == chess.WHITE
            san = b.san(mv)
            label = f"{b.fullmove_number}.{san}" if white else f"{b.fullmove_number}…{san}"
            nb = b.copy()
            nb.push(mv)
            counter[0] += 1
            kids = build(n.get("children") or [], nb)
            cmt = ""
            if not kids and n.get("end_cp") is not None:
                cmt = t(f"→ nach {h} Zügen {fmt_cp(item, n['end_cp'])} {side_word(item, n['end_cp'])}",
                        f"→ after {h} moves {fmt_cp(item, n['end_cp'])} {side_word(item, n['end_cp'])}")
            out.append({"label": label, "move_uci": n["uci"], "fen_before": fen, "is_user_move": b.turn == user,
                        "is_gap": False, "node_id": f"n{counter[0]}", "san": san, "white": white,
                        "comment": cmt, "children": kids, "fen_after": nb.fen()})
        return out

    return {"name": "", "lines": 0, "nodes": build(tree, board)}


class ProposalsPage(QtWidgets.QWidget):
    """Seite »Offene Vorschläge« (Entwurf E2)."""

    def __init__(self, win) -> None:
        super().__init__()
        self.win = win
        self.center: ProposalCenter = win.proposal_center
        self._rows: list = []
        self.cur: dict | None = None
        self._build()
        self.center.changed.connect(self._on_changed)
        self.center.checker.changed.connect(self._on_changed)
        self.center.stepped.connect(self._on_step)
        self._shown = None

    # ---------- Aufbau ----------
    def _build(self) -> None:
        root = QtWidgets.QVBoxLayout(self)
        root.setContentsMargins(32, 30, 32, 24)
        root.setSpacing(14)
        top = QtWidgets.QHBoxLayout()
        col = QtWidgets.QVBoxLayout()
        col.setSpacing(2)
        back = QtWidgets.QPushButton(t("Zurück zu den Befunden", "Back to findings"))
        back.setObjectName("linkbtn")
        back.setCursor(QtCore.Qt.PointingHandCursor)
        back.setStyleSheet("padding-left: 0px;")
        back.clicked.connect(self._back)
        col.addWidget(back, 0, QtCore.Qt.AlignLeft)
        title = QtWidgets.QLabel(t("Offene Vorschläge", "Open proposals"))
        title.setObjectName("name")
        col.addWidget(title)
        top.addLayout(col, 1)
        safe = QtWidgets.QLabel(t("Deine PGN-Dateien ändern sich erst,\nwenn du »Aufnehmen« oder »Vermerken« wählst.",
                                  "Your PGN files change only\nwhen you choose »Adopt« or »Note«."))
        safe.setObjectName("hint")
        safe.setAlignment(QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter)
        top.addWidget(safe)
        root.addLayout(top)

        body = QtWidgets.QHBoxLayout()
        body.setSpacing(20)
        root.addLayout(body, 1)
        # links
        left = QtWidgets.QVBoxLayout()
        left.setSpacing(10)
        self.seg = SegSwitch([t("Offen", "Open"), t("Erledigt", "Done")])
        self.seg.currentChanged.connect(lambda _i: self.refill())
        left.addWidget(self.seg)
        self.list = RowList()
        self.list.currentRowChanged.connect(self._on_row)
        left.addWidget(self.list, 1)
        self.attach_lbl = QtWidgets.QLabel("")
        self.attach_lbl.setObjectName("hint")
        self.attach_lbl.setWordWrap(True)
        left.addWidget(self.attach_lbl)
        lw = QtWidgets.QWidget()
        lw.setLayout(left)
        lw.setMinimumWidth(230)
        lw.setMaximumWidth(340)
        body.addWidget(lw, 3)
        # Mitte
        mid = QtWidgets.QVBoxLayout()
        self.which = SegSwitch(["", ""])
        self.which.currentChanged.connect(lambda _i: self._show_tree())
        mid.addWidget(self.which, 0, QtCore.Qt.AlignHCenter)
        self.board = BoardView(square_size=32, margin=20)
        self.board.set_rounded(True)
        self.board.set_preferred_square(60)
        mid.addWidget(self.board, 0, QtCore.Qt.AlignTop | QtCore.Qt.AlignHCenter)
        legend = QtWidgets.QLabel(t("Blau: Vorschlag, Orange: dein bisheriger Zug",
                                    "Blue: proposal, orange: your current move"))
        legend.setObjectName("hint")
        legend.setWordWrap(True)
        legend.setAlignment(QtCore.Qt.AlignHCenter)
        mid.addWidget(legend)
        self.path_lbl = QtWidgets.QLabel("")
        self.path_lbl.setObjectName("hint")
        self.path_lbl.setWordWrap(True)
        mid.addWidget(self.path_lbl)
        mid.addSpacing(4)
        self.rep_title = QtWidgets.QLabel("")
        self.rep_title.setObjectName("zugtitle")
        mid.addWidget(self.rep_title)
        self.rep_table = QtWidgets.QGridLayout()
        self.rep_table.setHorizontalSpacing(14)
        self.rep_table.setVerticalSpacing(2)
        rtw = QtWidgets.QWidget()
        rtw.setLayout(self.rep_table)
        rtw.setSizePolicy(QtWidgets.QSizePolicy.Preferred, QtWidgets.QSizePolicy.Fixed)
        mid.addWidget(rtw)
        self.rep_note = WrapLabel()
        self.rep_note.setObjectName("hint")
        self.rep_note.setWordWrap(True)
        mid.addWidget(self.rep_note)
        mid.addStretch(1)
        mw = QtWidgets.QWidget()
        mw.setLayout(mid)
        mw.setMinimumWidth(300)
        body.addWidget(mw, 4)
        # rechts
        right = QtWidgets.QVBoxLayout()
        right.setSpacing(8)
        self.eyebrow = WrapLabel()
        self.eyebrow.setObjectName("hint")
        self.eyebrow.setWordWrap(True)
        right.addWidget(self.eyebrow)
        self.headline = WrapLabel()
        self.headline.setObjectName("drilltitle")
        self.headline.setWordWrap(True)
        right.addWidget(self.headline)
        self.warn_lbl = WrapLabel()
        self.warn_lbl.setObjectName("propwarn")
        self.warn_lbl.setWordWrap(True)
        right.addWidget(self.warn_lbl)
        self.table = QtWidgets.QGridLayout()
        self.table.setHorizontalSpacing(14)
        self.table.setVerticalSpacing(4)
        tw = QtWidgets.QWidget()
        tw.setLayout(self.table)
        tw.setSizePolicy(QtWidgets.QSizePolicy.Preferred, QtWidgets.QSizePolicy.Fixed)   # Zeilen nie stauchen
        right.addWidget(tw)
        self.table_note = WrapLabel()
        self.table_note.setObjectName("hint")
        self.table_note.setWordWrap(True)
        right.addWidget(self.table_note)
        self.tree_title = QtWidgets.QLabel("")
        self.tree_title.setObjectName("zugtitle")
        right.addWidget(self.tree_title)
        self.moves = MoveTextView(show_heads=False)
        self.moves.setMinimumHeight(90)
        self.moves.moveActivated.connect(self._on_move)
        right.addWidget(self.moves, 1)
        self.status_lbl = QtWidgets.QLabel("")
        self.status_lbl.setObjectName("hint")
        self.status_lbl.setWordWrap(True)
        right.addWidget(self.status_lbl)
        self.adopt_btn = QtWidgets.QPushButton(t("Als Variante aufnehmen …", "Adopt as variation …"))
        self.adopt_btn.setObjectName("primary")
        self.adopt_btn.clicked.connect(self.adopt_dialog)
        self.note_btn = QtWidgets.QPushButton(t("Nur vermerken", "Note only"))
        self.note_btn.clicked.connect(self.note_only)
        self.reject_btn = QtWidgets.QPushButton(t("Verwerfen", "Reject"))
        self.reject_btn.clicked.connect(self.reject)
        self.undo_btn = QtWidgets.QPushButton(t("Aufnahme zurücknehmen", "Undo adoption"))
        self.undo_btn.clicked.connect(self.undo)
        self.reopen_btn = QtWidgets.QPushButton(t("Wieder öffnen", "Reopen"))
        self.reopen_btn.clicked.connect(self.reopen)
        self.later_btn = QtWidgets.QPushButton(t("Später entscheiden", "Decide later"))
        self.later_btn.setObjectName("linkbtn")
        self.later_btn.setCursor(QtCore.Qt.PointingHandCursor)
        self.later_btn.clicked.connect(lambda: self._step(1))
        right.addWidget(self.adopt_btn)
        pair = QtWidgets.QHBoxLayout()      # nebeneinander: mehr Platz für die Zugliste
        pair.addWidget(self.note_btn)
        pair.addWidget(self.reject_btn)
        right.addLayout(pair)
        right.addWidget(self.undo_btn)
        right.addWidget(self.reopen_btn)
        right.addWidget(self.later_btn, 0, QtCore.Qt.AlignHCenter)
        self.empty = QtWidgets.QLabel("")
        self.empty.setObjectName("hint")
        self.empty.setWordWrap(True)
        right.insertWidget(0, self.empty)
        rw = QtWidgets.QWidget()
        rw.setLayout(right)
        rw.setMinimumWidth(250)
        body.addWidget(rw, 5)

    def _back(self) -> None:
        tp = getattr(self.win, "theory_page", None)
        self.win.stack.setCurrentIndex(14)
        if tp is not None:
            tp.open_flow()

    # ---------- Liste ----------
    def refresh(self, select_id: str | None = None) -> None:
        x = self.center.store.get(select_id) if select_id else None
        if x is not None:                   # gezielt geöffnet: in die Liste wechseln, in der er steht
            self.seg.setCurrentIndex(0 if x["status"] == pr.OPEN else 1)
        self.center.resume()                # fehlende oder veraltete Abspiele nachrechnen
        self.refill(select_id)

    def _on_changed(self) -> None:
        if self.isVisible():
            keep = self.cur["id"] if self.cur else None
            self.refill(keep, soft=True)

    def _on_step(self) -> None:
        if self.isVisible() and self.cur is not None and self.center.running_id == self.cur["id"]:
            self.status_lbl.setText(self._decision_text(self.cur))

    @staticmethod
    def _signature(x: dict | None):
        an = (x or {}).get("analysis") or {}
        return x and (x["id"], x["status"], an.get("state"), an.get("at"))

    def _single(self, x: dict):
        """(neuer Zug, dein Zug) aus der Sicherheitsprüfung — überall dieselben Zahlen."""
        ev = (self.center.checker.result(pr.board_after(x["path_uci"]).fen(), x["old_uci"]) or {}).get("evals") or {}
        return (ev[x["new_uci"]][1], ev[x["old_uci"]][1]) if x["new_uci"] in ev and x["old_uci"] in ev else None

    def _check_text(self, x: dict) -> str:
        """Vorschläge aus der Zeit vor der Sicherheitsprüfung (oder »trotzdem« gespeichert) kennzeichnen."""
        res = self.center.checker.result(pr.board_after(x["path_uci"]).fen(), x["old_uci"])
        if x["status"] != pr.OPEN or res is None or (res["state"] == "vorschlag" and res["new"] == x["new_uci"]):
            return ""
        if (x.get("status") == pr.OPEN) and x["new_uci"] in res["evals"]:
            gap = (res["evals"][x["new_uci"]][1] - res["evals"][x["old_uci"]][1]) / 100
            num = f"{gap:+.2f}".replace(".", ",") if t("d", "e") == "d" else f"{gap:+.2f}"
            return t(f"⚠ Erfüllt die Regeln für Vorschläge nicht (Abstand {num}). {x['old_label']} kann bleiben.",
                     f"⚠ Does not meet the rules for proposals (gap {num}). {x['old_label']} can stay.")
        return t("⚠ Erfüllt die Regeln für Vorschläge nicht.", "⚠ Does not meet the rules for proposals.")

    def _status_line(self, x: dict) -> str:
        an = x.get("analysis") or {}
        st = an.get("state")
        if x["status"] != pr.OPEN:
            de, en = pr.STATUS_TEXT[x["status"]]
            return t(de, en) + (f" · {x['decided_at'][:10]}" if x.get("decided_at") else "")
        if x.get("instructional"):
            return t("nur Lehrmaterial", "study material only")
        if st == pr.AN_DONE:
            r = an.get("root") or {}
            ev = self._single(x)
            if ev:
                r = {"new_cp": ev[0], "old_cp": ev[1]}
            return f"Stockfish {fmt_cp(x, r.get('new_cp'))} {t('statt', 'vs')} {fmt_cp(x, r.get('old_cp'))}"
        if st == pr.AN_FAILED:
            return t("Vergleich fehlgeschlagen", "Comparison failed")
        if self.center.running_id == x["id"]:
            return t("Vergleich wird gerechnet …", "Comparison running …")
        return t("Vergleich wartet", "Comparison waiting")

    def refill(self, select_id: str | None = None, soft: bool = False) -> None:
        """``soft``: im Hintergrund hat sich etwas getan — Brett und Zugliste bleiben, wo du gerade bist."""
        from opening_trainer.opening_id import eco_title
        want_open = self.seg.currentIndex() == 0
        rows = [x for x in self.center.store.items if (x["status"] == pr.OPEN) == want_open]
        rows.sort(key=lambda x: x.get("updated_at", ""), reverse=True)
        self._rows = rows
        self.list.blockSignals(True)
        self.list.clear()
        for x in rows:
            name = eco_title(x["path_uci"]) or Path(x["file"]).stem
            loc = self.center.locate(x)
            chap = (loc["chapters"][0] if loc["chapters"] else t("nicht mehr in der Datei", "no longer in the file"))
            more = f" +{len(loc['chapters']) - 1}" if len(loc["chapters"]) > 1 else ""
            moves = f"{x['new_label']} {t('statt', 'instead of')} {x['old_label']}"
            head = (x.get("chapters") or [name])[0] if x.get("instructional") else \
                f"{chap}{more}" if loc["chapters"] else name
            subs = [moves, self._status_line(x)] + ([name] if head != name else [chap] if not loc["chapters"] else [])
            self.list.add_row(head, subs, data=x["id"])
        self.list.blockSignals(False)
        n_open = self.center.counts()
        self.attach_lbl.setText(t(f"{n_open} offen. Gespeichert als Anhang im Datenordner, Ordner »{pr.FOLDER_NAME}« "
                                  "(wird nie geübt).",
                                  f"{n_open} open. Stored as an attachment in the data folder, folder "
                                  f"»{pr.FOLDER_NAME}« (never trained)."))
        idx = next((i for i, x in enumerate(rows) if x["id"] == select_id), 0) if rows else -1
        if idx >= 0:
            self.list.blockSignals(True)    # sonst zeigte schon die Auswahl alles neu an
            self.list.setCurrentRow(idx)
            self.list.blockSignals(False)
            self._show(rows[idx], soft)
        else:
            self._show(None)

    def _on_row(self, row: int) -> None:
        if 0 <= row < len(self._rows):
            self._show(self._rows[row])

    def _step(self, d: int) -> None:
        n = self.list.count()
        if n:
            self.list.setCurrentRow((self.list.currentRow() + d) % n)

    # ---------- Anzeige ----------
    def _show(self, x: dict | None, soft: bool = False) -> None:
        self.cur = x
        same = soft and x is not None and self._shown == self._signature(x)
        self._shown = self._signature(x)
        if same:
            self._fill_replies(x)
            self.status_lbl.setText(self._decision_text(x))
            return
        has = x is not None
        for w in (self.eyebrow, self.headline, self.table_note, self.tree_title, self.moves, self.status_lbl,
                  self.which, self.later_btn):
            w.setVisible(has)
        self.empty.setVisible(not has)
        self._fill_table(x)
        self._fill_replies(x)
        warn = "\n".join(w for w in (material_warning(x), master_warning(x), self._check_text(x)) if w) if has else ""
        self.warn_lbl.setText(warn)
        self.warn_lbl.setVisible(bool(warn))
        if not has:
            self.empty.setText(t("Keine Vorschläge in dieser Liste.\nVorschläge entstehen unter »Befunde durchgehen« "
                                 "mit »Als Vorschlag speichern«.",
                                 "No proposals in this list.\nProposals are created in »Review findings« "
                                 "with »Save as proposal«."))
            for b in (self.adopt_btn, self.note_btn, self.reject_btn, self.undo_btn, self.reopen_btn):
                b.setVisible(False)
            self.board.set_arrows([])
            self.path_lbl.setText("")
            return
        board = pr.board_after(x["path_uci"])
        self.board.set_flipped(x["color"] == "black")
        self.board.set_board(board)
        self._arrows(board)
        self.path_lbl.setText(pr.book_line(x["path_uci"]))
        self.which.setLabel(0, t(f"Vorschlag {x['new_label']}", f"Proposal {x['new_label']}"))
        self.which.setLabel(1, t(f"Bisher {x['old_label']}", f"Current {x['old_label']}"))
        chapters = self.center.locate(x)["chapters"]
        more_ch = f" +{len(chapters) - 2}" if len(chapters) > 2 else ""
        self.eyebrow.setText(f"{x['file']} · {t('gespeichert', 'saved')} {x['created_at'][:10]}"
                             + (f"\n{t('Kapitel', 'Chapter')}: {', '.join(chapters[:2])}{more_ch}" if chapters else
                                "\n" + t("⚠ Stellung steht nicht mehr in der Datei — Vorschlag bleibt erhalten.",
                                         "⚠ Position no longer in the file — the proposal is kept.")))
        self.headline.setText(t(f"{x['new_label']} statt deinem {x['old_label']}?",
                                f"{x['new_label']} instead of your {x['old_label']}?"))
        self._show_tree()
        st = x["status"]
        orphan = not chapters
        if x.get("instructional"):
            self.eyebrow.setText(f"{x['file']} · {', '.join(x.get('chapters') or [])}")
        self.adopt_btn.setVisible(st == pr.OPEN)
        self.note_btn.setVisible(st == pr.OPEN)
        self.reject_btn.setVisible(st == pr.OPEN)
        self.later_btn.setVisible(st == pr.OPEN)
        self.undo_btn.setVisible(st == pr.ADOPTED)
        self.reopen_btn.setVisible(st in (pr.NOTED, pr.REJECTED))
        self.adopt_btn.setEnabled(not orphan)
        self.note_btn.setEnabled(not orphan)
        self.status_lbl.setText(self._decision_text(x))

    def _decision_text(self, x: dict) -> str:
        if x["status"] == pr.ADOPTED and x.get("adopted"):
            a = x["adopted"]
            return t(f"Aufgenommen in »{a['chapter']}« ({len(a['added_uci'])} Halbzüge). "
                     f"Sicherung: {Path(a['backup']).name if a.get('backup') else '—'}",
                     f"Adopted into »{a['chapter']}« ({len(a['added_uci'])} plies). "
                     f"Backup: {Path(a['backup']).name if a.get('backup') else '—'}")
        if x["status"] == pr.NOTED and x.get("noted"):
            return t(f"Als Kommentar vermerkt in »{x['noted']['chapter']}«.",
                     f"Noted as a comment in »{x['noted']['chapter']}«.")
        if x.get("instructional") and x["status"] == pr.OPEN:
            return t("Steht nur im Lehrmaterial (Musterpartie/Plan) — dort wird nichts aufgenommen und nichts "
                     "gerechnet. Zur Kenntnis; »Verwerfen« schließt ihn.",
                     "Only in study material (model game/plan) — nothing is adopted or computed there. "
                     "For information; »Reject« closes it.")
        an = x.get("analysis") or {}
        if an.get("state") == pr.AN_FAILED:
            return t(f"Vergleich fehlgeschlagen: {an.get('error', '')}", f"Comparison failed: {an.get('error', '')}")
        if an.get("state") != pr.AN_DONE:
            if self.center.running_id == x["id"]:
                return t(f"Vergleich über {self.center.settings.horizon // 2} Züge wird im Hintergrund gerechnet "
                         f"(Schritt {self.center.running_step}) — du kannst weiterarbeiten.",
                         f"Comparison over {self.center.settings.horizon // 2} moves is running in the background "
                         f"(step {self.center.running_step}) — you can keep working.")
            return t("Vergleich wartet auf seine Reihe.", "Comparison is waiting its turn.")
        if self.center.running_id == x["id"]:
            return t("Deine Abspiele werden gerade nachgerechnet …", "Your lines are being calculated …")
        return ""

    def _arrows(self, board) -> None:
        x = self.cur
        new = chess.Move.from_uci(x["new_uci"])
        old = chess.Move.from_uci(x["old_uci"])
        self.board.set_arrows([(new.from_square, new.to_square, ARROW_BEST),
                               (old.from_square, old.to_square, ARROW_MINE)])

    def _show_tree(self) -> None:
        x = self.cur
        if x is None:
            return
        key = "new" if self.which.currentIndex() == 0 else "old"
        grp = _analysis_group(x, key)
        h = (x.get("analysis") or {}).get("horizon_moves", 10)
        lab = x["new_label"] if key == "new" else x["old_label"]
        self.tree_title.setText(t(f"So geht es nach {lab} weiter (bis {h} Züge)",
                                  f"How it continues after {lab} (up to {h} moves)"))
        self.moves.set_groups([grp])
        self.board.set_board(pr.board_after(x["path_uci"]))
        self._arrows(None)

    def _on_move(self, _group, node) -> None:
        try:
            self.board.set_board(chess.Board(node["fen_after"]))
            mv = chess.Move.from_uci(node["move_uci"])
            self.board.set_arrows([(mv.from_square, mv.to_square, ARROW_BEST if self.which.currentIndex() == 0
                                    else ARROW_MINE)])
        except (KeyError, ValueError):
            pass

    @staticmethod
    def _clear(grid) -> None:
        while grid.count():
            w = grid.takeAt(0).widget()
            if w is not None:
                w.hide()                    # sofort weg: deleteLater allein lässt alte Zahlen kurz stehen
                w.deleteLater()

    @staticmethod
    def _cell(text, bold=False, hint=False, align=QtCore.Qt.AlignRight):
        lab = QtWidgets.QLabel(text)
        if hint:
            lab.setObjectName("hint")
        if bold:
            lab.setStyleSheet("font-weight: bold;")
        lab.setAlignment(align | QtCore.Qt.AlignVCenter)
        return lab

    MAX_REPLIES = 4

    def _fill_replies(self, x: dict | None) -> None:
        """»Deine Abspiele«: jede vorbereitete Gegnerantwort nach beiden Zügen (Achim 2026-12-18)."""
        self._clear(self.rep_table)
        rep = ((x or {}).get("analysis") or {}).get("replies")
        self.rep_title.setVisible(bool(rep))
        self.rep_note.setVisible(bool(rep))
        if not rep:
            return
        after = {k: pr.board_after(list(x["path_uci"]) + [x[f"{k}_uci"]]) for k in ("new", "old")}
        rows = rep["rows"]
        self.rep_title.setText(t("Deine Abspiele nach beiden Zügen", "Your lines after both moves") if rows else
                               t("Stärkste Antwort", "Strongest reply"))
        def val(cp):
            return f"{fmt_cp(x, cp)} {side_word(x, cp)}"

        def best(k):
            b = rep.get(f"best_{k}")
            return f"{pr.move_label(after[k], b['uci'])}\n{val(b['cp'])}" if b else "–"
        cells = [("", x["new_label"], x["old_label"]),
                 (t("stärkste\nAntwort", "strongest\nreply"), best("new"), best("old"))]
        for r in rows[:self.MAX_REPLIES]:
            cells.append((pr.move_label(after["old"], r["uci"]),
                          val(r["new_cp"]) if r["new_cp"] is not None else t("geht nicht", "not possible"),
                          val(r["old_cp"])))
        for i, (a, b, c) in enumerate(cells):
            self.rep_table.addWidget(self._cell(a, align=QtCore.Qt.AlignLeft, hint=i == 1), i, 0)
            self.rep_table.addWidget(self._cell(b, bold=True), i, 1)
            self.rep_table.addWidget(self._cell(c, bold=i == 0), i, 2)
        self.rep_table.setColumnStretch(0, 1)
        if len(rows) > self.MAX_REPLIES:
            self.rep_title.setText(t(f"Deine Abspiele ({self.MAX_REPLIES} von {len(rows)}, ungünstigste zuerst)",
                                     f"Your lines ({self.MAX_REPLIES} of {len(rows)}, least favourable first)"))

        def names(ucis, n=3):
            shown = ", ".join(pr.move_label(after["new"], u) for u in ucis[:n])
            return shown + (t(f" und {len(ucis) - n} weitere", f" and {len(ucis) - n} more") if len(ucis) > n else "")
        bits = []
        wrong = pr.opponent_mistakes(x)
        if wrong:
            opp = t("Schwarz", "Black") if x["color"] == "white" else t("Weiß", "White")
            right = pr.move_label(after["new"], rep["best_new"]["uci"])
            bits.append(t(f"Nach {x['new_label']} schwach für {opp}: {names(wrong)}. Am stärksten ist {right}.",
                          f"Weak for {opp} after {x['new_label']}: {names(wrong)}. Strongest is {right}."))
        open_ = [r["uci"] for r in pan.unanswered(x, self.center.known_own_moves(x))] if x["status"] == pr.OPEN else []
        if len(open_) > 1 and len(open_) == sum(r["new_cp"] is not None for r in rows):
            bits.append(t("Auf keines davon hast du in dieser Datei schon eine Antwort.",
                          "You have no answer to any of them in this file yet."))
        elif open_:
            bits.append(t(f"Noch ohne eigene Antwort: {names(open_)}", f"No answer of your own yet: {names(open_)}"))
        self.rep_note.setText("\n".join(bits))
        self.rep_note.setVisible(bool(bits))

    def _fill_table(self, x: dict | None) -> None:
        self._clear(self.table)
        if x is None:
            self.table_note.setText("")
            return
        an = x.get("analysis") or {}
        done = an.get("state") == pr.AN_DONE and not an.get("skipped")
        root = an.get("root") or {}
        mm = an.get("masters") or {}
        st = an.get("strands") or {}
        h = an.get("horizon_moves", self.center.settings.horizon // 2)
        dash = "–" if done or an.get("skipped") else "…"

        cell = self._cell

        def val(cp):
            return f"{fmt_cp(x, cp)} {side_word(x, cp)}".strip()
        single = self._single(x)                # dieselben Zahlen wie auf der Befundseite
        if single:
            root = dict(root, new_cp=single[0], old_cp=single[1])
        rows = [("", x["new_label"], x["old_label"]),
                (t("Stockfish (einzeln gerechnet)", "Stockfish (each on its own)") if single else t(f"Stockfish (Tiefe {root.get('depth', self.center.settings.root_depth)})",
                   f"Stockfish (depth {root.get('depth', self.center.settings.root_depth)})"),
                 val(root.get("new_cp")) if done or single else dash,
                 val(root.get("old_cp")) if done or single else dash),
                (t("Meisterpartien", "Master games"),
                 str(mm.get("new_games", 0)) if done else dash, str(mm.get("old_games", 0)) if done else dash),
                (t(f"nach {h} Zügen (Hauptlinie)", f"after {h} moves (main line)"),
                 val((st.get("new") or {}).get("main_cp")) if done else dash,
                 val((st.get("old") or {}).get("main_cp")) if done else dash),
                (t("ungünstigster Fall für dich", "worst case for you"),
                 val((st.get("new") or {}).get("worst_cp")) if done else dash,
                 val((st.get("old") or {}).get("worst_cp")) if done else dash)]
        if done:
            rows.append((t("dein Material danach", "your material then"), material_text(pr.material_balance(x, "new")),
                         material_text(pr.material_balance(x, "old"))))
        for r, (a, b, c) in enumerate(rows):
            self.table.addWidget(cell(a, hint=r > 0, align=QtCore.Qt.AlignLeft), r, 0)
            self.table.addWidget(cell(b, bold=True), r, 1)
            self.table.addWidget(cell(c, bold=r == 0), r, 2)
        self.table.setColumnStretch(0, 1)
        self.table_note.setText(sign_note(x["color"] == "white"))

    # ---------- Entscheidungen ----------
    def _pick_chapter(self, x: dict, title: str) -> str | None:
        chapters = self.center.locate(x)["chapters"]
        if not chapters:
            return None
        if len(chapters) == 1:
            return chapters[0]
        ch, ok = QtWidgets.QInputDialog.getItem(self, title, t("In welches Kapitel?", "Into which chapter?"),
                                                chapters, 0, False)
        return ch if ok else None

    def _fail(self, exc) -> None:
        if isinstance(exc, WrittenError):
            QtWidgets.QMessageBox.warning(self, t("Datei geändert", "File changed"), str(exc))
            self.refill()
            return
        QtWidgets.QMessageBox.warning(self, t("Nicht geändert", "Not changed"),
                                      t(f"{exc}\n\nDeine Datei ist unverändert.", f"{exc}\n\nYour file is unchanged."))

    def adopt_dialog(self, chapter: str | None = None, mode: str | None = None, ask: bool = True) -> dict | None:
        x = self.cur
        if x is None:
            return None
        chapter = chapter or self._pick_chapter(x, t("Als Variante aufnehmen", "Adopt as variation"))
        if not chapter:
            return None
        if ask:
            try:
                dlg = AdoptDialog(self, self.center, x, chapter)
            except Exception as exc:  # noqa: BLE001 — z. B. Zug steht schon im Kapitel: Grund zeigen
                self._fail(exc)
                return None
            if dlg.exec() != QtWidgets.QDialog.Accepted:
                return None
            mode = dlg.mode()
        try:
            rec = self.center.adopt(x, chapter, mode or padopt.MODE_SIDE)
        except Exception as exc:  # noqa: BLE001 — Datei bleibt unverändert, Grund zeigen
            self._fail(exc)
            return None
        self.refill()
        return rec

    def note_only(self, chapter: str | None = None) -> dict | None:
        x = self.cur
        if x is None:
            return None
        chapter = chapter or self._pick_chapter(x, t("Nur vermerken", "Note only"))
        if not chapter:
            return None
        try:
            rec = self.center.note(x, chapter)
        except Exception as exc:  # noqa: BLE001
            self._fail(exc)
            return None
        self.refill()
        return rec

    def reject(self) -> None:
        if self.cur is not None:
            self.center.reject(self.cur)
            self.refill()

    def reopen(self) -> None:
        if self.cur is not None:
            pid = self.cur["id"]
            self.center.reopen(self.cur)
            self.seg.setCurrentIndex(0)
            self.refill(pid)

    def undo(self) -> dict | None:
        if self.cur is None:
            return None
        try:
            res = self.center.undo(self.cur)
        except Exception as exc:  # noqa: BLE001
            self._fail(exc)
            return None
        self.refill()
        return res


class AdoptDialog(QtWidgets.QDialog):
    """Vorschau vor dem Aufnehmen (Entwurf E4): was dazukommt, was bleibt, wie geübt wird."""

    def __init__(self, parent, center: ProposalCenter, item: dict, chapter: str) -> None:
        super().__init__(parent)
        self.setWindowTitle(t("Als Variante aufnehmen", "Adopt as variation"))
        self.setMinimumWidth(620)
        lay = QtWidgets.QVBoxLayout(self)
        lay.setSpacing(10)
        p = center.plan(item, chapter, padopt.MODE_SIDE)
        head = QtWidgets.QLabel(t(f"{item['new_label']} in »{chapter}« aufnehmen",
                                  f"Adopt {item['new_label']} into »{chapter}«"))
        head.setObjectName("drilltitle")
        head.setWordWrap(True)
        lay.addWidget(head)

        def block(title, text):
            tl = QtWidgets.QLabel(title)
            tl.setObjectName("zugtitle")
            lay.addWidget(tl)
            bl = QtWidgets.QLabel(text)
            bl.setWordWrap(True)
            bl.setObjectName("drillhint")
            lay.addWidget(bl)

        where = t(f"Nach {p['where_text']}:\n", f"After {p['where_text']}:\n") if p.get("where_text") else ""
        block(t("Kommt dazu", "Added"),
              where + t(f"{p['line_text']}\n{len(p['line'])} Halbzüge, eine Runde, endet auf deinem eigenen Zug.",
                f"{p['line_text']}\n{len(p['line'])} plies, one round, ends on your own move."))
        warn = " ".join(w.lstrip("⚠ ") for w in (material_warning(item), master_warning(item)) if w)
        if warn:
            block(t("⚠ Achtung", "⚠ Please note"), warn)
        block(t("Bleibt unverändert", "Unchanged"),
              t(f"Dein {item['old_label']} mit allen Fortsetzungen ({p['old_paths']} Zugfolgen in diesem Kapitel), "
                "alle anderen Kapitel und Dateien, alle Kommentare.",
                f"Your {item['old_label']} with all continuations ({p['old_paths']} move sequences in this chapter), "
                "all other chapters and files, all comments."))
        open_ = pan.unanswered(item, center.known_own_moves(item), p["line"])
        if open_:
            nb = pr.board_after(list(item["path_uci"]) + [item["new_uci"]])
            parts = []
            for r in open_[:4]:
                txt = pr.move_label(nb, r["uci"])
                if r.get("new_answer"):
                    b2 = nb.copy()
                    b2.push(chess.Move.from_uci(r["uci"]))
                    txt += f" – Stockfish: {pr.move_label(b2, r['new_answer'])}"
                parts.append(txt)
            block(t("In dieser Datei noch ohne eigene Antwort", "In this file still without your own answer"),
                  t(f"Deine Antworten nach {item['old_label']} gelten hier nicht. Es fehlen:\n",
                    f"Your answers after {item['old_label']} do not apply here. Missing:\n")
                  + "\n".join(parts) + (t(f"\nund {len(open_) - 4} weitere", f"\nand {len(open_) - 4} more")
                                           if len(open_) > 4 else ""))
        block(t("Beim Üben", "When practising"),
              t(f"Beide Züge gelten als richtig. {p['own_new_positions']} neue Stellungen zählen zum Tageslimit "
                "für Neues.",
                f"Both moves count as correct. {p['own_new_positions']} new positions count toward the daily "
                "limit for new ones."))
        block(t("Zur Sicherheit", "For safety"),
              t("Vorher wird die Datei gesichert; fehlte danach eine alte Zugfolge, würde nichts geschrieben. "
                "»Aufnahme zurücknehmen« entfernt genau diese Züge wieder.",
                "The file is backed up first; if an old move sequence went missing, nothing would be written. "
                "»Undo adoption« removes exactly these moves."))
        self.side_rb = QtWidgets.QRadioButton(t(f"als Nebenvariante (dein {item['old_label']} bleibt Hauptzug)",
                                                f"as a sideline (your {item['old_label']} stays the main move)"))
        self.main_rb = QtWidgets.QRadioButton(t("als neuer Hauptzug (wird beim Üben gezeigt)",
                                                "as the new main move (shown when practising)"))
        self.side_rb.setChecked(True)
        lay.addWidget(self.side_rb)
        lay.addWidget(self.main_rb)
        bb = QtWidgets.QDialogButtonBox()
        bb.addButton(t("Abbrechen", "Cancel"), QtWidgets.QDialogButtonBox.RejectRole)
        ok = bb.addButton(t("Aufnehmen", "Adopt"), QtWidgets.QDialogButtonBox.AcceptRole)
        ok.setObjectName("primary")
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    def showEvent(self, event) -> None:  # noqa: N802
        """Höhe nach dem umbrochenen Text bei wirklicher Breite — sonst schneidet Qt Zeilen ab."""
        super().showEvent(event)
        for lab in self.findChildren(QtWidgets.QLabel):
            lab.ensurePolished()
        self.layout().invalidate()
        need = self.layout().totalHeightForWidth(self.width())
        self.setMinimumHeight(need)
        self.resize(self.width(), need)

    def mode(self) -> str:
        return padopt.MODE_MAIN if self.main_rb.isChecked() else padopt.MODE_SIDE
