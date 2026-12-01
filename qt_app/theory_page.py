"""Oberfläche des Theorieanalyse-Modus (eigene Seite).

Auswahl (ganzes Repertoire / eine PGN-Datei / einzelne Kapitel), Repertoirefarbe,
Analyseprofil, strenge PGN-Freigabe als Pflicht, Start/Abbruch, Fortschritt und
eine filter- und sortierbare Ergebnisübersicht mit Brett. Die Fachlogik steckt in
``opening_trainer/theory.py``; hier wird nur bedient und angezeigt. Am Repertoire
wird NICHTS verändert.
"""
from __future__ import annotations

import chess
from PySide6 import QtCore, QtGui, QtWidgets

from opening_trainer import pgn_errors
from opening_trainer import theory as th
from opening_trainer import theory_export as tx
from opening_trainer.engine_config import PROFILE_ORDER
from qt_app.board_view import BoardView
from qt_app import ui_style
from qt_app.i18n import t
from qt_app.theory_db_ui import VIEW_DB, DbPanelMixin
from qt_app.theory_rev_ui import VIEW_REV, RevisionPanelMixin

SCOPE_ALL, SCOPE_FILE, SCOPE_CHAPTERS = "all", "file", "chapters"
VIEW_OWN, VIEW_OPP, VIEW_END, VIEW_SUM = "own", "opp", "end", "sum"
CRIT_REL, CRIT_ABS, CRIT_MAX = "rel", "abs", "max"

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


def _ev_key(ev):
    """Sortierschlüssel einer Bewertung (Weiß-Sicht; Matt jenseits aller cp-Werte)."""
    if ev is None:
        return 0
    return ev.white.score(mate_score=100000)


def _ev_short(d) -> str:
    if not d:
        return "—"
    if d["type"] == "mate":
        return f"#{d['mate_white']}"
    return f"{d['cp_white'] / 100:+.2f}"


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

    def __init__(self, plan, profile, cache_path, compare: bool = True,
                 thresholds: th.ThresholdSettings | None = None) -> None:
        super().__init__()
        self._plan, self._profile, self._cache_path = plan, profile, cache_path
        self._compare = compare
        self._thr = thresholds or th.ThresholdSettings()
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
                compare_same_conditions=self._compare,
                thresholds=self._thr.relative, abs_thresholds=self._thr.absolute)
            report = runner.run()
        finally:
            try:
                engine.quit()
            except Exception:  # noqa: BLE001
                pass
        self.finished.emit(report)


class ReferenceWorker(QtCore.QObject):
    """Referenzanalyse EINER Stellung im Hintergrund (eigene Engine)."""

    finished = QtCore.Signal(object)     # theory.ReferenceResult
    failed = QtCore.Signal(str)

    def __init__(self, obj, profile, thresholds: th.Thresholds, board=None, history: bool = False) -> None:
        super().__init__()
        self._obj, self._profile, self._thr = obj, profile, thresholds
        self._board, self._history = board, history
        self._cancel = False

    def cancel(self) -> None:
        self._cancel = True

    @QtCore.Slot()
    def run(self) -> None:
        import chess.engine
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
        try:
            res = th.reference_analysis(engine, self._obj, self._profile, str(sf),
                                        history=self._history, thresholds=self._thr,
                                        should_stop=lambda: self._cancel, board=self._board)
        except Exception as exc:  # noqa: BLE001
            self.failed.emit(f"{type(exc).__name__}: {exc}")
            return
        finally:
            try:
                engine.quit()
            except Exception:  # noqa: BLE001
                pass
        if self._cancel:
            self.failed.emit("cancelled")
        else:
            self.finished.emit(res)


