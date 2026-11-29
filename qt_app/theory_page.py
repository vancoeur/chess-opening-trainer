"""Oberfläche des Theorieanalyse-Modus (eigene Seite).

Auswahl (ganzes Repertoire / eine PGN-Datei / einzelne Kapitel), Repertoirefarbe,
Analyseprofil, strenge PGN-Freigabe als Pflicht, Start/Abbruch, Fortschritt und
eine filter- und sortierbare Ergebnisübersicht mit Brett. Die Fachlogik steckt in
``opening_trainer/theory.py``; hier wird nur bedient und angezeigt. Am Repertoire
wird NICHTS verändert.
"""
from __future__ import annotations

import chess
from PySide6 import QtCore, QtWidgets

from opening_trainer import pgn_errors
from opening_trainer import theory as th
from opening_trainer.engine_config import PROFILE_ORDER
from qt_app.board_view import BoardView
from qt_app.i18n import t

SCOPE_ALL, SCOPE_FILE, SCOPE_CHAPTERS = "all", "file", "chapters"
VIEW_OWN, VIEW_OPP, VIEW_END = "own", "opp", "end"

_PRIO_TEXT = {
    th.PRIO_NONE: ("–", "–"),
    th.PRIO_CHECK: ("untersuchen", "investigate"),
    th.PRIO_HIGH: ("hoch", "high"),
    th.PRIO_URGENT: ("dringend", "urgent"),
    th.PRIO_MATE: ("MATT", "MATE"),
}
_STATE_TEXT = {
    th.STATE_IDLE: ("bereit", "ready"),
    th.STATE_RUNNING: ("läuft …", "running …"),
    th.STATE_DONE: ("✓ vollständig abgeschlossen", "✓ completed"),
    th.STATE_DONE_PARTIAL: ("⚠ durchgelaufen, aber nicht alle Stellungen vollständig analysiert",
                            "⚠ finished, but not all positions were analysed completely"),
    th.STATE_CANCELLED: ("⏹ abgebrochen — Ergebnis unvollständig", "⏹ cancelled — incomplete result"),
    th.STATE_FAILED: ("✗ fehlgeschlagen — Ergebnis unvollständig", "✗ failed — incomplete result"),
}


def prio_text(p: str) -> str:
    de, en = _PRIO_TEXT.get(p, (p, p))
    return t(de, en)


def state_text(s: str) -> str:
    de, en = _STATE_TEXT.get(s, (s, s))
    return t(de, en)


_VERDICT_TEXT = {
    "ok": ("in Ordnung", "fine"), "ungenau": ("ungenau", "inaccurate"), "patzer": ("Fehler", "mistake"),
    "matt_verpasst": ("Matt verpasst", "missed mate"), "ins_matt": ("läuft ins Matt", "walks into mate"),
}


def verdict_text(v: str | None) -> str:
    if not v:
        return "—"
    de, en = _VERDICT_TEXT.get(v, (v, v))
    return t(de, en)


def eval_text(ev, color=chess.WHITE) -> str:
    """Bewertung aus Weiß-Sicht lesbar (Matt gesondert)."""
    if ev is None:
        return "—"
    if ev.is_mate:
        m = ev.mate_for(chess.WHITE)
        if m == 0:
            return t("Matt", "mate")
        return f"#{m}" if m > 0 else f"#-{-m}"
    return f"{ev.cp_for(chess.WHITE) / 100:+.2f}"


class _SortItem(QtWidgets.QTableWidgetItem):
    """Tabellenzelle mit eigenem Sortierschlüssel (Zahlen/Priorität richtig sortieren)."""

    def __init__(self, text: str, key=None) -> None:
        super().__init__(text)
        self._key = key if key is not None else text
        self.setFlags(self.flags() & ~QtCore.Qt.ItemIsEditable)

    def __lt__(self, other):  # noqa: D401
        a, b = self._key, getattr(other, "_key", other.text())
        try:
            return a < b
        except TypeError:
            return str(a) < str(b)