class TheoryPage(RevisionPanelMixin, DbPanelMixin, QtWidgets.QWidget):
    def __init__(self, win) -> None:
        super().__init__()
        self.win = win                     # MainWindow (Bäume, Einstellungen, Protokoll)
        self.report: th.TheoryReport | None = None
        self._thread = None
        self._worker = None
        self._running_progress: th.Progress | None = None
        self._clock = QtCore.QElapsedTimer()
        self._pending_meta: dict = {}
        self.shown_obj = None
        self.thresholds = th.ThresholdSettings.load(self.settings_path())
        self._build()

    # ---------- Aufbau ----------
    def _build(self) -> None:
        # Die ganze Seite liegt in einem Scrollbereich: viele Bedienelemente dürfen das
        # Programmfenster nie breiter/höher machen als den Bildschirm (MacBook: 1440 pt).
        root = QtWidgets.QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        page_scroll = QtWidgets.QScrollArea()
        page_scroll.setWidgetResizable(True)
        page_scroll.setFrameShape(QtWidgets.QFrame.NoFrame)
        inner = QtWidgets.QWidget()
        page_scroll.setWidget(inner)
        root.addWidget(page_scroll)
        self._page_scroll = page_scroll
        outer = QtWidgets.QVBoxLayout(inner)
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
        self.scope = ui_style.Combo()
        self.scope.addItem(t("Ganzes Repertoire (eine Farbe)", "Whole repertoire (one colour)"), SCOPE_ALL)
        self.scope.addItem(t("Eine PGN-Datei", "One PGN file"), SCOPE_FILE)
        self.scope.addItem(t("Einzelne Kapitel", "Single chapters"), SCOPE_CHAPTERS)
        self.color = ui_style.Combo()
        self.color.addItem(t("Weiß", "White"), chess.WHITE)
        self.color.addItem(t("Schwarz", "Black"), chess.BLACK)
        self.file = ui_style.Combo()
        self.profile = ui_style.Combo()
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
        self.file_hint = QtWidgets.QLabel(t("(Datei wählbar bei Umfang »Eine PGN-Datei« oder »Einzelne Kapitel«)",
                                            "(file selectable with scope »One PGN file« or »Single chapters«)"))
        self.file_hint.setObjectName("hint")
        sel.addWidget(self.file_hint, 2, 1, 1, 3)
        sel.addWidget(QtWidgets.QLabel(t("Profil:", "Profile:")), 3, 0)
        sel.addWidget(self.profile, 3, 1)
        sel.addWidget(edit_prof, 3, 2)
        sel.addWidget(self.history, 4, 1, 1, 3)
        sel.addWidget(self.compare, 5, 1, 1, 3)
        sel.setColumnStretch(1, 3)                    # Auswahlfelder links bekommen den Platz,
        sel.setColumnStretch(3, 1)                    # nicht die kurze Farbauswahl rechts
        outer.addLayout(sel)
        self.chapters = QtWidgets.QListWidget()
        self.chapters.setMaximumHeight(110)
        outer.addWidget(self.chapters)

        self.release = QtWidgets.QLabel("")
        self.release.setWordWrap(True)
        outer.addWidget(self.release)
        # --- Arbeitsschritte ①–③ (eine Reihe) + Menüs für Seltenes ---
        self._make_db_widgets()
        self._make_rev_widgets()
        self.start_btn = QtWidgets.QPushButton(t("①  Engine-Analyse starten", "①  Start engine analysis"))
        self.start_btn.clicked.connect(self.start)
        self.cancel_btn = QtWidgets.QPushButton(t("Abbrechen", "Cancel"))
        self.cancel_btn.setObjectName("more")
        self.cancel_btn.clicked.connect(self.cancel)
        self.cancel_btn.setVisible(False)
        steps = QtWidgets.QHBoxLayout()
        for w in (self.start_btn, self.db_btn, self.rev_go_btn, self.cancel_btn):
            steps.addWidget(w)
        steps.addStretch(1)
        self.report_menu_btn = QtWidgets.QPushButton(t("Bericht", "Report"))
        self.settings_menu_btn = QtWidgets.QPushButton(t("Einstellungen", "Settings"))
        for b_ in (self.report_menu_btn, self.settings_menu_btn):
            b_.setObjectName("more")
            steps.addWidget(b_)
        rmenu = QtWidgets.QMenu(self)
        self.export_btn = rmenu.addAction(t("Exportieren (JSON · CSV · PGN) …", "Export (JSON · CSV · PGN) …"))
        self.export_btn.triggered.connect(lambda: self.export_report())
        self.save_btn = rmenu.addAction(t("Bericht speichern …", "Save report …"))
        self.save_btn.triggered.connect(lambda: self.save_report())
        self.open_btn = rmenu.addAction(t("Bericht öffnen …", "Open report …"))
        self.open_btn.triggered.connect(lambda: self.open_report())
        rmenu.addSeparator()
        self.rev_versions_btn = rmenu.addAction(t("Fassungen vergleichen …", "Compare versions …"))
        self.rev_versions_btn.triggered.connect(lambda: self.compare_versions_dialog())
        self.report_menu_btn.setMenu(rmenu)
        smenu = QtWidgets.QMenu(self)
        self.thr_btn = smenu.addAction(t("Prüfschwellen …", "Thresholds …"))
        self.thr_btn.triggered.connect(lambda: self.edit_thresholds())
        smenu.addAction(t("Engine-Profile …", "Engine profiles …")).triggered.connect(self.win._show_engine_settings)
        self.db_set_btn = smenu.addAction(t("Datenbank-Einstellungen …", "Database settings …"))
        self.db_set_btn.triggered.connect(lambda: self.edit_db_settings())
        smenu.addAction(t("🔑 Lichess-Token …", "🔑 Lichess token …")).triggered.connect(self.win._edit_lichess_token)
        self.settings_menu_btn.setMenu(smenu)
        outer.addLayout(steps)
        dbrow = QtWidgets.QHBoxLayout()
        dbrow.addWidget(QtWidgets.QLabel(t("Meisterpraxis für ②:", "Master practice for ②:")))
        dbrow.addWidget(self.db_profile, 1)
        dbrow.addWidget(self.db_refresh)
        outer.addLayout(dbrow)
        dbrow2 = QtWidgets.QHBoxLayout()              # eigener Platz, damit oben nichts gekürzt wird
        dbrow2.addWidget(self.db_supp_all_btn)
        dbrow2.addStretch(1)
        outer.addLayout(dbrow2)
        strow = QtWidgets.QHBoxLayout()
        st_lbl = QtWidgets.QLabel(t("Stand:", "Status:"))
        st_lbl.setObjectName("rowname")
        st_lbl.setAlignment(QtCore.Qt.AlignTop)
        self.status = QtWidgets.QLabel(t("Noch keine Analyse.", "No analysis yet."))
        self.status.setWordWrap(True)
        strow.addWidget(st_lbl, 0, QtCore.Qt.AlignTop)
        strow.addWidget(self.status, 1)
        outer.addLayout(strow)
        fsrow = QtWidgets.QHBoxLayout()                    # vier getrennte Abschlussstufen (Red-Team-Prüfung)
        fs_lbl = QtWidgets.QLabel(t("Abschluss:", "Completion:"))
        fs_lbl.setObjectName("rowname")
        self.final_lbl = QtWidgets.QLabel("—")
        self.final_lbl.setWordWrap(True)
        self.final_lbl.setToolTip(t("✓ erfüllt · ✗ offen · – entfällt (keine bestätigten Änderungen)",
                                    "✓ fulfilled · ✗ open · – not applicable (no confirmed changes)"))
        fsrow.addWidget(fs_lbl, 0, QtCore.Qt.AlignTop)
        fsrow.addWidget(self.final_lbl, 1)
        outer.addLayout(fsrow)
        self.ref_btn = QtGui.QAction(t("Referenzanalyse (Stockfish, gründlich)", "Reference analysis (Stockfish, thorough)"), self)
        self.ref_btn.triggered.connect(lambda: self.start_reference())
        # EIN Menü für alles, was die gewählte Stellung betrifft (Knopf + Rechtsklick in der Tabelle)
        self.pos_menu = QtWidgets.QMenu(self)
        for item in (self.rev_status_btn, self.rev_comment_btn, None, self.rev_cmp_btn, self.ref_btn,
                     self.db_supp_btn, None, self.rev_prop_btn, self.rev_end_btn, None, self.db_games_btn,
                     self.rev_period_btn, self.rev_requery_btn):
            if item is None:
                self.pos_menu.addSeparator()
            else:
                self.pos_menu.addAction(item)
        self.pos_btn = QtWidgets.QPushButton(t("Gewählte Stellung …", "Selected position …"))
        self.pos_btn.setMenu(self.pos_menu)

        # Ergebnisse
        filt = QtWidgets.QHBoxLayout()
        self.view = ui_style.Combo()
        self.view.addItem(t("Eigene Züge", "Own moves"), VIEW_OWN)
        self.view.addItem(t("Gegnerische Stellungen", "Opponent positions"), VIEW_OPP)
        self.view.addItem(t("Variantenenden", "Variation ends"), VIEW_END)
        self.view.addItem(t("Kapitelübersicht", "Chapter summary"), VIEW_SUM)
        self.view.addItem(t("Datenbank (Meisterpraxis)", "Database (master practice)"), VIEW_DB)
        self.view.addItem(t("Revision (alle Befunde)", "Revision (all findings)"), VIEW_REV)
        self.criterion = ui_style.Combo()
        self.criterion.addItem(t("nach Zugqualität (relativ)", "by move quality (relative)"), CRIT_REL)
        self.criterion.addItem(t("nach Stellungsqualität (absolut)", "by position quality (absolute)"), CRIT_ABS)
        self.criterion.addItem(t("nach höchster von beiden", "by the higher of both"), CRIT_MAX)
        self.min_prio = ui_style.Combo()
        self.min_prio.addItem(t("alle Prioritäten", "all priorities"), -1)
        for p in (th.PRIO_CHECK, th.PRIO_HIGH, th.PRIO_URGENT):
            self.min_prio.addItem(t("ab ", "from ") + prio_text(p), th.PRIO_RANK[p])
        self.min_prio.addItem(t("nur Matt", "mate only"), 99)
        self.text_filter = QtWidgets.QLineEdit()
        self.text_filter.setPlaceholderText(t("Filter: Kapitel, Zug, Pfad …", "Filter: chapter, move, path …"))
        for w in (self.view, self.criterion, self.min_prio):
            filt.addWidget(w)
        filt.addStretch(1)
        outer.addLayout(filt)
        filt2 = QtWidgets.QHBoxLayout()               # zweite Filterzeile: kein Feld wird gekürzt
        self._build_rev_filters(filt2)
        filt2.addWidget(self.text_filter, 1)
        outer.addLayout(filt2)
        props_row = QtWidgets.QHBoxLayout()
        props_row.addWidget(self.pos_btn)
        props_row.addWidget(self.rev_props_btn)
        props_row.addStretch(1)
        outer.addLayout(props_row)
        split = QtWidgets.QHBoxLayout()
        self.table = QtWidgets.QTableWidget()
        self.table.setSortingEnabled(True)
        self.table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QtWidgets.QAbstractItemView.SingleSelection)
        self.table.verticalHeader().setVisible(False)
        self.table.itemSelectionChanged.connect(self._show_selected)
        self.table.setContextMenuPolicy(QtCore.Qt.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._table_menu)
        self.table.setMinimumHeight(360)             # Seite scrollt lieber, als die Tabelle zu quetschen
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
        self.view.currentIndexChanged.connect(lambda _i: self._color_steps())
        self.min_prio.currentIndexChanged.connect(self.fill_table)
        self.criterion.currentIndexChanged.connect(self.fill_table)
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
        self.file.setToolTip("" if scope != SCOPE_ALL else t(
            "Die Datei ist nur wählbar, wenn oben beim Umfang »Eine PGN-Datei« oder »Einzelne Kapitel« steht.",
            "The file can only be chosen when the scope above is »One PGN file« or »Single chapters«."))
        self.file_hint.setVisible(scope == SCOPE_ALL)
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

    # ---------- Zustand über einen Neuaufbau der Oberfläche (Sprachwechsel) ----------
    _SNAP_COMBOS = ("scope", "color", "profile", "db_profile", "db_refresh", "view", "criterion",
                    "min_prio", "rev_class", "rev_status")

    def snapshot_state(self) -> dict:
        """Alles, was nur in Widgets steht: Auswahl, Filter, geladener Bericht, Statusanzeige."""
        snap = {k: getattr(self, k).currentData() for k in self._SNAP_COMBOS if hasattr(self, k)}
        snap["file"] = self.file.currentData()
        snap["chapters"] = [self.chapters.item(i).data(QtCore.Qt.UserRole) for i in range(self.chapters.count())
                            if self.chapters.item(i).checkState() == QtCore.Qt.Checked]
        snap["history"] = self.history.isChecked()
        snap["compare"] = self.compare.isChecked()
        snap["text_filter"] = self.text_filter.text()
        snap["report"] = self.report
        snap["progress"] = self._running_progress
        snap["was_running"] = self._thread is not None
        return snap

    def restore_state(self, snap: dict) -> None:
        """Gegenstück zu ``snapshot_state`` auf der neu aufgebauten Seite."""
        def pick(combo, data):
            j = combo.findData(data)
            if j >= 0:
                combo.setCurrentIndex(j)
        pick(self.scope, snap.get("scope"))             # füllt Dateiliste neu (refresh_selection)
        pick(self.file, snap.get("file"))
        pick(self.color, snap.get("color"))             # Farbe NACH der Datei: die Datei schlägt eine vor
        if snap.get("chapters"):
            ids = set(snap["chapters"])
            for i in range(self.chapters.count()):
                it = self.chapters.item(i)
                if it.data(QtCore.Qt.UserRole) in ids:
                    it.setCheckState(QtCore.Qt.Checked)
        for k in ("profile", "db_profile", "db_refresh", "view", "criterion", "min_prio", "rev_class", "rev_status"):
            if hasattr(self, k) and k in snap:
                pick(getattr(self, k), snap[k])
        self.history.setChecked(bool(snap.get("history")))
        self.compare.setChecked(bool(snap.get("compare", True)))
        self.text_filter.setText(snap.get("text_filter", ""))
        rep = snap.get("report")
        if rep is not None:
            self.report = rep
            self.attach_rev_state()
            self._running_progress = rep.progress
            text = self.progress_text(rep.progress)
            if rep.database is not None:
                text += "\n" + self.db_summary()
            self.status.setText(text)
        elif snap.get("progress") is not None:
            self._running_progress = snap["progress"]
            self.status.setText(self.progress_text(snap["progress"]))
        if snap.get("was_running"):
            self.status.setText(self.status.text() + "\n" + t(
                "⏹ Analyse durch den Sprachwechsel abgebrochen. Ein neuer Start setzt fort: schon vollständig "
                "analysierte Stellungen kommen aus dem Cache.",
                "⏹ Analysis cancelled by the language change. Starting again resumes: positions already "
                "analysed completely come from the cache."))
        self.fill_table()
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
        self._update_actions()

    def _update_actions(self) -> None:
        if not hasattr(self, "export_btn") or not hasattr(self, "rev_go_btn"):
            return
        idle = self._thread is None
        have = self.report is not None
        self.export_btn.setEnabled(idle and have)
        self.save_btn.setEnabled(idle and have)
        self.open_btn.setEnabled(idle)
        self.thr_btn.setEnabled(idle)
        self.ref_btn.setEnabled(idle and have and getattr(self, "shown_obj", None) is not None)
        self._db_actions(idle)
        self._rev_actions(idle)
        if hasattr(self, "pos_btn"):
            self.pos_btn.setEnabled(idle and getattr(self, "shown_obj", None) is not None and self.report is not None)
        self._color_steps()

    STEP_STYLE = {
        "done": ("background:#e3f4e5; color:#1b5e20; border:2px solid #43a047; border-radius:8px; "
                 "padding:6px 14px; font-weight:bold;"),
        "next": ("background:#1565c0; color:white; border:2px solid #0d47a1; border-radius:8px; "
                 "padding:6px 14px; font-weight:bold;"),
        "later": ("background:#f2f2f2; color:#9e9e9e; border:2px solid #d0d0d0; border-radius:8px; "
                  "padding:6px 14px;"),
    }

    def step_states(self) -> list[str]:
        """Zustand der Arbeitsschritte ①–③: erledigt / nächster Schritt / noch nicht dran."""
        rep = self.report
        done1 = rep is not None and rep.state == th.STATE_DONE
        db = getattr(rep, "database", None) if rep is not None else None
        done2 = db is not None and db.state == "complete"
        # ③ gilt erst als erledigt, wenn alle Befunde ab »untersuchen« ENTSCHIEDEN sind — bloßes
        # Ansehen der Befundliste ist keine Bearbeitung (Red-Team-Prüfung, Abschlussstatus)
        fs = self.final_status() if (done1 and done2 and hasattr(self, "final_status")) else None
        processed = bool(fs and fs["findings_processed"]["state"] == "erfuellt")
        done = [done1, done2, done1 and done2 and processed]
        states, nxt = [], False
        for d in done:
            if d:
                states.append("done")
            elif not nxt:
                states.append("next")
                nxt = True
            else:
                states.append("later")
        return states

    def _color_steps(self) -> None:
        """Farbige Reihenfolge: grün = erledigt (✓), blau = nächster Schritt, grau = noch nicht dran."""
        if not hasattr(self, "rev_go_btn"):
            return
        labels = ((self.start_btn, ("①  Engine-Analyse starten", "①  Start engine analysis")),
                  (self.db_btn, ("②  Meisterpraxis abfragen", "②  Query master practice")),
                  (self.rev_go_btn, ("③  Befunde durchgehen", "③  Review findings")))
        if hasattr(self, "final_lbl"):
            self.final_lbl.setText(self.final_status_text() if self.report is not None else "—")
        for (btn, (de, en)), state in zip(labels, self.step_states()):
            btn.setText(t(de, en) + ("  ✓" if state == "done" else ""))
            btn.setStyleSheet("")                       # Farben kommen aus dem Theme (ui_style)
            btn.setObjectName("step")
            if btn.property("step_state") != state:
                btn.setProperty("step_state", state)
                btn.style().unpolish(btn)
                btn.style().polish(btn)

    # ---------- Quellen / Programm ----------
    def settings_path(self):
        from pathlib import Path
        return Path(self.win.analysis_cache_path).parent / "theory_settings.json"

    def source_paths(self, trees=None) -> dict:
        """Dateiname -> Pfad der PGN-Quellen (der gewählten Bäume bzw. aller)."""
        from opening_trainer.tree_sync import pgn_files_of_source
        wanted = None if trees is None else {self.source_of(tr) for tr in trees}
        out = {}
        for src in self.win._effective_sources():
            try:
                files = pgn_files_of_source(src)
            except OSError:
                continue
            for f in files:
                if wanted is None or f.name in wanted:
                    out.setdefault(f.name, f)
        return out

    @staticmethod
    def program_version() -> str:
        import qt_app.main_window as mw
        return getattr(mw, "APP_VERSION", "")

    # ---------- Export / Speichern / Öffnen ----------
    def _report_sources(self) -> dict:
        from pathlib import Path
        out = {}
        for e in (self.report.sources if self.report else []):
            p = Path(e.get("path", ""))
            if p.is_file():
                out[e.get("file") or p.name] = p
        return out

    def export_report(self, parent: str | None = None) -> dict | None:
        if self.report is None:
            return None
        if parent is None:
            parent = QtWidgets.QFileDialog.getExistingDirectory(
                self, t("Ordner für den Export wählen", "Choose a folder for the export"))
        if not parent:
            return None
        srcs = self._report_sources()
        changed = [e["file"] for e in self.report.sources
                   if e.get("sha256") and tx.sha256_file(e.get("path", "")) not in (None, e["sha256"])]
        for f in changed:                                    # PGN seit der Analyse verändert -> nicht annotieren
            srcs.pop(f, None)
        try:
            res = tx.export_folder(self.report, parent, self.program_version(), srcs)
        except OSError as exc:
            QtWidgets.QMessageBox.warning(self, t("Export", "Export"), str(exc))
            return None
        lines = [t(f"Neuer Ordner: {res['folder']}", f"New folder: {res['folder']}"),
                 t("bericht.json (maßgeblich) · JSON-Schema · 5 CSV-Tabellen",
                   "bericht.json (authoritative) · JSON schema · 5 CSV tables")]
        if res["validation"]:
            lines.append(t("✗ Schema-/Konsistenzprüfung: ", "✗ Schema/consistency check: ")
                         + "; ".join(res["validation"][:5]))
        else:
            lines.append(t("✓ Schema- und Konsistenzprüfung bestanden", "✓ Schema and consistency check passed"))
        for chk in res["pgn_checks"]:
            ok = chk["identical"] and chk["source_unchanged"]
            lines.append((t("✓ ", "✓ ") if ok else "✗ ") + t(
                f"{chk['output'].split('/')[-1]}: Rückimport {'identisch' if chk['identical'] else 'ABWEICHEND'}"
                f" ({chk['annotated_positions']} Stellungen annotiert, Quelldatei unverändert)",
                f"{chk['output'].split('/')[-1]}: re-import {'identical' if chk['identical'] else 'DIFFERENT'}"
                f" ({chk['annotated_positions']} positions annotated, source unchanged)"))
            lines += chk["differences"][:5]
        for f in changed:
            lines.append(t(f"⚠ {f} wurde seit der Analyse geändert — keine annotierte PGN erzeugt.",
                           f"⚠ {f} changed since the analysis — no annotated PGN written."))
        if self.report.state != th.STATE_DONE:
            lines.append(t("⚠ Der Bericht ist UNVOLLSTÄNDIG (im Export so gekennzeichnet).",
                           "⚠ The report is INCOMPLETE (marked as such in the export)."))
        QtWidgets.QMessageBox.information(self, t("Export", "Export"), "\n".join(lines))
        return res

    def save_report(self, path: str | None = None):
        if self.report is None:
            return None
        if path is None:
            from pathlib import Path
            start = str(Path.home() / (tx.default_name(self.report) + ".json"))
            path, _ = QtWidgets.QFileDialog.getSaveFileName(
                self, t("Bericht speichern", "Save report"), start, "JSON (*.json)",
                options=QtWidgets.QFileDialog.DontConfirmOverwrite)
        if not path:
            return None
        problems: list = []
        target = tx.save_report(self.report, path, self.program_version(), problems)   # überschreibt nie
        note = "" if str(target) == str(path) else t(
            "\n(Datei gab es schon — unter neuem Namen gespeichert, nichts überschrieben.)",
            "\n(File existed — saved under a new name, nothing overwritten.)")
        if problems:
            note += "\n" + t("✗ Schema-/Konsistenzprüfung: ", "✗ Schema/consistency check: ") + "; ".join(problems[:5])
        QtWidgets.QMessageBox.information(self, t("Bericht gespeichert", "Report saved"), f"{target}{note}")
        return target

    def open_report(self, path: str | None = None):
        if path is None:
            path, _ = QtWidgets.QFileDialog.getOpenFileName(
                self, t("Bericht öffnen", "Open report"), "", "JSON (*.json)")
        if not path:
            return None
        try:
            rep = tx.load_report(path)
        except (OSError, ValueError) as exc:
            QtWidgets.QMessageBox.warning(self, t("Bericht öffnen", "Open report"),
                                          t(f"Kein lesbarer Theorieanalyse-Bericht:\n{exc}",
                                            f"Not a readable theory-analysis report:\n{exc}"))
            return None
        self.report = rep
        self.attach_rev_state()
        self.shown_obj = None
        self._running_progress = rep.progress
        self.status.setText(t(f"Geladener Bericht ({rep.started_at[:16].replace('T', ' ')}):\n",
                              f"Loaded report ({rep.started_at[:16].replace('T', ' ')}):\n")
                            + self.progress_text(rep.progress)
                            + (("\n" + self.db_summary()) if rep.database is not None else ""))
        self.fill_table()
        return rep

    # ---------- Prüfschwellen ----------
    def edit_thresholds(self) -> None:
        dlg = QtWidgets.QDialog(self)
        dlg.setWindowTitle(t("Prüfschwellen", "Thresholds"))
        lay = QtWidgets.QFormLayout(dlg)
        lay.addRow(QtWidgets.QLabel(t(
            "Die Schwellen ordnen nur die Durchsicht — sie lehnen keine Variante ab.\n"
            "Zugqualität: Verlust gegenüber dem besten Enginezug (cp).\n"
            "Stellungsqualität: Nachteil der Repertoirefarbe (cp).",
            "Thresholds only order the review — they reject no variation.\n"
            "Move quality: loss against the best engine move (cp).\n"
            "Position quality: disadvantage of the repertoire colour (cp).")))
        spins = {}
        for grp, obj, label in (("relative", self.thresholds.relative, t("Zugqualität", "Move quality")),
                                ("absolute", self.thresholds.absolute, t("Stellungsqualität", "Position quality"))):
            for f, name in (("investigate", t("untersuchen ab", "investigate from")),
                            ("high", t("hoch ab", "high from")), ("urgent", t("dringend ab", "urgent from"))):
                sp = QtWidgets.QSpinBox()
                sp.setRange(0, 5000)
                sp.setSuffix(" cp")
                sp.setValue(getattr(obj, f))
                spins[(grp, f)] = sp
                lay.addRow(f"{label}: {name}", sp)
        btns = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Save | QtWidgets.QDialogButtonBox.Cancel
                                          | QtWidgets.QDialogButtonBox.RestoreDefaults)
        from qt_app.theory_rev_ui import german_buttons
        german_buttons(btns)
        lay.addRow(btns)

        def defaults():
            d = th.ThresholdSettings()
            for (grp, f), sp in spins.items():
                sp.setValue(getattr(getattr(d, grp), f))

        def save():
            raw = {g: {f: spins[(g, f)].value() for f in ("investigate", "high", "urgent")}
                   for g in ("relative", "absolute")}
            new = th.ThresholdSettings.from_dict(raw)
            if new.to_dict() != raw:
                QtWidgets.QMessageBox.warning(dlg, t("Prüfschwellen", "Thresholds"), t(
                    "Die Werte müssen aufsteigen: untersuchen ≤ hoch ≤ dringend.",
                    "Values must ascend: investigate ≤ high ≤ urgent."))
                return
            self.thresholds = new
            try:
                new.save(self.settings_path())
            except OSError:
                pass
            dlg.accept()

        btns.accepted.connect(save)
        btns.rejected.connect(dlg.reject)
        btns.button(QtWidgets.QDialogButtonBox.RestoreDefaults).clicked.connect(defaults)
        self._thr_dialog = dlg
        self._thr_spins = spins
        dlg.open()

    # ---------- Referenzanalyse ----------
    def start_reference(self) -> None:
        obj = getattr(self, "shown_obj", None)
        if obj is None or self._thread is not None or self.report is None:
            return
        profile = self.win.engine_settings.profile("referenz")
        self._thread = QtCore.QThread(self)
        key = getattr(obj, "position_key", "")
        pos = next((p for p in self.report.positions if p.get("position_key") == key), None)
        board = th.board_for(pos, obj.fen)              # historienbezogen: mit Zugverlauf
        self._worker = ReferenceWorker(obj, profile, self.thresholds.relative, board, self.report.history)
        self._worker.moveToThread(self._thread)
        self._thread.started.connect(self._worker.run)
        self._worker.finished.connect(self._on_ref_finished)
        self._worker.failed.connect(self._on_ref_failed)
        self.start_btn.setEnabled(False)
        self.cancel_btn.setVisible(True)
        self._update_actions()
        self._ref_status_before = self.status.text()
        self.status.setText(t(f"Referenzanalyse läuft (Tiefe {profile.depth}, 1 Stellung) …",
                              f"Reference analysis running (depth {profile.depth}, 1 position) …"))
        self._thread.start()

    def _on_ref_finished(self, res) -> None:
        self._teardown()
        self.report.reference.append(res)              # zusätzlich — das frühere Ergebnis bleibt
        self.status.setText(getattr(self, "_ref_status_before", ""))
        if getattr(self, "shown_obj", None) is not None:
            self.show_result(self.shown_obj)

    def _on_ref_failed(self, msg: str) -> None:
        self._teardown()
        self.status.setText(getattr(self, "_ref_status_before", "") + "\n" + (
            t("Referenzanalyse abgebrochen — nichts gespeichert.", "Reference analysis cancelled — nothing stored.")
            if msg == "cancelled" else t("Referenzanalyse fehlgeschlagen: ", "Reference analysis failed: ") + msg))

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
        self._pending_meta = {"sources": tx.source_entries(self.source_paths(trees).values()),
                              "pgn_validation": {"released": True, "strict": True, "text": text}}
        self._worker = TheoryWorker(plan, profile, self.win.analysis_cache_path, self.compare.isChecked(),
                                    self.thresholds)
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
        report.sources = list(self._pending_meta.get("sources", []))
        report.pgn_validation = dict(self._pending_meta.get("pgn_validation", {}))
        self.report = report
        self.attach_rev_state()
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
        """(Spalten, Zeilen); Zeile = (Zellen, Objekt, Rang relativ, Rang absolut, FEN)."""
        if self.report is None:
            return [], []
        view = self.view.currentData()
        R = th.PRIO_RANK
        if view == VIEW_DB:
            return self.db_rows()
        if view == VIEW_REV:
            return self.rev_rows()
        if view == VIEW_SUM:
            heads = [t("Kapitel", "Chapter"), t("Stellungen (eindeutig)", "Positions (unique)"),
                     t("Fundstellen", "Occurrences"), t("vollständig", "complete"),
                     t("eigene Züge zu prüfen", "own moves to check"), t("Zug: hoch", "move: high"),
                     t("Zug: dringend", "move: urgent"), t("Stellungsprobleme", "position problems"),
                     t("Stellung: hoch", "position: high"), t("Stellung: dringend", "position: urgent"),
                     t("Matt-Befunde", "mate findings"), t("fehlende Gegnerkandidaten", "missing opponent candidates"),
                     t("kritischste Variantenenden", "most critical variation ends")]
            rows = []
            for c in tx.chapter_summary(self.report):
                crit = " | ".join(f"{x['path']} ({_ev_short(x['eval'])})" for x in c["critical_endpoints"]) or "—"
                vals = [c["positions_unique"], c["occurrences"]]
                cells = [(c["chapter"], c["chapter"])] + [(str(v), v) for v in vals] + [
                    (f"{c['completeness_pct']:.0f} %", c["completeness_pct"])] + [
                    (str(c[k]), c[k]) for k in ("own_moves_investigate", "relative_high", "relative_urgent",
                                                "absolute_problems", "absolute_high", "absolute_urgent",
                                                "mate_findings", "missing_opponent_candidates")] + [(crit, crit)]
                rank = 4 if c["mate_findings"] else 3 if (c["relative_urgent"] or c["absolute_urgent"]) else \
                    2 if (c["relative_high"] or c["absolute_high"]) else 1 if (c["own_moves_investigate"] or c["absolute_problems"]) else 0
                rows.append((cells, None, rank, rank, None))
            return heads, rows
        if view == VIEW_OWN:
            heads = [t("Zugqualität", "Move quality"), t("Stellungsqualität", "Position quality"),
                     t("Kapitel", "Chapter"), t("Variantenpfad", "Variation path"),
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
                    (prio_text(r.priority), R[r.priority]), (prio_text(r.abs_priority), R[r.abs_priority]),
                    (r.chapter, r.chapter),
                    (r.path or t("(Start)", "(start)"), r.path), (str(r.move_number), r.move_number),
                    (r.move_san, r.move_san), (r.best_san or "—", r.best_san or ""),
                    (eval_text(r.move_eval), _ev_key(r.move_eval)),
                    ("—" if loss is None else str(loss), -1 if loss is None else loss),
                    (str(r.reached_depth or "—"), r.reached_depth or 0), (search, search)],
                    r, R[r.priority], R[r.abs_priority], r.fen))
            return heads, rows
        if view == VIEW_OPP:
            heads = [t("Fehlende Züge", "Missing moves"), t("Stellungsqualität", "Position quality"),
                     t("Kapitel", "Chapter"), t("Variantenpfad", "Variation path"),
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
                    (prio_text(r.priority), R[r.priority]), (prio_text(r.abs_priority), R[r.abs_priority]),
                    (r.chapter, r.chapter),
                    (r.path or t("(Start)", "(start)"), r.path), (str(r.move_number), r.move_number),
                    (existing, existing), (missing, missing), (best.san if best else "—", best.san if best else ""),
                    (eval_text(best.eval) if best else "—", _ev_key(best.eval) if best else 0),
                    (str(r.reached_depth or "—"), r.reached_depth or 0)],
                    r, R[r.priority], R[r.abs_priority], r.fen))
            return heads, rows
        heads = [t("Stellungsqualität", "Position quality"), t("Kapitel", "Chapter"),
                 t("Variantenpfad", "Variation path"), t("Zug", "Move no."),
                 t("Bewertung", "Evaluation"), t("Beste Fortsetzung", "Best continuation"), t("Tiefe", "Depth")]
        rows = []
        for r in self.report.endpoints:
            cont = " ".join(r.pv_san) if r.pv_san else ({"checkmate": t("Matt", "mate"),
                                                          "stalemate": t("Patt", "stalemate")}.get(r.terminal, "—"))
            rows.append(([(prio_text(r.abs_priority), R[r.abs_priority]), (r.chapter, r.chapter),
                          (r.path, r.path), (str(r.move_number), r.move_number),
                          (eval_text(r.eval), _ev_key(r.eval)),
                          (cont, cont), (str(r.reached_depth or "—"), r.reached_depth or 0)],
                         r, 0, R[r.abs_priority], r.fen))
        return heads, rows

    def fill_table(self) -> None:
        heads, rows = self._rows()
        need = self.min_prio.currentData()
        needle = self.text_filter.text().strip().lower()
        crit = self.criterion.currentData()
        shown = []
        for cells, obj, rel, ab, fen in rows:
            rank = rel if crit == CRIT_REL else ab if crit == CRIT_ABS else max(rel, ab)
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
        if self.view.currentData() == VIEW_REV:          # Revision: wichtigste Befunde zuerst
            self.table.sortItems(0, QtCore.Qt.DescendingOrder)
        self.table.resizeColumnsToContents()
        self._update_actions()

    def _table_menu(self, pos) -> None:
        """Rechtsklick auf eine Zeile: dieselben Aktionen wie »Gewählte Stellung …«."""
        if getattr(self, "shown_obj", None) is not None and self.pos_btn.isEnabled():
            self.pos_menu.popup(self.table.viewport().mapToGlobal(pos))

    def _show_selected(self) -> None:
        """Stellung des gewählten Eintrags aufs Brett übernehmen + Details zeigen."""
        rows = self.table.selectionModel().selectedRows() if self.table.selectionModel() else []
        if not rows:
            return
        obj = self.table.item(rows[0].row(), 0).data(QtCore.Qt.UserRole)
        if obj is None:                          # Kapitelübersicht: keine einzelne Stellung
            self._update_actions()
            return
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
        if isinstance(obj, th.OwnMoveResult):
            lines.append(t(f"Repertoirezug {obj.move_san}: {eval_text(obj.move_eval)} · Verlust "
                           f"{'—' if obj.loss_cp is None else obj.loss_cp} cp · Urteil: {verdict_text(obj.verdict)}"
                           f" · Priorität: {prio_text(obj.priority)}",
                           f"Repertoire move {obj.move_san}: {eval_text(obj.move_eval)} · loss "
                           f"{'—' if obj.loss_cp is None else obj.loss_cp} cp · verdict: {verdict_text(obj.verdict)}"
                           f" · priority: {prio_text(obj.priority)}"))
            if not obj.same_search:
                lines.append(t("Hinweis: Repertoirezug in getrennter Suche (root_moves) bewertet — "
                               "abweichende Suchbedingungen.",
                               "Note: repertoire move evaluated in a separate search (root_moves) — "
                               "different search conditions."))
                if obj.compare_verdict is not None:
                    cl = "—" if obj.compare_loss_cp is None else obj.compare_loss_cp
                    lines.append(t(f"Gegenprobe unter gleichen Suchbedingungen ({obj.best_san} und "
                                   f"{obj.move_san} in EINER Suche): Verlust {cl} cp · "
                                   f"Urteil: {verdict_text(obj.compare_verdict)}",
                                   f"Cross-check under equal search conditions ({obj.best_san} and "
                                   f"{obj.move_san} in ONE search): loss {cl} cp · "
                                   f"verdict: {verdict_text(obj.compare_verdict)}"))
        lines.append(self.absolute_text(obj))
        cands = getattr(obj, "candidates", None) or getattr(obj, "strongest", None) or ()
        if cands:
            lines.append(t("Engine-Kandidaten (Weiß-Sicht, erreichte Tiefe, Fortsetzung):",
                           "Engine candidates (White's view, depth reached, continuation):"))
        for c in cands:
            lines.append(f"{c.rank}. {c.san}  {eval_text(c.eval)}  (d{c.depth})  " + " ".join(c.pv_san))
        if isinstance(obj, th.OpponentResult) and obj.missing:
            lines.append(t("Fehlende Kandidaten sind Untersuchungskandidaten, keine festgestellten Lücken.",
                           "Missing candidates are things to investigate, not confirmed gaps."))
        for ref in self.references_for(obj):
            lines.append(self.reference_text(ref))
        lines[1:1] = self.conflict_lines(obj)
        lines += self.rev_detail_lines(obj)
        lines += self.db_detail_lines(obj)
        self.detail.setText("\n".join(lines))
        self.shown_fen = obj.fen
        self.shown_obj = obj
        self._update_actions()

    def absolute_text(self, obj) -> str:
        """Absolute Stellungsqualität (aus Sicht der Repertoirefarbe) — getrennt vom Zugverlust."""
        d = getattr(obj, "abs_disadvantage_cp", None)
        what = (t("nach dem Repertoirezug", "after the repertoire move") if isinstance(obj, th.OwnMoveResult)
                else t("bei bestem Gegenspiel", "with best opposing play") if isinstance(obj, th.OpponentResult)
                else t("am Variantenende", "at the variation end"))
        if d is None:
            val = t("Matt-Bewertung", "mate evaluation")
        elif d > 0:
            val = t(f"{d / 100:.2f} Bauern Nachteil", f"{d / 100:.2f} pawns worse")
        else:
            val = t(f"{-d / 100:.2f} Bauern Vorteil", f"{-d / 100:.2f} pawns better")
        return t(f"Stellungsqualität {what}: {val} · Priorität: {prio_text(obj.abs_priority)}",
                 f"Position quality {what}: {val} · priority: {prio_text(obj.abs_priority)}")

    def references_for(self, obj) -> list:
        if self.report is None:
            return []
        key = getattr(obj, "position_key", "")
        mv = getattr(obj, "move_uci", None) if isinstance(obj, th.OwnMoveResult) else None
        return [r for r in self.report.reference
                if (r.position_key == key or r.fen == obj.fen) and (mv is None or r.move_uci in (None, mv))]

    def reference_text(self, ref) -> str:
        best = ref.candidates[0] if ref.candidates else None
        prev = ref.previous or {}
        p = ref.profile
        head = t(f"Referenzanalyse {ref.analysed_at[:16].replace('T', ' ')} (Tiefe {p.get('depth')}, "
                 f"MultiPV {p.get('multipv')}, Threads {p.get('threads')}, Hash geleert: "
                 f"{'ja' if p.get('clear_hash') else 'nein'})",
                 f"Reference analysis {ref.analysed_at[:16].replace('T', ' ')} (depth {p.get('depth')}, "
                 f"MultiPV {p.get('multipv')}, threads {p.get('threads')}, hash cleared: "
                 f"{'yes' if p.get('clear_hash') else 'no'})")
        parts = [head + (t("" if ref.complete else " — UNVOLLSTÄNDIG", "" if ref.complete else " — INCOMPLETE"))]
        if best is not None:
            parts.append(t(f"  bester Zug jetzt: {best.san} {eval_text(best.eval)} (d{best.depth}) · "
                           f"früher: {prev.get('best_san') or '—'} {_ev_short(prev.get('best_eval') or prev.get('eval'))}",
                           f"  best move now: {best.san} {eval_text(best.eval)} (d{best.depth}) · "
                           f"before: {prev.get('best_san') or '—'} {_ev_short(prev.get('best_eval') or prev.get('eval'))}"))
        if ref.move_uci:
            parts.append(t(f"  gezielter Vergleich {best.san if best else '?'} ⇔ {ref.move_san}: Verlust "
                           f"{'—' if ref.cmp_loss_cp is None else ref.cmp_loss_cp} cp · Urteil "
                           f"{verdict_text(ref.cmp_verdict)} · früher: Verlust "
                           f"{'—' if prev.get('loss_cp') is None else prev.get('loss_cp')} cp",
                           f"  targeted comparison {best.san if best else '?'} ⇔ {ref.move_san}: loss "
                           f"{'—' if ref.cmp_loss_cp is None else ref.cmp_loss_cp} cp · verdict "
                           f"{verdict_text(ref.cmp_verdict)} · before: loss "
                           f"{'—' if prev.get('loss_cp') is None else prev.get('loss_cp')} cp"))
        return "\n".join(parts)