class TheoryWorker(QtCore.QObject):
    """Führt ``TheoryRunner`` im Hintergrund-Thread aus (eigene Engine)."""

    progress = QtCore.Signal(object)     # theory.Progress (Kopie)
    finished = QtCore.Signal(object)     # theory.TheoryReport
    failed = QtCore.Signal(str)

    def __init__(self, plan, profile, cache_path, compare: bool = True) -> None:
        super().__init__()
        self._plan, self._profile, self._cache_path = plan, profile, cache_path
        self._compare = compare
        self._cancel = False

    def cancel(self) -> None:
        self._cancel = True

    @QtCore.Slot()
    def run(self) -> None:
        import copy
        import chess.engine
        from opening_trainer.analysis_cache import AnalysisCache
        from qt_app.engine import find_stockfish
        sf = find_stockfish()
        if sf is None:
            self.failed.emit("nostockfish")
            return
        try:
            engine = chess.engine.SimpleEngine.popen_uci(str(sf))
        except Exception as exc:  # noqa: BLE001
            self.failed.emit(str(exc))
            return
        cache = AnalysisCache.load(self._cache_path) if self._cache_path else None

        def save() -> None:
            if cache is not None:
                try:
                    cache.save(self._cache_path)
                except OSError:
                    pass

        try:
            runner = th.TheoryRunner(
                self._plan, engine, self._profile, engine_path=str(sf), cache=cache,
                on_progress=lambda p: self.progress.emit(copy.copy(p)),
                should_cancel=lambda: self._cancel, on_save=save,
                compare_same_conditions=self._compare)
            report = runner.run()
        finally:
            try:
                engine.quit()
            except Exception:  # noqa: BLE001
                pass
        self.finished.emit(report)


class TheoryPage(QtWidgets.QWidget):
    def __init__(self, win) -> None:
        super().__init__()
        self.win = win                     # MainWindow (Bäume, Einstellungen, Protokoll)
        self.report: th.TheoryReport | None = None
        self._thread = None
        self._worker = None
        self._running_progress: th.Progress | None = None
        self._clock = QtCore.QElapsedTimer()
        self._build()

    # ---------- Aufbau ----------
    def _build(self) -> None:
        outer = QtWidgets.QVBoxLayout(self)
        outer.setContentsMargins(26, 22, 26, 22)
        outer.setSpacing(10)
        head = QtWidgets.QHBoxLayout()
        back = QtWidgets.QPushButton(t("‹  Zurück", "‹  Back"))
        back.setObjectName("more")
        back.clicked.connect(self.win._go_back)
        head.addWidget(back, 0, QtCore.Qt.AlignLeft)
        head.addStretch(1)
        outer.addLayout(head)
        title = QtWidgets.QLabel(t("Theorieanalyse", "Theory analysis"))
        title.setObjectName("name")
        outer.addWidget(title)
        sub = QtWidgets.QLabel(t(
            "Stockfish untersucht dein Repertoire systematisch: jeden eigenen Zug, jede "
            "Gegnerstellung und jedes Variantenende. Die Prioritäten zeigen, wo sich ein "
            "Blick lohnt — sie lehnen keinen Zug ab und ändern nichts an deinem Repertoire.",
            "Stockfish examines your repertoire systematically: every own move, every "
            "opponent position and every variation end. Priorities show where a look is "
            "worthwhile — they reject no move and change nothing in your repertoire."))
        sub.setObjectName("hint")
        sub.setWordWrap(True)
        outer.addWidget(sub)

        # Auswahl
        sel = QtWidgets.QGridLayout()
        self.scope = QtWidgets.QComboBox()
        self.scope.addItem(t("Ganzes Repertoire (eine Farbe)", "Whole repertoire (one colour)"), SCOPE_ALL)
        self.scope.addItem(t("Eine PGN-Datei", "One PGN file"), SCOPE_FILE)
        self.scope.addItem(t("Einzelne Kapitel", "Single chapters"), SCOPE_CHAPTERS)
        self.color = QtWidgets.QComboBox()
        self.color.addItem(t("Weiß", "White"), chess.WHITE)
        self.color.addItem(t("Schwarz", "Black"), chess.BLACK)
        self.file = QtWidgets.QComboBox()
        self.profile = QtWidgets.QComboBox()
        for key in PROFILE_ORDER:
            de, en = self.win._PROFILE_LABELS[key]
            self.profile.addItem(t(de, en), key)
        self.profile.setCurrentIndex(PROFILE_ORDER.index("theorie"))
        edit_prof = QtWidgets.QPushButton(t("Profil bearbeiten …", "Edit profile …"))
        edit_prof.clicked.connect(self.win._show_engine_settings)
        self.history = QtWidgets.QCheckBox(t("historienbezogen (Zugverlauf zählt)", "history-based (move order counts)"))
        self.compare = QtWidgets.QCheckBox(t("kritische Züge unter gleichen Suchbedingungen vergleichen",
                                             "compare critical moves under equal search conditions"))
        self.compare.setChecked(True)
        sel.addWidget(QtWidgets.QLabel(t("Umfang:", "Scope:")), 0, 0)
        sel.addWidget(self.scope, 0, 1)
        sel.addWidget(QtWidgets.QLabel(t("Repertoirefarbe:", "Repertoire colour:")), 0, 2)
        sel.addWidget(self.color, 0, 3)
        sel.addWidget(QtWidgets.QLabel(t("Datei:", "File:")), 1, 0)
        sel.addWidget(self.file, 1, 1, 1, 3)
        sel.addWidget(QtWidgets.QLabel(t("Profil:", "Profile:")), 2, 0)
        sel.addWidget(self.profile, 2, 1)
        sel.addWidget(edit_prof, 2, 2)
        sel.addWidget(self.history, 3, 1, 1, 3)
        sel.addWidget(self.compare, 4, 1, 1, 3)
        outer.addLayout(sel)
        self.chapters = QtWidgets.QListWidget()
        self.chapters.setMaximumHeight(110)
        outer.addWidget(self.chapters)

        self.release = QtWidgets.QLabel("")
        self.release.setWordWrap(True)
        outer.addWidget(self.release)
        row = QtWidgets.QHBoxLayout()
        self.start_btn = QtWidgets.QPushButton(t("▶  Analyse starten", "▶  Start analysis"))
        self.start_btn.clicked.connect(self.start)
        self.cancel_btn = QtWidgets.QPushButton(t("Abbrechen", "Cancel"))
        self.cancel_btn.setObjectName("more")
        self.cancel_btn.clicked.connect(self.cancel)
        self.cancel_btn.setVisible(False)
        row.addWidget(self.start_btn)
        row.addWidget(self.cancel_btn)
        row.addStretch(1)
        outer.addLayout(row)
        self.status = QtWidgets.QLabel(t("Noch keine Analyse.", "No analysis yet."))
        self.status.setWordWrap(True)
        outer.addWidget(self.status)

        # Ergebnisse
        filt = QtWidgets.QHBoxLayout()
        self.view = QtWidgets.QComboBox()
        self.view.addItem(t("Eigene Züge", "Own moves"), VIEW_OWN)
        self.view.addItem(t("Gegnerische Stellungen", "Opponent positions"), VIEW_OPP)
        self.view.addItem(t("Variantenenden", "Variation ends"), VIEW_END)
        self.min_prio = QtWidgets.QComboBox()
        self.min_prio.addItem(t("alle Prioritäten", "all priorities"), -1)
        for p in (th.PRIO_CHECK, th.PRIO_HIGH, th.PRIO_URGENT):
            self.min_prio.addItem(t("ab ", "from ") + prio_text(p), th.PRIO_RANK[p])
        self.min_prio.addItem(t("nur Matt", "mate only"), 99)
        self.text_filter = QtWidgets.QLineEdit()
        self.text_filter.setPlaceholderText(t("Filter: Kapitel, Zug, Pfad …", "Filter: chapter, move, path …"))
        for w in (self.view, self.min_prio):
            filt.addWidget(w)
        filt.addWidget(self.text_filter, 1)
        outer.addLayout(filt)
        split = QtWidgets.QHBoxLayout()
        self.table = QtWidgets.QTableWidget()
        self.table.setSortingEnabled(True)
        self.table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QtWidgets.QAbstractItemView.SingleSelection)
        self.table.verticalHeader().setVisible(False)
        self.table.itemSelectionChanged.connect(self._show_selected)
        split.addWidget(self.table, 3)
        # Brett + Details in einem eigenen, scrollbaren Bereich: das Brett hat eine
        # feste Größe, der Text darunter darf es nie überdecken.
        side_w = QtWidgets.QWidget()
        side = QtWidgets.QVBoxLayout(side_w)
        side.setContentsMargins(0, 0, 0, 0)
        self.board = BoardView(square_size=36, margin=14)
        side.addWidget(self.board, 0, QtCore.Qt.AlignTop | QtCore.Qt.AlignHCenter)
        self.detail = QtWidgets.QLabel("")
        self.detail.setWordWrap(True)
        self.detail.setTextInteractionFlags(QtCore.Qt.TextSelectableByMouse)
        self.detail.setAlignment(QtCore.Qt.AlignTop)
        side.addWidget(self.detail)
        side.addStretch(1)
        scroll = QtWidgets.QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QtWidgets.QFrame.NoFrame)
        scroll.setWidget(side_w)
        scroll.setMinimumWidth(self.board.width() + 24)
        split.addWidget(scroll, 1)
        outer.addLayout(split, 1)

        self.scope.currentIndexChanged.connect(self.refresh_selection)
        self.file.currentIndexChanged.connect(self.refresh_selection)
        self.color.currentIndexChanged.connect(self._update_release)
        self.chapters.itemChanged.connect(lambda _i: self._update_release())
        self.view.currentIndexChanged.connect(self.fill_table)
        self.min_prio.currentIndexChanged.connect(self.fill_table)
        self.text_filter.textChanged.connect(self.fill_table)
        self._tick = QtCore.QTimer(self)
        self._tick.setInterval(1000)
        self._tick.timeout.connect(self._render_progress)

    # ---------- Auswahl ----------
    @staticmethod
    def source_of(tree) -> str:
        return tree.headers.get("_source") or tree.headers.get("_from_source") or ""

    def refresh_selection(self) -> None:
        """Dateiliste/Kapitelliste passend zum Umfang neu füllen."""
        trees = self.win.tree_store.all()
        files = sorted({self.source_of(tr) for tr in trees if self.source_of(tr)})
        cur = self.file.currentData()
        self.file.blockSignals(True)
        self.file.clear()
        for f in files:
            self.file.addItem(f, f)
        if cur in files:
            self.file.setCurrentIndex(files.index(cur))
        self.file.blockSignals(False)
        scope = self.scope.currentData()
        self.file.setEnabled(scope != SCOPE_ALL)
        self.chapters.setVisible(scope == SCOPE_CHAPTERS)
        self.chapters.blockSignals(True)
        self.chapters.clear()
        if scope == SCOPE_CHAPTERS:
            f = self.file.currentData()
            for tr in trees:
                if f and self.source_of(tr) != f:
                    continue
                it = QtWidgets.QListWidgetItem(tr.name or t("(ohne Namen)", "(unnamed)"))
                it.setData(QtCore.Qt.UserRole, tr.id)
                it.setFlags(it.flags() | QtCore.Qt.ItemIsUserCheckable)
                it.setCheckState(QtCore.Qt.Unchecked)
                self.chapters.addItem(it)
        self.chapters.blockSignals(False)
        if scope == SCOPE_FILE:                 # Farbe aus der Datei vorschlagen
            sides = [tr.side for tr in trees if self.source_of(tr) == self.file.currentData()]
            if sides:
                dominant = max(set(sides), key=sides.count)
                if dominant in ("white", "black"):
                    self.color.setCurrentIndex(0 if dominant == "white" else 1)
        if scope == SCOPE_ALL:                  # gewählte Farbe ohne Repertoire? -> die andere vorschlagen
            want = "white" if self.color.currentData() == chess.WHITE else "black"
            other = "black" if want == "white" else "white"
            if not any(tr.side == want for tr in trees) and any(tr.side == other for tr in trees):
                self.color.setCurrentIndex(0 if other == "white" else 1)
        self._update_release()

    def selected_trees(self) -> list:
        trees = self.win.tree_store.all()
        scope = self.scope.currentData()
        color = self.color.currentData()
        if scope == SCOPE_ALL:
            want = "white" if color == chess.WHITE else "black"
            return [tr for tr in trees if tr.side == want]
        if scope == SCOPE_FILE:
            f = self.file.currentData()
            return [tr for tr in trees if f and self.source_of(tr) == f]
        ids = {self.chapters.item(i).data(QtCore.Qt.UserRole) for i in range(self.chapters.count())
               if self.chapters.item(i).checkState() == QtCore.Qt.Checked}
        return [tr for tr in trees if tr.id in ids]

    def release_status(self, trees) -> tuple[bool, str]:
        """Strenge PGN-Freigabe ist PFLICHT (unabhängig vom Menü-Schalter)."""
        if not trees:
            return False, t("Nichts ausgewählt.", "Nothing selected.")
        files = sorted({self.source_of(tr) for tr in trees if self.source_of(tr)})
        issues = [i for i in self.win._pgn_issues if i.file in files or not i.file]
        status = pgn_errors.theory_release(issues, files, strict=True)
        blocked = [s for s in status if not s.released]
        if blocked:
            names = ", ".join(s.file or t("(Abgleich)", "(sync)") for s in blocked)
            n = sum(len(s.issues) for s in blocked)
            return False, t(
                f"✗ Keine Freigabe zur Theorieanalyse (strenge PGN-Prüfung): {n} Importproblem(e) in {names}. "
                "Details: Datei → PGN-Fehlerprotokoll. Bitte die PGN-Datei korrigieren.",
                f"✗ Not released for theory analysis (strict PGN validation): {n} import problem(s) in {names}. "
                "Details: File → PGN error log. Please fix the PGN file.")
        return True, t(f"✓ Freigegeben: {len(trees)} Kapitel, alle PGN-Dateien vollständig eingelesen.",
                       f"✓ Released: {len(trees)} chapter(s), all PGN files read completely.")

    def _update_release(self) -> None:
        ok, text = self.release_status(self.selected_trees())
        self.release.setText(text + self.win._engine_fallback_note())
        self.start_btn.setEnabled(ok and self._thread is None)

    # ---------- Lauf ----------
    def start(self) -> None:
        if self._thread is not None:
            return
        trees = self.selected_trees()
        ok, text = self.release_status(trees)
        if not ok:                               # Pflicht-Tor, auch wenn der Knopf umgangen wird
            self.release.setText(text)
            return
        profile = self.win.engine_settings.profile(self.profile.currentData())
        plan = th.build_plan(trees, self.color.currentData(), self.history.isChecked())
        if plan.total == 0:
            self.status.setText(t("Die Auswahl enthält keine Züge.", "The selection contains no moves."))
            return
        self.report = None
        self.table.setRowCount(0)
        self._running_progress = th.Progress(total=plan.total, state=th.STATE_RUNNING)
        self._clock.start()
        self._thread = QtCore.QThread(self)
        self._worker = TheoryWorker(plan, profile, self.win.analysis_cache_path, self.compare.isChecked())
        self._worker.moveToThread(self._thread)
        self._thread.started.connect(self._worker.run)
        self._worker.progress.connect(self._on_progress)
        self._worker.finished.connect(self._on_finished)
        self._worker.failed.connect(self._on_failed)
        self.start_btn.setEnabled(False)
        self.cancel_btn.setVisible(True)
        self._render_progress()
        self._tick.start()
        self._thread.start()

    def cancel(self) -> None:
        if self._worker is not None:
            self._worker.cancel()
            self.status.setText(self.status.text() + t("  ·  wird abgebrochen …", "  ·  cancelling …"))

    def _teardown(self) -> None:
        self._tick.stop()
        if self._thread is not None:
            self._thread.quit()
            if not self._thread.wait(5000):
                self._thread.terminate()
                self._thread.wait()
        self._thread = None
        self._worker = None
        self.cancel_btn.setVisible(False)
        self._update_release()

    def stop(self) -> None:
        """Beim Programmende: Lauf abbrechen und Thread sauber beenden."""
        if self._worker is not None:
            self._worker.cancel()
        self._teardown()

    def _on_progress(self, prog) -> None:
        self._running_progress = prog
        self._render_progress()

    def progress_text(self, p: th.Progress, elapsed: float | None = None) -> str:
        secs = int(p.elapsed_s if elapsed is None else elapsed)
        clock = f"{secs // 3600:d}:{secs // 60 % 60:02d}:{secs % 60:02d}"
        lines = [
            t(f"Zustand: {state_text(p.state)}", f"State: {state_text(p.state)}"),
            t(f"Stellungen: {p.total} gesamt · {p.done} vollständig analysiert · davon {p.from_cache} aus dem Cache · "
              f"{p.incomplete} unvollständig · {p.remaining} noch ungeprüft · Zeit {clock}",
              f"Positions: {p.total} total · {p.done} fully analysed · of which {p.from_cache} from cache · "
              f"{p.incomplete} incomplete · {p.remaining} still unchecked · time {clock}"),
        ]
        if p.current_chapter or p.current_path:
            lines.append(t(f"Kapitel: {p.current_chapter} · Variante: {p.current_path or '(Startstellung)'}",
                           f"Chapter: {p.current_chapter} · variation: {p.current_path or '(start position)'}"))
        return "\n".join(lines)

    def _render_progress(self) -> None:
        p = self._running_progress
        if p is None:
            return
        elapsed = self._clock.elapsed() / 1000 if self._clock.isValid() and self._thread is not None else None
        self.status.setText(self.progress_text(p, elapsed))

    def _on_finished(self, report) -> None:
        self._teardown()
        self.report = report
        self._running_progress = report.progress
        text = self.progress_text(report.progress)
        if report.message:
            text += "\n" + t("Fehler: ", "Error: ") + report.message
        if report.state in (th.STATE_CANCELLED, th.STATE_FAILED):
            text += "\n" + t("Ein neuer Start setzt fort: schon vollständig analysierte Stellungen kommen aus dem Cache.",
                             "Starting again resumes: positions already analysed completely come from the cache.")
        self.status.setText(text + self.win._engine_fallback_note())
        self.fill_table()

    def _on_failed(self, msg: str) -> None:
        self._teardown()
        if msg == "nostockfish":
            msg = t("Stockfish nicht gefunden.", "Stockfish not found.")
        self.status.setText(state_text(th.STATE_FAILED) + " — " + msg)

    # ---------- Ergebnisse ----------
    def _rows(self):
        if self.report is None:
            return [], []
        view = self.view.currentData()
        if view == VIEW_OWN:
            heads = [t("Priorität", "Priority"), t("Kapitel", "Chapter"), t("Variantenpfad", "Variation path"),
                     t("Zug", "Move no."), t("Repertoirezug", "Repertoire move"),
                     t("Engine-Empfehlung", "Engine choice"), t("Bewertung", "Evaluation"),
                     t("Verlust (cp)", "Loss (cp)"), t("Tiefe", "Depth"), t("Suche", "Search")]
            rows = []
            for r in self.report.own:
                search = t("gleich", "same") if r.same_search else t("getrennt (root_moves)", "separate (root_moves)")
                if r.compare_loss_cp is not None or r.compare_verdict:
                    cmp = (f"{r.compare_loss_cp} cp" if r.compare_loss_cp is not None
                           else verdict_text(r.compare_verdict))
                    search += t(f" · Vergleich gleiche Suche: {cmp}", f" · same-search comparison: {cmp}")
                if not r.complete:
                    search += t(" · unvollständig", " · incomplete")
                loss = r.loss_cp
                rows.append(([
                    (prio_text(r.priority), th.PRIO_RANK[r.priority]), (r.chapter, r.chapter),
                    (r.path or t("(Start)", "(start)"), r.path), (str(r.move_number), r.move_number),
                    (r.move_san, r.move_san), (r.best_san or "—", r.best_san or ""),
                    (eval_text(r.move_eval), r.move_eval.cp_for(chess.WHITE) if r.move_eval and not r.move_eval.is_mate else 0),
                    ("—" if loss is None else str(loss), -1 if loss is None else loss),
                    (str(r.reached_depth or "—"), r.reached_depth or 0), (search, search)],
                    r, th.PRIO_RANK[r.priority], r.fen))
            return heads, rows
        if view == VIEW_OPP:
            heads = [t("Priorität", "Priority"), t("Kapitel", "Chapter"), t("Variantenpfad", "Variation path"),
                     t("Zug", "Move no."), t("Vorhandene Antworten", "Existing replies"),
                     t("Fehlende gegnerische Fortsetzungen", "Missing opponent continuations"),
                     t("Stärkste Fortsetzung", "Strongest continuation"), t("Bewertung", "Evaluation"),
                     t("Tiefe", "Depth")]
            rows = []
            for r in self.report.opponent:
                existing = ", ".join(f"{s} ({eval_text(e)})" for s, e in r.existing)
                missing = ", ".join(
                    f"{m.san} ({eval_text(m.eval)}"
                    + (f", {m.diff_cp:+d}" if m.diff_cp is not None else (", Matt" if m.mate_flag else "")) + ")"
                    for m in r.missing) or "—"
                best = r.strongest[0] if r.strongest else None
                rows.append(([
                    (prio_text(r.priority), th.PRIO_RANK[r.priority]), (r.chapter, r.chapter),
                    (r.path or t("(Start)", "(start)"), r.path), (str(r.move_number), r.move_number),
                    (existing, existing), (missing, missing), (best.san if best else "—", best.san if best else ""),
                    (eval_text(best.eval) if best else "—", best.eval.cp_for(chess.WHITE) if best and not best.eval.is_mate else 0),
                    (str(r.reached_depth or "—"), r.reached_depth or 0)],
                    r, th.PRIO_RANK[r.priority], r.fen))
            return heads, rows
        heads = [t("Kapitel", "Chapter"), t("Variantenpfad", "Variation path"), t("Zug", "Move no."),
                 t("Bewertung", "Evaluation"), t("Beste Fortsetzung", "Best continuation"), t("Tiefe", "Depth")]
        rows = []
        for r in self.report.endpoints:
            cont = " ".join(r.pv_san) if r.pv_san else ({"checkmate": t("Matt", "mate"),
                                                          "stalemate": t("Patt", "stalemate")}.get(r.terminal, "—"))
            rows.append(([(r.chapter, r.chapter), (r.path, r.path), (str(r.move_number), r.move_number),
                          (eval_text(r.eval), r.eval.cp_for(chess.WHITE) if r.eval and not r.eval.is_mate else 0),
                          (cont, cont), (str(r.reached_depth or "—"), r.reached_depth or 0)],
                         r, 0, r.fen))
        return heads, rows

    def fill_table(self) -> None:
        heads, rows = self._rows()
        need = self.min_prio.currentData()
        needle = self.text_filter.text().strip().lower()
        shown = []
        for cells, obj, rank, fen in rows:
            if need == 99 and rank != th.PRIO_RANK[th.PRIO_MATE]:
                continue
            if need not in (-1, 99) and rank < need:
                continue
            if needle and not any(needle in c[0].lower() for c in cells):
                continue
            shown.append((cells, obj, fen))
        self.table.setSortingEnabled(False)
        self.table.clear()
        self.table.setColumnCount(len(heads))
        self.table.setHorizontalHeaderLabels(heads)
        # linksbündig: bei sehr breiten Spalten (Variantenpfad) stünde die Überschrift
        # sonst mittig außerhalb des sichtbaren Bereichs
        self.table.horizontalHeader().setDefaultAlignment(QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter)
        self.table.setRowCount(len(shown))
        for r, (cells, obj, fen) in enumerate(shown):
            for c, (text, key) in enumerate(cells):
                it = _SortItem(text, key)
                if c == 0:
                    it.setData(QtCore.Qt.UserRole, obj)
                self.table.setItem(r, c, it)
        self.table.setSortingEnabled(True)
        self.table.resizeColumnsToContents()

    def _show_selected(self) -> None:
        """Stellung des gewählten Eintrags aufs Brett übernehmen + Details zeigen."""
        rows = self.table.selectionModel().selectedRows() if self.table.selectionModel() else []
        if not rows:
            return
        obj = self.table.item(rows[0].row(), 0).data(QtCore.Qt.UserRole)
        self.show_result(obj)

    def show_result(self, obj) -> None:
        board = chess.Board(obj.fen)
        last = None
        if isinstance(obj, th.OwnMoveResult):
            mv = chess.Move.from_uci(obj.move_uci)
            last = (mv.from_square, mv.to_square)
        self.board.set_flipped(self.color.currentData() == chess.BLACK)
        self.board.set_board(board, last_move=None)
        if last:
            self.board.show_solution(*last)        # Repertoirezug markieren
        lines = [f"FEN: {obj.fen}"]
        cands = getattr(obj, "candidates", None) or getattr(obj, "strongest", None) or ()
        if cands:
            lines.append(t("Engine-Kandidaten (Weiß-Sicht, erreichte Tiefe, Fortsetzung):",
                           "Engine candidates (White's view, depth reached, continuation):"))
        for c in cands:
            lines.append(f"{c.rank}. {c.san}  {eval_text(c.eval)}  (d{c.depth})  " + " ".join(c.pv_san))
        if isinstance(obj, th.OwnMoveResult):
            lines.insert(1, t(f"Repertoirezug {obj.move_san}: {eval_text(obj.move_eval)} · Verlust "
                              f"{'—' if obj.loss_cp is None else obj.loss_cp} cp · Urteil: {verdict_text(obj.verdict)}"
                              f" · Priorität: {prio_text(obj.priority)}",
                              f"Repertoire move {obj.move_san}: {eval_text(obj.move_eval)} · loss "
                              f"{'—' if obj.loss_cp is None else obj.loss_cp} cp · verdict: {verdict_text(obj.verdict)}"
                              f" · priority: {prio_text(obj.priority)}"))
            if not obj.same_search:
                lines.insert(2, t("Hinweis: Repertoirezug in getrennter Suche (root_moves) bewertet — "
                                  "abweichende Suchbedingungen.",
                                  "Note: repertoire move evaluated in a separate search (root_moves) — "
                                  "different search conditions."))
                if obj.compare_verdict is not None:
                    cl = "—" if obj.compare_loss_cp is None else obj.compare_loss_cp
                    lines.insert(3, t(f"Gegenprobe unter gleichen Suchbedingungen ({obj.best_san} und "
                                      f"{obj.move_san} in EINER Suche): Verlust {cl} cp · "
                                      f"Urteil: {verdict_text(obj.compare_verdict)}",
                                      f"Cross-check under equal search conditions ({obj.best_san} and "
                                      f"{obj.move_san} in ONE search): loss {cl} cp · "
                                      f"verdict: {verdict_text(obj.compare_verdict)}"))
        if isinstance(obj, th.OpponentResult) and obj.missing:
            lines.append(t("Fehlende Kandidaten sind Untersuchungskandidaten, keine festgestellten Lücken.",
                           "Missing candidates are things to investigate, not confirmed gaps."))
        self.detail.setText("\n".join(lines))
        self.shown_fen = obj.fen
