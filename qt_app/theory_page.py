"""Oberfläche des Theorieanalyse-Modus (eigene Seite).

Auswahl (ganzes Repertoire / eine PGN-Datei / einzelne Kapitel), Repertoirefarbe,
Analyseprofil, strenge PGN-Freigabe als Pflicht, Start/Abbruch, Fortschritt und
eine filter- und sortierbare Ergebnisübersicht mit Brett. Die Fachlogik steckt in
``opening_trainer/theory.py``; hier wird nur bedient und angezeigt. Am Repertoire
wird NICHTS verändert.
"""
from __future__ import annotations

import threading

import chess
from PySide6 import QtCore, QtGui, QtWidgets

from opening_trainer import pgn_errors
from opening_trainer import theory as th
from opening_trainer import theory_export as tx
from opening_trainer import theory_table as ttab
from opening_trainer.engine_config import PROFILE_ORDER
from qt_app.board_view import BoardView
from qt_app.board_panel import BoardPanel
from qt_app.findings_view import FindingsFlow
from qt_app.ui_blocks import ElidedLabel, SegCombo, SegSwitch, ThinProgress, WrapLabel
from qt_app import ui_style
from qt_app.i18n import t
from qt_app.theory_db_ui import VIEW_DB, DbPanelMixin
from qt_app.theory_rev_ui import VIEW_REV, RevisionPanelMixin

SEC_PER_POSITION = 6.0      # Suchtiefe 22, gemessen 2026-12-19; gilt, bis ein Lauf eigene Werte liefert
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


_INFO_ROLE = QtCore.Qt.UserRole + 1          # Kapitel, Zugfolge, ausgelagerte Spalten
_HEADER_ROLE = QtCore.Qt.UserRole + 2        # Kapitel-Zwischenzeile


class _ElideDelegate(QtWidgets.QStyledItemDelegate):
    """Zugfolgen vorne kürzen (»… 4.d4 Bg4 5.Nf3«): das Ende ist das Wichtige."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.left_cols: set = set()

    def initStyleOption(self, option, index) -> None:  # noqa: N802
        super().initStyleOption(option, index)
        if index.column() in self.left_cols:
            option.textElideMode = QtCore.Qt.ElideLeft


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


def _has_line(tree, history_uci) -> bool:
    """Enthält der Baum diese Zugfolge ab seiner Wurzel?"""
    node = tree.root_id
    for uci in history_uci:
        node = next((c.id for c in tree.children_of(node) if c.move_uci == uci), None)
        if node is None:
            return False
    return True


class _Tabs(QtWidgets.QWidget):
    """Zwei Reiter, selbst gezeichnet (Knopfleiste + Stapel): sieht auf jedem System gleich ruhig
    aus — die native Reiterleiste des Mac-Stils malte einen grauen Balken."""

    def __init__(self) -> None:
        super().__init__()
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self._bar = QtWidgets.QWidget()
        self._bar.setObjectName("tabbar")
        self._bl = QtWidgets.QHBoxLayout(self._bar)
        self._bl.setContentsMargins(20, 0, 20, 0)
        self._bl.setSpacing(4)
        self._bl.addStretch(1)
        self._stack = QtWidgets.QStackedWidget()
        self._btns: list[QtWidgets.QPushButton] = []
        lay.addWidget(self._bar)
        lay.addWidget(self._stack, 1)

    def addTab(self, widget, text: str) -> int:  # noqa: N802
        b = QtWidgets.QPushButton(text)
        b.setObjectName("tabbtn")
        b.setCheckable(True)
        b.setFlat(True)
        i = len(self._btns)
        b.clicked.connect(lambda _c=False, i=i: self.setCurrentIndex(i))
        self._btns.append(b)
        self._bl.insertWidget(i, b)
        self._stack.addWidget(widget)
        if i == 0:
            b.setChecked(True)
        return i

    def setCurrentIndex(self, i: int) -> None:  # noqa: N802
        self._stack.setCurrentIndex(i)
        self._bar.setVisible(i == 1)          # Reiterleiste nur bei der Expertentabelle
        for k, b in enumerate(self._btns):
            b.setChecked(k == i)

    def currentIndex(self) -> int:  # noqa: N802
        return self._stack.currentIndex()


class TheoryPage(RevisionPanelMixin, DbPanelMixin, QtWidgets.QWidget):
    preview_ready = QtCore.Signal(object, object)

    def _report_trees(self, chapter: str, obj=None) -> list:
        """Die Bäume, die mit ``chapter`` in DIESEM Bericht gemeint sein können: nur aus den
        geprüften Dateien, bei einer Ergebniszeile zusätzlich nur die, die ihre Zugfolge
        enthalten. Kapitelnamen sind über Dateien hinweg NICHT eindeutig (»?«)."""
        trees = [tr for tr in self.win.tree_store.all() if tr.name == chapter]
        if self.report is None or len(trees) < 2:
            return trees
        files = {s.get("file") for s in self.report.sources}
        trees = [tr for tr in trees if self.source_of(tr) in files] or trees
        if len(trees) < 2:
            return trees
        if not hasattr(obj, "position_key"):            # Kapitelzeile: alle Fundstellen ansehen
            positions = self.report.positions
            path = None
        else:
            positions = [p for p in self.report.positions if p["position_key"] == obj.position_key]
            path = getattr(obj, "path", None)
        lines = [o["history_uci"] for p in positions for o in p["occurrences"]
                 if o["chapter"] == chapter and (path is None or o["path"] == path)]
        fits = [tr for tr in trees if any(_has_line(tr, h) for h in lines if h)]
        return fits or trees

    def _group_key(self, obj) -> tuple:
        """Zwischenzeile einer Ergebniszeile: Kapitelname + gemeinter Baum — gleichnamige
        Kapitel verschiedener Dateien werden nicht zusammengeworfen."""
        chapter = obj.chapter or ""
        trees = self._report_trees(chapter, obj) if chapter else []
        return (chapter, trees[0].id if len(trees) == 1 else None)

    def _group_title(self, key: tuple) -> str:
        chapter, tid = key
        tree = self.win.tree_store.get(tid) if tid else None
        if tree is None:
            return self._ch(chapter)
        try:
            return self.win._tname_unique(tree)
        except Exception:  # noqa: BLE001 — Anzeige darf nie scheitern
            return chapter

    def _ch(self, chapter: str, obj=None) -> str:
        """Kapitel für die Anzeige: ECO-Code + Eröffnungsname wie überall in der App
        (gleiche Titel mit Zugfolge unterschieden). Exporte behalten den Kapitelnamen.
        Lässt sich das Kapitel nicht eindeutig zuordnen, bleibt der Name stehen —
        lieber kein Titel als ein falscher."""
        if not chapter:
            return chapter
        try:
            trees = self._report_trees(chapter, obj)
            return self.win._tname_unique(trees[0] if len(trees) == 1 else chapter)
        except Exception:  # noqa: BLE001 — Anzeige darf nie scheitern
            return chapter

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
        self.preview_ready.connect(self._on_preview_ready)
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
        self.tabs = _Tabs()
        root.addWidget(self.tabs)
        self.tabs.addTab(page_scroll, t("Prüfen", "Check"))
        self._page_scroll = page_scroll
        # zweiter Reiter: Befunde mit großem Brett (füllt das Fenster, kein Scrollen der Seite)
        res_w = QtWidgets.QStackedWidget()
        self.res_stack = res_w
        empty = QtWidgets.QWidget()
        el = QtWidgets.QVBoxLayout(empty)
        el.addStretch(2)
        self.empty_lbl = QtWidgets.QLabel(t(
            "Noch keine Ergebnisse.\nStarte im Reiter »Prüfen« die Analyse — "
            "die Befunde erscheinen dann hier, mit dem Brett daneben.",
            "No results yet.\nStart the analysis in the »Check« tab — "
            "the findings will appear here, with the board next to them."))
        self.empty_lbl.setObjectName("hint")
        self.empty_lbl.setAlignment(QtCore.Qt.AlignCenter)
        self.empty_lbl.setWordWrap(True)
        el.addWidget(self.empty_lbl)
        to_check = QtWidgets.QPushButton(t("Zurück zur Theorieanalyse", "Back to theory analysis"))
        to_check.clicked.connect(lambda: self.tabs.setCurrentIndex(0))
        el.addWidget(to_check, 0, QtCore.Qt.AlignHCenter)
        el.addStretch(3)
        res_w.addWidget(empty)
        res_page = QtWidgets.QWidget()
        res = QtWidgets.QVBoxLayout(res_page)
        res.setContentsMargins(26, 16, 26, 18)
        res.setSpacing(10)
        res_w.addWidget(res_page)
        self.tabs.addTab(res_w, t("Befunde", "Findings"))
        self.flow = FindingsFlow(self)
        self.tabs.addTab(self.flow, t("Befunde durchgehen", "Review findings"))
        self.tabs.setCurrentIndex(0)
        outer = QtWidgets.QVBoxLayout(inner)
        outer.setContentsMargins(26, 22, 26, 22)
        outer.setSpacing(10)
        outer.setContentsMargins(44, 36, 44, 30)
        outer.setSpacing(12)
        title = QtWidgets.QLabel(t("Theorieanalyse", "Theory analysis"))
        title.setObjectName("name")
        outer.addWidget(title)
        sub = QtWidgets.QLabel(t(
            "Stockfish prüft deine Züge, die Antworten des Gegners und die Variantenenden, so weit du es unten wählst. "
            "An deinem Repertoire ändert sich dabei nichts.",
            "Stockfish checks your moves, your opponents' replies and the variation ends, as far as you choose below. "
            "Nothing in your repertoire is changed."))
        sub.setObjectName("hint")
        sub.setWordWrap(True)
        outer.addWidget(sub)
        outer.addSpacing(6)
        # Laufleiste: Stand in EINER Zeile (springt nie), Fortschritt und »Abbrechen« immer sichtbar,
        # solange etwas rechnet — egal welcher Schritt gerade aufgeklappt ist
        self.run_bar = QtWidgets.QFrame()
        self.run_bar.setObjectName("sumcard")
        rb = QtWidgets.QHBoxLayout(self.run_bar)
        rb.setContentsMargins(16, 8, 10, 8)
        rb.setSpacing(14)
        self.status = ElidedLabel(t("Noch keine Analyse.", "No analysis yet."))
        self.run_prog = ThinProgress()
        self.run_prog.setFixedWidth(180)
        self.run_prog.setProperty("fill", "")
        self.run_prog.setVisible(False)
        self.cancel_btn = QtWidgets.QPushButton(t("Abbrechen", "Cancel"))
        self.cancel_btn.setObjectName("more")
        self.cancel_btn.clicked.connect(self.cancel)
        self.cancel_btn.setVisible(False)
        self.status.changed.connect(self._sync_run_bar)
        rb.addWidget(self.status, 1)
        rb.addWidget(self.run_prog, 0, QtCore.Qt.AlignVCenter)
        rb.addWidget(self.cancel_btn)
        self.run_bar.setVisible(False)
        outer.addWidget(self.run_bar)
        outer.addSpacing(4)
        self._step_nums = []
        self.s1_head = QtWidgets.QHBoxLayout()
        outer.addLayout(self.s1_head)

        # Auswahl (Entwurf): Frage über jedem Feld, Farbe/Tiefe als Umschalter, Zusammenfassung rechts
        def _q(text: str) -> QtWidgets.QLabel:
            lb = QtWidgets.QLabel(text)
            lb.setObjectName("rowname")
            return lb

        self.scope = ui_style.Combo()
        self.scope.addItem(t("Ganzes Repertoire der gewählten Farbe", "Whole repertoire of the chosen colour"), SCOPE_ALL)
        self.scope.addItem(t("Eine PGN-Datei", "One PGN file"), SCOPE_FILE)
        self.scope.addItem(t("Einzelne Kapitel", "Single chapters"), SCOPE_CHAPTERS)
        self.color = SegCombo()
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
        sel = QtWidgets.QVBoxLayout()
        sel.setSpacing(6)
        sel.addWidget(_q(t("Was soll geprüft werden?", "What should be checked?")))
        sel.addWidget(self.scope)
        self.file_lbl = _q(t("Welche Datei?", "Which file?"))
        sel.addWidget(self.file_lbl)
        sel.addWidget(self.file)
        self.file_hint = QtWidgets.QLabel("")           # nur noch für ältere Aufrufer; nie sichtbar
        self.file_hint.hide()
        self.chapters = QtWidgets.QListWidget()
        self.chapters.setMaximumHeight(150)
        sel.addWidget(self.chapters)
        sel.addSpacing(8)
        sel.addWidget(_q(t("Farbe", "Colour")))
        sel.addWidget(self.color)
        sel.addSpacing(8)
        # Halbzug-Grenze: nur die Eröffnungsphase prüfen (spart Stunden)
        self.ply_spin = QtWidgets.QSpinBox()
        self.ply_spin.setRange(1, 999)
        self.ply_spin.setValue(self.thresholds.max_plies or th.DEFAULT_MAX_PLIES)
        self.ply_spin.setSuffix(t(" Halbzüge", " plies"))
        self.ply_spin.setToolTip(t(
            "Nur Stellungen prüfen, vor denen weniger als so viele Halbzüge liegen (1 Zug = 2 Halbzüge). "
            "Alles Tiefere wird weder gerechnet noch bei den Meistern abgefragt noch gemeldet. "
            "Bereits Gerechnetes im Zwischenspeicher bleibt gültig.",
            "Only check positions with fewer plies than this before them (1 move = 2 plies). Anything deeper "
            "is neither analysed, queried at the masters, nor reported. Results already in the cache stay valid."))
        self.ply_unlimited = QtWidgets.QCheckBox(t("unbegrenzt (ganze Linien)", "unlimited (whole lines)"))
        self.ply_unlimited.setChecked(self.thresholds.max_plies is None)
        self.ply_spin.setEnabled(not self.ply_unlimited.isChecked())
        self.depth = SegSwitch(["", t("Ganze Linien", "Whole lines")])
        self._sync_depth()
        self.depth.currentChanged.connect(lambda i: self.ply_unlimited.setChecked(i == 1))
        self.ply_unlimited.toggled.connect(lambda _b: self._sync_depth())
        self.ply_spin.valueChanged.connect(lambda _v: self._sync_depth())
        sel.addWidget(_q(t("Bis zu welchem Zug?", "Up to which move?")))
        sel.addWidget(self.depth)
        sel.addSpacing(6)
        sel.addWidget(self._rule())
        # Feineinstellungen (aufklappbar): Halbzug-Zahl, Mengenvorschau, weitere Einstellungen
        self.fine1_toggle = self._link_button(t("▸ Feineinstellungen", "▸ Fine settings"), self._toggle_fine1)
        sel.addWidget(self.fine1_toggle, 0, QtCore.Qt.AlignLeft)
        self.fine1_box = QtWidgets.QWidget()
        fb = QtWidgets.QGridLayout(self.fine1_box)
        fb.setContentsMargins(0, 0, 0, 0)
        fb.addWidget(_q(t("Genaue Grenze (1 Zug = 2 Halbzüge):", "Exact limit (1 move = 2 plies):")), 0, 0)
        fb.addWidget(self.ply_spin, 0, 1)
        self.preview = QtWidgets.QLabel("")
        self.preview.setWordWrap(True)
        self.preview.setObjectName("hint")
        fb.addWidget(self.preview, 1, 0, 1, 2)
        self.settings_menu_btn = QtWidgets.QPushButton(t("Weitere Einstellungen", "More settings"))
        self.settings_menu_btn.setObjectName("more")
        fb.addWidget(self.settings_menu_btn, 2, 0, 1, 2, QtCore.Qt.AlignLeft)
        fb.setColumnStretch(1, 1)
        self.fine1_box.setVisible(False)
        sel.addWidget(self.fine1_box)
        sel.addStretch(1)                # ist die Karte rechts höher, bleibt der Platz unten
        self.stale_lbl = QtWidgets.QLabel("")
        self.stale_lbl.setWordWrap(True)
        self.stale_lbl.hide()
        self._preview_timer = QtCore.QTimer(self)
        self._preview_timer.setSingleShot(True)
        self._preview_timer.setInterval(300)
        self._preview_timer.timeout.connect(self.update_preview_later)
        self.sel_box = QtWidgets.QFrame()
        self.sel_box.setObjectName("selbox")
        self.sel_row = QtWidgets.QHBoxLayout(self.sel_box)       # links Auswahl, rechts die Zusammenfassung
        self.sel_row.setContentsMargins(52, 4, 0, 4)
        self.sel_row.setSpacing(36)
        self.sel_row.addLayout(sel, 1)
        self.release = QtWidgets.QLabel("")
        self.release.setWordWrap(True)
        outer.addWidget(self.sel_box)
        # --- Arbeitsschritte ①–③ (eine Reihe) + Menüs für Seltenes ---
        self._make_db_widgets()
        self._make_rev_widgets()
        self.start_btn = QtWidgets.QPushButton(t("①  Engine-Analyse starten", "①  Start engine analysis"))
        self.start_btn.clicked.connect(self.start)
        self.report_menu_btn = QtWidgets.QPushButton(t("Bericht", "Report"))     # nie angezeigt: Links in Schritt 3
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
        # Genauigkeit & Quellen: seltener gebrauchte Einstellungen in einem eigenen Fenster
        self.acc_dialog = QtWidgets.QDialog(self)
        self.acc_dialog.setWindowTitle(t("Genauigkeit", "Accuracy"))
        self.acc_dialog.setMinimumWidth(560)
        al = QtWidgets.QGridLayout(self.acc_dialog)
        al.setContentsMargins(22, 20, 22, 20)
        al.setVerticalSpacing(10)
        h1 = QtWidgets.QLabel(t("Engine (Schritt 1)", "Engine (step 1)"))
        h1.setObjectName("rowname")
        al.addWidget(h1, 0, 0, 1, 3)
        al.addWidget(QtWidgets.QLabel(t("Profil:", "Profile:")), 1, 0)
        al.addWidget(self.profile, 1, 1)
        al.addWidget(edit_prof, 1, 2)
        al.addWidget(self.history, 2, 1, 1, 2)
        al.addWidget(self.compare, 3, 1, 1, 2)
        close = QtWidgets.QPushButton(t("Fertig", "Done"))
        close.clicked.connect(self.acc_dialog.accept)
        al.addWidget(close, 7, 2)
        al.setColumnStretch(1, 1)
        self.acc_btn = QtGui.QAction(t("Genauigkeit …", "Accuracy …"), self)
        self.acc_btn.triggered.connect(lambda: self.acc_dialog.exec())
        sm = self.settings_menu_btn.menu()
        sm.insertAction(sm.actions()[0], self.acc_btn)
        sm.insertSeparator(sm.actions()[1])
        # Lauf-Stand: erscheint in der Zusammenfassung von Schritt 1 (_build_steps)
        self.to_results_btn = self._link_button(t("Alle Befunde als Tabelle  ›", "All findings as a table  ›"),
                                                lambda: self.tabs.setCurrentIndex(1))
        # Abschlussstatus: vier getrennte Stufen (Red-Team-Prüfung), aufklappbar unter Schritt 3
        self.final_lbl = QtWidgets.QLabel("—")
        self.final_lbl.setWordWrap(True)
        self.final_lbl.setObjectName("hint")
        self.final_lbl.setToolTip(t("✓ erfüllt · ✗ offen · – entfällt (keine bestätigten Änderungen)",
                                    "✓ fulfilled · ✗ open · – not applicable (no confirmed changes)"))
        self._build_steps(outer)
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
        # Standard: nur Wichtiges — »ab Hoch«; die Revisionsliste ist die Hauptansicht
        self.min_prio.setCurrentIndex(self.min_prio.findData(th.PRIO_RANK[th.PRIO_HIGH]))
        self.view.setCurrentIndex(self.view.findData(VIEW_REV))
        self.text_filter = QtWidgets.QLineEdit()
        self.text_filter.setPlaceholderText(t("Filter: Kapitel, Zug, Pfad …", "Filter: chapter, move, path …"))
        for w in (self.view, self.criterion, self.min_prio):
            filt.addWidget(w)
        filt.addStretch(1)
        res.addLayout(filt)
        filt2 = QtWidgets.QHBoxLayout()               # zweite Filterzeile: kein Feld wird gekürzt
        self._build_rev_filters(filt2)
        filt2.addWidget(self.text_filter, 1)
        res.addLayout(filt2)
        props_row = QtWidgets.QHBoxLayout()
        props_row.addWidget(self.pos_btn)
        props_row.addWidget(self.rev_props_btn)
        props_row.addStretch(1)
        res.addLayout(props_row)
        self.table_note = WrapLabel()                 # gehört die Tabelle zur Auswahl, ist sie vollständig?
        self.table_note.setObjectName("propwarn")
        self.table_note.hide()
        res.addWidget(self.table_note)
        split = QtWidgets.QHBoxLayout()
        self.table = QtWidgets.QTableWidget()
        self.table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QtWidgets.QAbstractItemView.SingleSelection)
        self.table.verticalHeader().setVisible(False)
        self.table.itemSelectionChanged.connect(self._show_selected)
        self.table.setContextMenuPolicy(QtCore.Qt.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._table_menu)
        self.table.setMinimumHeight(300)
        self.table.setWordWrap(False)                # sonst kürzt Qt mehrzeilig und unleserlich
        self.table.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)   # nie seitlich scrollen
        self._elide = _ElideDelegate(self.table)
        self.table.setItemDelegate(self._elide)
        self.table.installEventFilter(self)          # bei Größenänderung Spalten neu verteilen
        self.table.horizontalHeader().setSectionsClickable(True)
        self.table.horizontalHeader().sectionClicked.connect(self._header_clicked)
        split.addWidget(self.table, 5)
        # Brett + Details in einem eigenen, scrollbaren Bereich: das Brett hat eine
        # feste Größe, der Text darunter darf es nie überdecken.
        side_w = QtWidgets.QWidget()
        side = QtWidgets.QVBoxLayout(side_w)
        side.setContentsMargins(0, 0, 0, 0)
        self.board = BoardView(square_size=56, margin=16)
        self.board_panel = BoardPanel(self.board, getattr(self.win, "eval_service", None), bar_width=26)
        side.addWidget(self.board_panel, 0, QtCore.Qt.AlignTop | QtCore.Qt.AlignHCenter)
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
        scroll.setMinimumWidth(self.board_panel.sizeHint().width() + 24)
        split.addWidget(scroll, 4)
        res.addLayout(split, 1)

        self.scope.currentIndexChanged.connect(self.refresh_selection)
        self.file.currentIndexChanged.connect(self.refresh_selection)
        self.color.currentIndexChanged.connect(self._update_release)
        self.ply_spin.valueChanged.connect(self._on_ply_changed)
        self.ply_unlimited.toggled.connect(self._on_ply_changed)
        self.history.toggled.connect(lambda _b: (self._preview_timer.start(), self._color_steps()))
        self.profile.currentIndexChanged.connect(lambda _i: (self._preview_timer.start(), self._color_steps()))
        self.chapters.itemChanged.connect(lambda _i: self._update_release())
        self.view.currentIndexChanged.connect(self.fill_table)
        self.view.currentIndexChanged.connect(lambda _i: self._color_steps())
        self.min_prio.currentIndexChanged.connect(self.fill_table)
        self.criterion.currentIndexChanged.connect(self.fill_table)
        self.text_filter.textChanged.connect(self.fill_table)
        self.rev_go_btn.clicked.connect(self.open_flow)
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
        scope = self.scope.currentData()
        # Nichts vorbelegt: erst der Nutzer wählt (bei Kapiteln heißt »keine Datei« = alle Dateien)
        self.file.addItem(t("– Datei wählen –", "– choose a file –") if scope != SCOPE_CHAPTERS
                          else t("– alle Dateien –", "– all files –"), None)
        for f in files:
            self.file.addItem(f, f)
        if cur in files:
            self.file.setCurrentIndex(files.index(cur) + 1)
        self.file.blockSignals(False)
        self.file.setEnabled(scope != SCOPE_ALL)
        self.file.setVisible(scope != SCOPE_ALL)      # bei »Ganzes Repertoire« gibt es keine Datei: nicht anzeigen
        self.file_lbl.setVisible(scope != SCOPE_ALL)
        self.file.setToolTip("" if scope != SCOPE_ALL else t(
            "Die Datei ist nur wählbar, wenn oben beim Umfang »Eine PGN-Datei« oder »Einzelne Kapitel« steht.",
            "The file can only be chosen when the scope above is »One PGN file« or »Single chapters«."))
        self.file_hint.setVisible(False)
        self.chapters.setVisible(scope == SCOPE_CHAPTERS)
        items = [self.chapters.item(i) for i in range(self.chapters.count())]
        ticked = {it.data(QtCore.Qt.UserRole): it.data(QtCore.Qt.UserRole + 1) for it in items
                  if it.checkState() == QtCore.Qt.Checked}
        # neu geladene Kapitel haben eine neue interne Nummer: dann über Datei und Namen wiederfinden
        lost = {tuple(k) for i, k in ticked.items() if k and i not in {tr.id for tr in trees}}
        self._files_memo = self._content_memo = None                     # das Repertoire kann sich inzwischen geändert haben
        self.chapters.blockSignals(True)
        self.chapters.clear()
        if scope == SCOPE_CHAPTERS:
            f = self.file.currentData()
            for tr in trees:
                if f and self.source_of(tr) != f:
                    continue
                it = QtWidgets.QListWidgetItem(self.win._tname_unique(tr) or t("(ohne Namen)", "(unnamed)"))
                it.setToolTip(tr.name or "")
                it.setData(QtCore.Qt.UserRole, tr.id)
                it.setFlags(it.flags() | QtCore.Qt.ItemIsUserCheckable)
                key = (self.source_of(tr) or "", tr.name or "")
                it.setData(QtCore.Qt.UserRole + 1, key)
                it.setCheckState(QtCore.Qt.Checked if tr.id in ticked or key in lost else QtCore.Qt.Unchecked)
                self.chapters.addItem(it)
        self.chapters.blockSignals(False)
        if scope == SCOPE_FILE:                 # Farbe aus der Datei vorschlagen
            sides = [tr.side for tr in trees if self.source_of(tr) == self.file.currentData()]
            # nur bei neuer Datei: beim bloßen Wiederkommen bleibt deine Farbe
            hint, self._colour_hint = getattr(self, "_colour_hint", None), (self.file.currentData(), tuple(sides))
            if sides and hint != self._colour_hint:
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

    def _profile(self, key: str | None = None):
        from opening_trainer.engine_config import for_theory
        return for_theory(self.win.engine_settings.profile(key or self.profile.currentData()))

    def _fit_color(self) -> None:
        """Gehört alles Gewählte zu EINER Farbe, steht sie fest: sonst würden Gegnerzüge als deine geprüft."""
        sides = {tr.side for tr in self._chosen_trees()} if self.scope.currentData() != SCOPE_ALL else set()
        fixed = len(sides) == 1 and sides <= {"white", "black"}
        if fixed:
            self.color.setCurrentIndex(0 if sides == {"white"} else 1)
        self.color.setEnabled(not fixed)
        self.color.setToolTip(t("Die Farbe steht durch die gewählte Eröffnung fest.",
                                "The colour is given by the chosen opening.") if fixed else "")

    def selected_trees(self) -> list:
        """Gewählte Kapitel, ohne solche der anderen Farbe."""
        other = "black" if self.color.currentData() == chess.WHITE else "white"
        return [tr for tr in self._chosen_trees() if tr.side != other]

    def _chosen_trees(self) -> list:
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
            if self.scope.currentData() == SCOPE_FILE and not self.file.currentData():
                return False, t("Bitte oben eine Datei wählen.", "Please choose a file above.")
            if self.scope.currentData() == SCOPE_CHAPTERS:
                return False, t("Bitte Kapitel ankreuzen.", "Please tick chapters.")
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
        n = len(trees)
        return True, t(f"✓ {n} Kapitel fehlerfrei gelesen.",
                       f"✓ {n} chapter{'s' if n != 1 else ''} read without errors.")

    def missing_text(self) -> str:
        """Was dem Ergebnis fehlt, ohne dass man es ihm ansieht — je mit dem Weg, es zu beheben."""
        out = []
        n = self._no_colour()
        if n and self.scope.currentData() != SCOPE_ALL:
            out.append(t(f"{n} Kapitel haben keine Farbe. " if n > 1 else "1 Kapitel hat keine Farbe. ",
                         f"{n} chapters have no colour. " if n > 1 else "1 chapter has no colour. ")
                       + t("Beim Start fragt die App, welche Farbe du spielst.",
                           "When you start, the app asks which colour you play.")
                       + f' <a href="colour">{t("Farbe zuordnen", "Assign colour")}</a>')
        n = sum(tr.side not in ("white", "black") for tr in self.win.tree_store.all())
        if n and self.scope.currentData() == SCOPE_ALL:
            out.append(t(f"{n} Kapitel haben keine Farbe und fehlen hier.", f"{n} chapters have no colour and are left out."
                         if n > 1 else "1 chapter has no colour and is left out.")
                       + f' <a href="colour">{t("Farbe zuordnen", "Assign colour")}</a>')
        n = len(self._chosen_trees()) - len(self.selected_trees()) if self.scope.currentData() != SCOPE_ALL else 0
        if n:
            out.append(t(f"{n} gewählte Kapitel gehören zur anderen Farbe und fehlen hier.",
                         f"{n} chosen chapters belong to the other colour and are left out."))
        if not getattr(self.win, "_lichess_token", ""):
            out.append(t("Geprüft wird allein mit Stockfish. Meisterpartien von Lichess kannst du dazunehmen.",
                         "Stockfish alone does the checking. You can add master games from Lichess.")
                       + f' <a href="token">{t("Kostenlos einrichten", "Set up for free")}</a>')
        return "<br>".join(out)

    def _no_colour(self) -> int:
        """Gewählte Kapitel ohne zugeordnete Farbe."""
        return sum(tr.side not in ("white", "black") for tr in self._chosen_trees())

    def _ask_colour(self, n: int) -> None:
        """Ohne Farbe ist unklar, welche Züge deine sind: erst fragen, dann rechnen."""
        box = QtWidgets.QMessageBox(self)
        box.setIcon(QtWidgets.QMessageBox.Question)
        box.setWindowTitle(t("Welche Farbe spielst du?", "Which colour do you play?"))
        box.setText(t(f"{n} gewählte Kapitel haben keine Farbe." if n > 1 else "1 gewähltes Kapitel hat keine Farbe.",
                      f"{n} chosen chapters have no colour." if n > 1 else "1 chosen chapter has no colour.") + "\n" +
                    t("Welche Farbe spielst du darin? Nur die Züge dieser Farbe werden als deine geprüft.",
                      "Which colour do you play in them? Only the moves of that colour are checked as yours.")
                    + (t(" Gewählte Kapitel der anderen Farbe werden dann nicht geprüft.",
                         " Chosen chapters of the other colour are then not checked.")
                       if n < len(self._chosen_trees()) else ""))
        white = box.addButton(t("Weiß", "White"), QtWidgets.QMessageBox.AcceptRole)
        black = box.addButton(t("Schwarz", "Black"), QtWidgets.QMessageBox.AcceptRole)
        cancel = box.addButton(t("Abbrechen", "Cancel"), QtWidgets.QMessageBox.RejectRole)
        box.setEscapeButton(cancel)
        box.setDefaultButton(cancel)             # die Eingabetaste darf keine Farbe raten

        def answer(btn) -> None:
            if btn in (white, black):
                self.color.setCurrentIndex(0 if btn is white else 1)
                self.start(colour_known=True)
        box.buttonClicked.connect(answer)
        self._colour_box = box
        self._colour_btns = (white, black)
        box.open()

    def _fix_missing(self, what: str) -> None:
        if what == "colour":
            self.win._open_library()
            self.win._side_buttons["none"].setChecked(True)
            self.win._set_side_filter("none")
        else:
            self.win._edit_lichess_token()
            self._update_release()

    @staticmethod
    def duration_text(seconds: float) -> str:
        m = max(1, round(seconds / 60))
        if m < 90:
            return t(f"Dauer etwa {m} Min.", f"Takes about {m} min.")
        h = round(m / 60)
        return t(f"Dauer etwa {h} Stunden; du kannst jederzeit abbrechen und später weitermachen.",
                 f"Takes about {h} hours; you can stop at any time and continue later.")

    # ---------- Halbzug-Grenze ----------
    def max_plies(self) -> int | None:
        return None if self.ply_unlimited.isChecked() else int(self.ply_spin.value())

    def _on_ply_changed(self, *_a) -> None:
        self.ply_spin.setEnabled(not self.ply_unlimited.isChecked())
        from dataclasses import replace
        self.thresholds = replace(self.thresholds, max_plies=self.max_plies())
        try:
            self.thresholds.save(self.settings_path())
        except OSError:
            pass
        self._preview_timer.start()
        self._color_steps()                     # ① verliert den Haken, wenn die Liste nicht mehr passt

    def stale_text(self) -> str:
        """Hinweis, wenn die Ergebnisse nicht zu dem gehören, was oben gewählt ist (Farbe, Datei, Kapitel,
        Grenze, Zugverlauf, Tiefe) — sonst stünde neben der neuen Auswahl ein Haken für etwas anderes."""
        rep = self.report
        if rep is None or self._thread is not None:
            return ""
        trees = self.selected_trees()
        files = {str(e.get("file", "")) for e in rep.sources or () if isinstance(e, dict)}
        prof, now = rep.profile or {}, self._profile()
        other = rep.chapters and (rep.color != self.color.currentData()
                                  or sorted(rep.chapters) != sorted(tr.name for tr in trees)
                                  or (files and files != {self.source_of(tr) for tr in trees if self.source_of(tr)}))
        was = getattr(rep, "content", None)           # nur bei Läufen dieser Sitzung bekannt
        changed = not other and was is not None and rep.max_plies == self.max_plies() and was != self._content(trees)
        limit = rep.max_plies != self.max_plies()
        history = bool(rep.history) != self.history.isChecked()
        depth = bool(prof) and (prof.get("depth"), prof.get("multipv")) != (now.depth, now.multipv)
        if not (other or limit or history or depth):
            if was is None and self._files_changed(rep):
                return t("⚠ Die PGN-Datei wurde seit diesem Bericht geändert. Für den jetzigen Stand bitte die "
                         "Analyse noch einmal starten.",
                         "⚠ The PGN file has been changed since this report. For its current state, please start the "
                         "analysis again.")
            return t("⚠ Dein Repertoire hat sich seit dieser Analyse geändert. Für den jetzigen Stand bitte die "
                     "Analyse noch einmal starten.",
                     "⚠ Your repertoire has changed since this analysis. For its current state, please start the "
                     "analysis again.") if changed else ""
        parts = []
        if rep.chapters:
            parts.append(t("Weiß", "White") if rep.color == chess.WHITE else t("Schwarz", "Black"))
            n = len(rep.chapters)
            if len(files) == 1:
                parts.append(next(iter(files)))
            if n == 1:
                parts.append(f"»{rep.chapters[0]}«" if t("d", "e") == "d" else f"“{rep.chapters[0]}”")
            else:
                parts.append(t(f"{n} Kapitel", f"{n} chapters"))

        def name(x):
            return t("ohne Grenze", "no limit") if x is None else t(f"Grenze {x} Halbzüge", f"limit {x} half-moves")
        parts.append(name(rep.max_plies) + (t(f" (jetzt: {name(self.max_plies())})", f" (now: {name(self.max_plies())})")
                                            if limit else ""))
        if history:
            parts.append(t("mit Zugverlauf", "with move history") if rep.history else
                         t("ohne Zugverlauf", "without move history"))
        if depth:
            parts.append(t(f"Tiefe {prof.get('depth')}, {prof.get('multipv')} Züge je Stellung",
                           f"depth {prof.get('depth')}, {prof.get('multipv')} moves per position"))
        what = ", ".join(parts)
        return t(f"⚠ Die Ergebnisse gehören zu einer anderen Auswahl: {what}. "
                 "Für die jetzige Auswahl bitte die Analyse starten.",
                 f"⚠ The results belong to a different selection: {what}. "
                 "For the current selection, please start the analysis.")

    def _files_changed(self, rep) -> bool:
        """Geöffneter Bericht: passen die PGN-Dateien noch zu den Prüfsummen von damals?"""
        memo = getattr(self, "_files_memo", None)
        if memo is None or memo[0] is not rep:
            old = {e.get("file"): e.get("sha256") for e in rep.sources or () if isinstance(e, dict) and e.get("sha256")}
            now = {e["file"]: e.get("sha256") for e in tx.source_entries(
                p for f, p in self.source_paths().items() if f in old)} if old else {}
            memo = self._files_memo = (rep, any(now.get(f, s) != s for f, s in old.items()))
        return memo[1]

    def _content(self, trees) -> tuple:
        memo, key = getattr(self, "_content_memo", None), (tuple(tr.id for tr in trees), self.max_plies())
        if memo is None or memo[0] != key:
            memo = self._content_memo = (key, th.content_key(trees, self.max_plies()))
        return memo[1]

    def settings_changed(self) -> None:
        """Engine-Einstellungen gespeichert, während diese Seite offen ist."""
        self._preview_timer.start()
        self._color_steps()

    def unchecked_text(self) -> str:
        """Nach einem Abbruch o. Ä.: wie viel noch ungeprüft ist. Leer, wenn alles gerechnet wurde."""
        rep = self.report
        if rep is None or rep.state == th.STATE_DONE:
            return ""
        p = rep.progress

        def n(x: int) -> str:
            return f"{x:,}".replace(",", " " if t("d", "e") == "d" else ",")
        return t(f"⚠ Die Analyse ist nicht fertig: {n(p.done)} von {n(p.total)} Stellungen sind geprüft, "
                 f"{n(max(p.total - p.done, 0))} noch nicht.",
                 f"⚠ The analysis is not finished: {n(p.done)} of {n(p.total)} positions are checked, "
                 f"{n(max(p.total - p.done, 0))} are not.")

    def preview_text(self, pv: "th.PlanPreview", sec_per_pos: float | None = None) -> str:
        def n(x: int) -> str:
            return f"{x:,}".replace(",", " " if t("d", "e") == "d" else ",")
        if pv.max_plies is None:
            txt = t(f"Ganze Linien: {n(pv.total_unlimited)} Stellungen", f"Whole lines: {n(pv.total_unlimited)} positions")
            fresh = pv.total_unlimited - pv.cached_limited
        else:
            txt = t(f"Mit Grenze {pv.max_plies}: {n(pv.total_limited)} Stellungen · ohne Grenze: {n(pv.total_unlimited)}",
                    f"With limit {pv.max_plies}: {n(pv.total_limited)} positions · without limit: {n(pv.total_unlimited)}")
            fresh = pv.total_limited - pv.cached_limited
        txt += t(f" · davon schon gerechnet: {n(pv.cached_limited)} · neu: {n(max(fresh, 0))}",
                 f" · already calculated: {n(pv.cached_limited)} · new: {n(max(fresh, 0))}")
        if sec_per_pos and fresh > 0:
            mins = round(fresh * sec_per_pos / 60)
            txt += t(f" · geschätzt ca. {mins} Min. (nach dem letzten Lauf)", f" · about {mins} min (based on the last run)")
        return txt

    def _preview_job(self, trees):
        """Alles, was die Vorschau braucht, auf dem Hauptfaden einsammeln; zurück kommt die
        reine Rechnung (ohne Widgets), die auch im Hintergrund laufen darf."""
        from opening_trainer.analysis_cache import AnalysisCache
        cache_path = self.win.analysis_cache_path if self._thread is None else None
        prof = self._profile()
        history = self.history.isChecked()
        args = (trees, self.color.currentData(), history, self.max_plies())

        def job():
            cache = AnalysisCache.load(cache_path) if cache_path is not None else None
            ids = self._cache_ids(prof, history) if cache is not None and cache.entries else None
            return th.plan_preview(*args, cache=cache, depth=int(prof.depth),
                                   multipv=int(prof.multipv), clear_hash=bool(prof.clear_hash), engine_ids=ids)
        return job

    _engine_lock = threading.Lock()
    _engine_seen: dict = {}              # (Datei, Änderungszeit) -> Kenndaten; Stockfish dafür nur einmal kurz starten

    @classmethod
    def _cache_ids(cls, prof, history: bool) -> set | None:
        """Unter welchen Kennungen der Lauf nach fertigen Rechnungen sucht — die Vorschau zählt genau diese."""
        from types import SimpleNamespace
        import chess.engine
        from opening_trainer.engine_analysis import CACHE_SPEED, engine_fingerprint
        from qt_app.engine import find_stockfish
        try:
            sf = find_stockfish()
            key = (str(sf), sf.stat().st_mtime_ns)
            with cls._engine_lock:
                if key not in cls._engine_seen:
                    cls._engine_seen[key] = None            # scheitert der Start, nicht jedes Mal neu warten
                    eng = chess.engine.SimpleEngine.popen_uci(str(sf))
                    try:
                        cls._engine_seen[key] = SimpleNamespace(
                            id=dict(eng.id), options=dict(eng.options),
                            protocol=SimpleNamespace(config=dict(eng.protocol.config)))
                        eng.quit()
                    finally:
                        eng.close()
            seen = cls._engine_seen[key]
            if seen is None:
                return None
            speeds = (prof.engine_options(),) if prof.clear_hash else (CACHE_SPEED, prof.engine_options())
            return {engine_fingerprint(seen, str(sf), prof.multipv, prof.clear_hash, history, speed) for speed in speeds}
        except Exception:  # noqa: BLE001 — Vorschau ist nur Zugabe: dann ohne Kennung zählen
            return None

    def _preview_key(self, trees) -> tuple:
        return (self.scope.currentData(), self.color.currentData(), self.history.isChecked(),
                self.max_plies(), self._profile(), self.win.engine_settings.stockfish_path,
                tuple((tr.id, len(tr.nodes)) for tr in trees))

    def update_preview_later(self) -> None:
        """Wie ``update_preview``, aber die Rechnung (mehrere Sekunden bei großem Repertoire)
        läuft nebenher: die Seite ist sofort bedienbar."""
        try:
            trees = self.selected_trees()
            if not trees:
                return self.update_preview()
            job = self._preview_job(trees)
        except Exception:  # noqa: BLE001 — Vorschau ist nur Zugabe
            return
        key = self._preview_key(trees)
        if getattr(self, "_later_key", None) == key:
            return
        self._later_key = key
        self.big_num.setText("…")
        self.cache_note.setText("")              # die alten Zahlen gehören zur vorigen Auswahl
        self.s1_sub.setText("")

        def run():
            try:
                pv = job()
            except Exception:  # noqa: BLE001
                pv = None
            try:
                self.preview_ready.emit(key, pv)
            except RuntimeError:                  # Seite inzwischen abgebaut
                pass
        threading.Thread(target=run, daemon=True).start()

    def _on_preview_ready(self, key, pv) -> None:
        if key != getattr(self, "_later_key", None):
            return
        self._later_key = None
        if key != self._preview_key(self.selected_trees()):      # inzwischen anders gewählt: neu zählen
            return self.update_preview_later()
        if pv is None:
            return
        self.update_preview(ready=pv)

    def update_preview(self, ready=None) -> None:
        try:
            trees = self.selected_trees()
            if not trees:
                self.preview.setText("")
                self.big_num.setText("0")
                self.cache_note.setText("")
                return
            if ready is not None:                    # schon im Hintergrund gerechnet
                pv = ready
            else:
                pv = self._preview_job(trees)()
            spp = th.seconds_per_position(self.report.progress) if self.report is not None else None
            self.preview.setText(self.preview_text(pv, spp))
            n_ = pv.total_limited if pv.max_plies is not None else pv.total_unlimited
            fresh_ = max(n_ - pv.cached_limited, 0)
            sep_ = " " if t("d", "e") == "d" else ","

            def num_(x: int) -> str:
                return f"{x:,}".replace(",", sep_)
            self.big_num.setText(num_(n_))
            note_ = t(f"{num_(pv.cached_limited)} davon sind schon gerechnet, {num_(fresh_)} kommen neu dazu.",
                      f"{num_(pv.cached_limited)} of them are already calculated, {num_(fresh_)} are new.")
            if fresh_ > 0:
                note_ += " " + self.duration_text(fresh_ * (spp or SEC_PER_POSITION))
            later_ = pv.total_unlimited - n_
            if later_ > 0:
                mv_ = (pv.max_plies + 1) // 2
                note_ += "\n" + t(f"{num_(later_)} Stellungen nach Zug {mv_} werden nicht geprüft.",
                                  f"{num_(later_)} positions after move {mv_} are not checked.")
            self.cache_note.setText(note_)
            side_ = t("Weiß", "White") if self.color.currentData() == chess.WHITE else t("Schwarz", "Black")
            lim_ = (t(f", bis Zug {(pv.max_plies + 1) // 2}", f", up to move {(pv.max_plies + 1) // 2}")
                    if pv.max_plies is not None else t(", ganze Linien", ", whole lines"))
            self.s1_sub.setText(t(f"{n_} Stellungen aus deinem {side_}-Repertoire{lim_}",
                                  f"{n_} positions from your {side_} repertoire{lim_}"))
        except Exception:  # noqa: BLE001 — Vorschau ist nur Zugabe, nie ein Grund für einen Fehler
            self.preview.setText("")

    def _update_release(self) -> None:
        self._fit_color()
        self._preview_timer.start()
        ok, text = self.release_status(self.selected_trees())
        self.release.setText(text + self.win._engine_fallback_note())
        from qt_app.main_window import UI_THEMES
        link = UI_THEMES[getattr(self.win, "_ui_theme", "light")]["accent"]
        miss = self.missing_text().replace("<a ", f'<a style="text-decoration:none; color:{link};" ')
        self.missing_lbl.setText(miss)
        self.missing_lbl.setVisible(bool(miss))
        self.release.setProperty("tone", "ok" if ok else "bad")
        self.release.style().unpolish(self.release)
        self.release.style().polish(self.release)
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

    def step_states(self) -> list[str]:
        """Zustand der Arbeitsschritte ①–③: erledigt / nächster Schritt / noch nicht dran."""
        rep = self.report
        if self.stale_text():
            return ["next", "later", "later"]
        done1 = rep is not None and rep.state == th.STATE_DONE
        db = getattr(rep, "database", None) if rep is not None else None
        done2 = db is not None and db.state == "complete"
        # ③ gilt erst als erledigt, wenn alle Befunde ab »untersuchen« ENTSCHIEDEN sind — bloßes
        # Ansehen der Befundliste ist keine Bearbeitung (Red-Team-Prüfung, Abschlussstatus)
        fs = self.final_status() if (done1 and done2 and hasattr(self, "final_status")) else None
        processed = bool(fs and fs["findings_processed"]["state"] == "erfuellt")
        if done1 and not done2:             # ② ist freiwillig: die Befunde sind schon da (Achim 2026-12-18)
            return ["done", "later", "next"]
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

    def _step_head(self, num: int, title: QtWidgets.QLabel, sub: QtWidgets.QLabel, right=None, row=None):
        """Kopf eines Schritts wie im Entwurf: Kreis mit Zahl, Titel, Untertitel, rechts ein Knopf."""
        row = row if row is not None else QtWidgets.QHBoxLayout()
        row.setSpacing(16)
        circle = QtWidgets.QLabel(str(num))
        circle.setObjectName("stepnum")
        circle.setAlignment(QtCore.Qt.AlignCenter)
        circle.setFixedSize(36, 36)
        self._step_nums.append(circle)
        row.addWidget(circle, 0, QtCore.Qt.AlignTop)
        col = QtWidgets.QVBoxLayout()
        col.setSpacing(2)
        title.setObjectName("steptitle")
        sub.setObjectName("hint")
        sub.setWordWrap(True)
        col.addWidget(title)
        col.addWidget(sub)
        row.addLayout(col, 1)
        if right is not None:
            for w in (right if isinstance(right, (list, tuple)) else [right]):
                row.addWidget(w, 0, QtCore.Qt.AlignTop)
        return row

    def _link_button(self, text: str, slot) -> QtWidgets.QPushButton:
        b = QtWidgets.QPushButton(text)
        b.setObjectName("linkbtn")
        b.setCursor(QtCore.Qt.PointingHandCursor)
        b.clicked.connect(slot)
        return b

    def _rule(self) -> QtWidgets.QFrame:
        f = QtWidgets.QFrame()
        f.setObjectName("rule")
        f.setFixedHeight(1)
        return f

    def _sync_depth(self) -> None:
        """Umschalter »Bis N Halbzüge | Ganze Linien« folgt Zahlenfeld und Haken."""
        n = self.ply_spin.value()
        self.depth.setLabel(0, t(f"Bis Zug {(n + 1) // 2}", f"Up to move {(n + 1) // 2}"))
        self.depth.setCurrentIndex(1 if self.ply_unlimited.isChecked() else 0)

    def _toggle_fine1(self) -> None:
        on = not self.fine1_box.isVisible()
        self.fine1_box.setVisible(on)
        self.fine1_toggle.setText(t("▾ Feineinstellungen", "▾ Fine settings") if on
                                  else t("▸ Feineinstellungen", "▸ Fine settings"))

    def _build_steps(self, outer) -> None:
        """Drei nummerierte Schritte statt einer Knopfreihe (Entwurf »Theorieanalyse«)."""
        # Schritt 1 — Kopf; Auswahl links, Zusammenfassung rechts
        self.s1_title = QtWidgets.QLabel("")
        self.s1_sub = QtWidgets.QLabel("")
        self.sel_toggle = self._link_button(t("Auswahl ändern", "Change selection"), self._toggle_selection)
        self._step_head(1, self.s1_title, self.s1_sub, [self.sel_toggle], row=self.s1_head)
        self.start_btn.setObjectName("step")
        card = QtWidgets.QFrame()
        card.setObjectName("sumcard")
        card.setFixedWidth(320)
        cl = QtWidgets.QVBoxLayout(card)
        cl.setContentsMargins(24, 20, 24, 24)
        cl.setSpacing(8)
        self.big_num = QtWidgets.QLabel("–")
        self.big_num.setObjectName("bignum")
        self.big_cap = QtWidgets.QLabel(t("Stellungen werden geprüft", "positions will be checked"))
        self.big_cap.setObjectName("bigcap")
        self.cache_note = QtWidgets.QLabel("")
        self.cache_note.setObjectName("hint")
        self.cache_note.setWordWrap(True)
        self.release.setObjectName("relnote")
        line_ = self.fontMetrics().lineSpacing()
        self.cache_note.setMinimumHeight(line_ * 3 + 6)       # Zeilenumbruch in fester Kartenbreite: Platz reservieren
        self.release.setMinimumHeight(line_ * 2 + 6)
        self.missing_lbl = QtWidgets.QLabel("")
        self.missing_lbl.setObjectName("propwarn")
        self.missing_lbl.setTextFormat(QtCore.Qt.RichText)
        self.missing_lbl.setWordWrap(True)
        self.missing_lbl.hide()
        self.missing_lbl.linkActivated.connect(self._fix_missing)
        for w in (self.big_num, self.big_cap, self.cache_note, self.release, self.missing_lbl, self.stale_lbl):
            cl.addWidget(w)
        cl.addSpacing(6)
        cl.addWidget(self.start_btn)
        self.sel_row.addWidget(card, 0, QtCore.Qt.AlignTop)
        self.sel_box.setVisible(True)
        self._sync_s1()
        outer.addSpacing(4)
        outer.addWidget(self._rule())
        # Schritt 2 — Meisterpraxis
        self.s2_title = QtWidgets.QLabel(t("Mit der Meisterpraxis vergleichen", "Compare with master practice"))
        self.s2_sub = QtWidgets.QLabel("")
        outer.addLayout(self._step_head(2, self.s2_title, self.s2_sub, None))
        self.box2 = QtWidgets.QWidget()
        b2 = QtWidgets.QVBoxLayout(self.box2)
        b2.setContentsMargins(52, 0, 0, 0)
        lab = QtWidgets.QLabel(t("Welche Partien?", "Which games?"))
        lab.setObjectName("rowname")
        b2.addWidget(lab)
        prow = QtWidgets.QHBoxLayout()
        prow.setSpacing(16)
        prow.addWidget(self.db_profile, 1)
        prow.addWidget(self.db_btn)
        b2.addLayout(prow)
        self.fine_toggle = self._link_button(t("▸ Feineinstellungen", "▸ Fine settings"), self._toggle_fine)
        b2.addWidget(self.fine_toggle, 0, QtCore.Qt.AlignLeft)
        self.fine_box = QtWidgets.QWidget()
        fl = QtWidgets.QHBoxLayout(self.fine_box)
        fl.setContentsMargins(0, 0, 0, 0)
        fl.addWidget(self.db_refresh)
        fl.addWidget(self.db_supp_all_btn)
        fl.addStretch(1)
        self.fine_box.setVisible(False)
        b2.addWidget(self.fine_box)
        self.master_box = QtWidgets.QWidget()
        mb = QtWidgets.QVBoxLayout(self.master_box)
        mb.setContentsMargins(0, 14, 0, 0)
        mb.setSpacing(4)
        mt = QtWidgets.QLabel(t("So oft spielen Meister deinen Zug", "How often masters play your move"))
        mt.setObjectName("sectitle")
        mb.addWidget(mt)
        mc = QtWidgets.QLabel(t("Häufig heißt nicht automatisch gut: Die Zahl zeigt die Praxis, nicht die Stärke.",
                                "Common is not automatically good: the number shows practice, not strength."))
        mc.setObjectName("hint")
        mb.addWidget(mc)
        self.master_grid = QtWidgets.QGridLayout()
        self.master_grid.setHorizontalSpacing(24)
        self.master_grid.setVerticalSpacing(0)
        self.master_grid.setColumnStretch(0, 1)
        mb.addLayout(self.master_grid)
        self.master_more = self._link_button(t("Alle Stellungen in der Tabelle  ›", "All positions in the table  ›"),
                                             self._open_master_table)
        mb.addWidget(self.master_more, 0, QtCore.Qt.AlignLeft)
        b2.addWidget(self.master_box)
        outer.addWidget(self.box2)
        outer.addSpacing(4)
        outer.addWidget(self._rule())
        # Schritt 3 — Befunde
        self.s3_title = QtWidgets.QLabel(t("Befunde durchgehen", "Review findings"))
        self.s3_sub = QtWidgets.QLabel("")
        outer.addLayout(self._step_head(3, self.s3_title, self.s3_sub, self.rev_go_btn))
        self.box3 = QtWidgets.QWidget()
        b3 = QtWidgets.QVBoxLayout(self.box3)
        b3.setContentsMargins(52, 4, 0, 0)
        def _row(label: str, links) -> QtWidgets.QHBoxLayout:
            r = QtWidgets.QHBoxLayout()
            r.setSpacing(22)
            lb = QtWidgets.QLabel(label)
            lb.setObjectName("hint")
            lb.setFixedWidth(84)                      # gleiche Anfangsspalte: alle Links beginnen untereinander
            r.addWidget(lb)
            for w in links:
                r.addWidget(w)
            r.addStretch(1)
            return r
        b3.addLayout(_row(t("Bericht:", "Report:"), [
            self._link_button(t("speichern", "save"), lambda: self.save_report()),
            self._link_button(t("öffnen", "open"), lambda: self.open_report()),
            self._link_button(t("exportieren (JSON, CSV, PGN)", "export (JSON, CSV, PGN)"),
                              lambda: self.export_report())]))
        b3.addLayout(_row(t("Weiteres:", "More:"), [
            self._link_button(t("Fassungen vergleichen", "compare versions"), lambda: self.compare_versions_dialog()),
            self.to_results_btn]))
        self.final_toggle = self._link_button(t("▸ Abschlussstatus", "▸ Completion status"), self._toggle_final)
        b3.addWidget(self.final_toggle, 0, QtCore.Qt.AlignLeft)
        self.final_lbl.setVisible(False)
        b3.addWidget(self.final_lbl)
        outer.addWidget(self.box3)
        outer.addStretch(1)

    def _toggle_final(self) -> None:
        on = not self.final_lbl.isVisible()
        self.final_lbl.setVisible(on)
        self.final_toggle.setText(t("▾ Abschlussstatus", "▾ Completion status") if on
                                  else t("▸ Abschlussstatus", "▸ Completion status"))

    def _open_master_table(self) -> None:
        self.view.setCurrentIndex(self.view.findData(VIEW_DB))
        self.tabs.setCurrentIndex(1)

    def fill_master_table(self) -> None:
        """Tabelle »So oft spielen Meister deinen Zug« (Schritt 2) aus dem Datenbank-Bericht."""
        while self.master_grid.count():
            w = self.master_grid.takeAt(0).widget()
            if w is not None:
                w.deleteLater()
        db = getattr(self.report, "database", None) if self.report is not None else None
        rows = []
        if db is not None:
            from opening_trainer import theory_db as tdb
            seen = set()
            thr = float(db.settings.get("freq_threshold_pct", 5.0)) / 100
            for r in self.report.own:
                if r.position_key in seen:
                    continue
                c = tdb.own_comparison(self.report, db, r)
                rep = (c or {}).get("repertoire")
                if not rep:
                    continue
                seen.add(r.position_key)
                rows.append((rep["frequency"], r, "practice_and_engine_disagree" in c.get("flags", []) or
                             rep["frequency"] < thr))
        rows.sort(key=lambda x: x[0])                # Auffälligstes (seltenste Züge) zuerst
        self.master_box.setVisible(bool(rows))
        self._master_total = len(rows)
        from qt_app.main_window import UI_THEMES
        th_ = UI_THEMES[getattr(self.win, "_ui_theme", "light")]
        from qt_app.ui_blocks import ThinProgress
        for col, text in enumerate((t("Stellung nach", "Position after"), t("Dein Zug", "Your move"),
                                    t("Anteil der Meisterpartien", "Share of master games"))):
            h = QtWidgets.QLabel(text)
            h.setObjectName("hint")
            self.master_grid.addWidget(h, 0, col)
        for i, (freq, r, flag) in enumerate(rows[:8], start=1):
            sep = self._rule()
            self.master_grid.addWidget(sep, 2 * i - 1, 0, 1, 4)
            pos = QtWidgets.QLabel(ttab.book_path(r.path or "") or t("(Start)", "(start)"))
            pos.setWordWrap(True)
            mv = QtWidgets.QLabel(f"<b>{r.move_san}</b>")
            for lb_ in (pos, mv):
                lb_.setContentsMargins(0, 9, 0, 9)
            bar = ThinProgress()
            bar.setProperty("fill", th_["warn"] if flag else th_["accent"])
            bar.setProperty("track", th_["border"])
            bar.setMinimumWidth(190)
            bar.set_fraction(freq)
            pct = QtWidgets.QLabel(f"{freq * 100:.0f} %")
            for w_, col in ((pos, 0), (mv, 1)):
                self.master_grid.addWidget(w_, 2 * i, col)
            bw = QtWidgets.QHBoxLayout()
            bw.setSpacing(10)
            bw.addWidget(bar, 1, QtCore.Qt.AlignVCenter)
            bw.addWidget(pct)
            holder = QtWidgets.QWidget()
            bw.setContentsMargins(0, 9, 0, 9)
            holder.setLayout(bw)
            self.master_grid.addWidget(holder, 2 * i, 2)
        more = len(rows) - 8
        self.master_more.setVisible(more > 0)
        if more > 0:
            self.master_more.setText(t(f"Alle {len(rows)} Stellungen in der Tabelle  ›",
                                       f"All {len(rows)} positions in the table  ›"))

    def _check_findings(self) -> None:
        if self.isVisible() and self.report is not None:
            self.flow.refresh()

    def open_flow(self) -> None:
        self.flow.refresh()
        self.tabs.setCurrentIndex(2)

    def _toggle_selection(self) -> None:
        self.sel_box.setVisible(not self.sel_box.isVisible())
        self._sync_s1()

    def _sync_s1(self) -> None:
        """Kopf von Schritt 1: Untertitel + »Auswahl ändern« nur, wenn die Auswahl eingeklappt ist."""
        shown = self.sel_box.isVisible()
        self.s1_sub.setVisible(not shown)
        self.sel_toggle.setVisible(self.report is not None)
        self.sel_toggle.setText(t("Auswahl einklappen", "Hide selection") if shown else t("Auswahl ändern", "Change selection"))

    def _toggle_fine(self) -> None:
        on = not self.fine_box.isVisible()
        self.fine_box.setVisible(on)
        self.fine_toggle.setText(t("▾ Feineinstellungen", "▾ Fine settings") if on else t("▸ Feineinstellungen", "▸ Fine settings"))

    def _update_step_blocks(self, states) -> None:
        """Kreise einfärben, Überschriften und Untertitel dem Stand anpassen."""
        if not hasattr(self, "s1_title"):
            return
        for circle, st in zip(self._step_nums, states):
            circle.setText("✓" if st == "done" else circle.text() if circle.text().isdigit() else str(self._step_nums.index(circle) + 1))
            if circle.property("step_state") != st:
                circle.setProperty("step_state", st)
                circle.style().unpolish(circle)
                circle.style().polish(circle)
        done1 = states[0] == "done"
        self.s1_title.setText(t("Mit Stockfish gerechnet", "Calculated with Stockfish") if done1
                              else t("Mit Stockfish rechnen", "Calculate with Stockfish"))
        have = self.report is not None
        if have:
            try:
                n_open, n_wait = self.flow.n_proposals()
                found = bool(self.flow._collect())       # nicht ``items``: die gehören evtl. noch zum Lauf davor
            except Exception:  # noqa: BLE001 — nur Anzeige
                n_open = n_wait = 0
                found = bool(self.flow.items)
            if n_wait:
                self.s3_sub.setText(t(f"{n_open} geprüfte Vorschläge, {n_wait} Befunde noch zu prüfen.",
                                      f"{n_open} checked proposals, {n_wait} findings still to be checked."))
            else:
                self.s3_sub.setText(t(f"{n_open} Befunde warten auf deine Entscheidung." if n_open > 1 else "1 Befund wartet auf deine Entscheidung.",
                                      f"{n_open} findings are waiting for your decision." if n_open > 1 else "1 finding is waiting for your decision.") if n_open else
                                t("Kein anderer Zug hat die Prüfung bestanden — Einzelheiten unter »Zur Info«.",
                                  "No other move passed the check — details under »For info«.") if found else
                                t("Keine eigenen Züge zu prüfen — Gegnerzüge und Variantenenden stehen in der Tabelle.", "No own moves to review — opponent moves and variation ends are in the table."))
            notes = [x for x in (self.stale_text(), self.unchecked_text()) if x]
            if notes:
                self.s3_sub.setText("\n".join(notes + ([self.s3_sub.text()] if found else [])))
            if getattr(self, "_sel_auto", None) != id(self.report):
                self._sel_auto = id(self.report)
                QtCore.QTimer.singleShot(1500, self._check_findings)     # gleich nach der Analyse prüfen
                self.sel_box.setVisible(not done1)
        else:
            self.s3_sub.setText(t("Erscheint nach der Analyse. Jeder Befund wird dann einzeln nachgeprüft, etwa 1 Minute je Befund.",
                                  "Appears after the analysis. Each finding is then double-checked, about 1 minute each."))
        # Schritt 2 und 3 klappen erst auf, wenn sie dran sind (wie im Entwurf)
        can2 = done1 or (have and self.report.state == th.STATE_DONE)      # auch zu einer früheren Auswahl
        self.box2.setVisible(can2)
        self.s2_sub.setVisible(states[1] != "done")
        self.s2_sub.setText(t("Freiwillig, für Schritt 3 nicht nötig. Zeigt zusätzlich, welche häufigen Gegnerzüge dir fehlen.",
                              "Optional, not needed for step 3. Also shows which common opponent moves you are missing.")
                            if can2 else
                            t("Freiwillig. Zeigt, was Meister in denselben Stellungen gespielt haben. Möglich, sobald die Analyse fertig ist.",
                              "Optional. Shows what masters played in the same positions. Possible once the analysis is done."))
        self.box3.setVisible(have)
        self.rev_go_btn.setVisible(have)
        self._sync_s1()
        db = getattr(self.report, "database", None) if have else None
        sig = (id(self.report), id(db), getattr(db, "state", None), len(db.results) if db is not None else 0)
        if sig != getattr(self, "_master_sig", None):
            self._master_sig = sig
            try:
                self.fill_master_table()
            except Exception:  # noqa: BLE001 — Anzeige-Zugabe, nie ein Grund, die Seite zu blockieren
                self.master_box.setVisible(False)

    def _sync_run_bar(self) -> None:
        """Laufleiste zeigen, solange etwas rechnet oder es etwas zu melden gibt."""
        running = self._thread is not None
        default = t("Noch keine Analyse.", "No analysis yet.")
        self.run_bar.setVisible(running or self.status.text() not in ("", default))
        self.cancel_btn.setVisible(running)
        self.run_prog.setVisible(running and getattr(self, "_run_frac", None) is not None)
        if running and getattr(self, "_run_frac", None) is not None:
            from qt_app.main_window import UI_THEMES
            th_ = UI_THEMES[getattr(self.win, "_ui_theme", "light")]
            self.run_prog.setProperty("fill", th_["accent"])
            self.run_prog.setProperty("track", th_["border"])
            self.run_prog.set_fraction(self._run_frac)

    def _color_steps(self) -> None:
        """Farbige Reihenfolge: grün = erledigt (✓), blau = nächster Schritt, grau = noch nicht dran."""
        has = self.report is not None
        self._sync_run_bar()
        self.res_stack.setCurrentIndex(1 if has else 0)
        self.to_results_btn.setVisible(has)
        if not hasattr(self, "rev_go_btn"):
            return
        stale = self.stale_text()
        self.stale_lbl.setText(stale)
        self.stale_lbl.setVisible(bool(stale))
        note = "\n".join(x for x in (stale, self.unchecked_text()) if x)
        self.table_note.setText(note)
        self.table_note.setVisible(bool(note))
        labels = ((self.start_btn, ("Analyse starten", "Start analysis")),
                  (self.db_btn, ("Neu abfragen", "Query again")
                   if getattr(self.report, "database", None) is not None else ("Abfragen", "Query")),
                  (self.rev_go_btn, ("Befunde öffnen", "Open findings")))
        if hasattr(self, "final_lbl"):
            self.final_lbl.setText(self.final_status_text() if self.report is not None else "—")
        states_now = self.step_states()
        self._update_step_blocks(states_now)
        for (btn, (de, en)), state in zip(labels, states_now):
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
            "Die Schwellen ordnen nur die Durchsicht. Befunde ab 0,30 Bauern (30 cp) siehst du immer.\n"
            "Zugqualität: Verlust gegenüber dem besten Enginezug (cp).\n"
            "Stellungsqualität: Nachteil der Repertoirefarbe (cp).",
            "Thresholds only order the review. Findings from 0.30 pawns (30 cp) are always shown.\n"
            "Move quality: loss against the best engine move (cp).\n"
            "Position quality: disadvantage of the repertoire colour (cp).")))
        spins = {}
        for grp, obj, label in (("relative", self.thresholds.relative, t("Zugqualität", "Move quality")),
                                ("absolute", self.thresholds.absolute, t("Stellungsqualität", "Position quality"))):
            for f, name in (("investigate", t("untersuchen ab", "investigate from")),
                            ("high", t("hoch ab", "high from")), ("urgent", t("dringend ab", "urgent from"))):
                sp = QtWidgets.QSpinBox()
                # »untersuchen« höchstens der Standardwert: ab dort ist alles ein Befund
                sp.setRange(0, 5000 if f != "investigate" else type(obj)().investigate)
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
            if {g: new.to_dict()[g] for g in raw} != raw:
                QtWidgets.QMessageBox.warning(dlg, t("Prüfschwellen", "Thresholds"), t(
                    "Die Werte müssen aufsteigen: untersuchen ≤ hoch ≤ dringend.",
                    "Values must ascend: investigate ≤ high ≤ urgent."))
                return
            from dataclasses import replace
            new = replace(new, max_plies=self.thresholds.max_plies)    # Halbzug-Grenze bleibt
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
    def _make_room(self) -> None:
        """Nie zwei Rechnungen zugleich: die Hintergrund-Prüfung der Befunde macht Platz."""
        center = getattr(self.win, "proposal_center", None)
        if center is not None:
            center.checker.busy = lambda: self._thread is not None
            center.checker.pause()

    def start_reference(self) -> None:
        obj = getattr(self, "shown_obj", None)
        if obj is None or self._thread is not None or self.report is None:
            return
        profile = self._profile("referenz")
        self._make_room()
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
    def start(self, _checked: bool = False, colour_known: bool = False) -> None:
        if self._thread is not None:
            return
        trees = self.selected_trees()
        ok, text = self.release_status(trees)
        if not ok:                               # Pflicht-Tor, auch wenn der Knopf umgangen wird
            self.release.setText(text)
            return
        n = self._no_colour()
        if n and not colour_known:               # nie raten: sonst würden Gegnerzüge als deine geprüft
            return self._ask_colour(n)
        profile = self._profile()
        plan = th.build_plan(trees, self.color.currentData(), self.history.isChecked(),
                             max_plies=self.max_plies())
        if plan.total == 0:
            self.status.setText(t("Die Auswahl enthält keine Züge.", "The selection contains no moves."))
            return
        self.report = None
        self.table.setRowCount(0)
        self._running_progress = th.Progress(total=plan.total, state=th.STATE_RUNNING)
        self._clock.start()
        self._make_room()
        self._thread = QtCore.QThread(self)
        self._pending_content = th.content_key(trees, self.max_plies())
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
        self._run_frac = None
        self._sync_run_bar()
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
            path = ttab.book_path(p.current_path)
            lines.append(t(f"Kapitel: {p.current_chapter} · Variante: {path or '(Startstellung)'}",
                           f"Chapter: {p.current_chapter} · variation: {path or '(start position)'}"))
        return "\n".join(lines)

    def progress_short(self, p: th.Progress, elapsed: float | None = None) -> str:
        """Eine feste, kurze Zeile für die Laufleiste (springt nicht)."""
        secs = int(p.elapsed_s if elapsed is None else elapsed)
        clock = f"{secs // 3600:d}:{secs // 60 % 60:02d}:{secs % 60:02d}"
        got = max(p.total - p.remaining, 0)
        return t(f"Stockfish rechnet · {got} von {p.total} Stellungen · {clock}",
                 f"Stockfish is calculating · {got} of {p.total} positions · {clock}")

    def _render_progress(self) -> None:
        p = self._running_progress
        if p is None:
            return
        elapsed = self._clock.elapsed() / 1000 if self._clock.isValid() and self._thread is not None else None
        self._run_frac = (max(p.total - p.remaining, 0) / p.total) if p.total else None
        self.status.setText(self.progress_short(p, elapsed))
        self._sync_run_bar()

    def _on_finished(self, report) -> None:
        self._teardown()
        report.sources = list(self._pending_meta.get("sources", []))
        report.pgn_validation = dict(self._pending_meta.get("pgn_validation", {}))
        report.content = getattr(self, "_pending_content", None)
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
                crit = " | ".join(f"{ttab.book_path(x['path'])} ({_ev_short(x['eval'])})" for x in c["critical_endpoints"]) or "—"
                vals = [c["positions_unique"], c["occurrences"]]
                cells = [(self._ch(c["chapter"]), c["chapter"])] + [(str(v), v) for v in vals] + [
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
                    (self._ch(r.chapter, r), r.chapter),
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
                    (self._ch(r.chapter, r), r.chapter),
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
            rows.append(([(prio_text(r.abs_priority), R[r.abs_priority]), (self._ch(r.chapter, r), r.chapter),
                          (r.path, r.path), (str(r.move_number), r.move_number),
                          (eval_text(r.eval), _ev_key(r.eval)),
                          (cont, cont), (str(r.reached_depth or "—"), r.reached_depth or 0)],
                         r, 0, R[r.abs_priority], r.fen))
        return heads, rows

    # ---------- Tabelle: wenige Spalten, Kapitel als Zwischenzeilen ----------
    def _table_layout(self, view, heads):
        """Welche Spalten die Tabelle zeigt (höchstens 5, ohne seitliches Scrollen).

        Rückgabe ``(spalten, benutzt, links_kürzen, dehnen)``: ``spalten`` = Liste
        ``(Überschrift, fn(cells, obj, rel, ab) -> (Text, Sortierschlüssel))``;
        ``benutzt`` = Indizes der vollen Zeile, die NICHT in den Details wiederholt
        werden; alle übrigen Angaben erscheinen rechts in den Details (nichts geht
        verloren). ``links_kürzen`` = Spalten, die vorne gekürzt werden (Zugfolgen:
        das Ende ist das Wichtige); ``dehnen`` = Spalte, die den Restplatz bekommt."""
        crit = self.criterion.currentData()
        white = lambda o: o.fen.split()[1] == "w"                                   # noqa: E731

        def importance(cells, obj, rel, ab):
            if crit == CRIT_REL or (crit == CRIT_MAX and cells[0][1] >= cells[1][1]):
                return cells[0]
            return cells[1]

        def path(cells, obj, rel, ab):
            txt = ttab.book_path(obj.path) or t("(Start)", "(start)")
            return txt, obj.path
        imp_head = t("Wichtigkeit", "Importance")
        pos_head = t("Stellung", "Position")
        if view == VIEW_OWN:
            def loss(cells, obj, rel, ab):
                v = obj.loss_cp
                return ("—" if v is None else "–" if v == 0 else f"{v / 100:.2f}"), (-1 if v is None else v)
            return ([(imp_head, importance),
                     (t("Stellung und dein Zug", "Position and your move"),
                      lambda c, o, r, a: (ttab.book_line(o.path, o.move_number, o.move_san, white(o)), o.path)),
                     (t("Engine", "Engine"),
                      lambda c, o, r, a: (ttab.numbered(o.move_number, o.best_san, white(o)), o.best_san or "")),
                     (t("Verlust (Bauern)", "Loss (pawns)"), loss)],
                    {2, 3, 4, 5, 6, 8}, {1}, 1)
        if view == VIEW_OPP:
            def missing(cells, obj, rel, ab):
                sans = [m.san for m in obj.missing]
                return (", ".join(sans) or "—"), len(sans)
            return ([(imp_head, importance), (pos_head, path),
                     (t("Fehlende Züge", "Missing moves"), missing),
                     (t("Bewertung", "Evaluation"), lambda c, o, r, a: c[8])],
                    {2, 3, 4, 8}, {1}, 1)
        if view == VIEW_END:
            return ([(imp_head, lambda c, o, r, a: c[0]), (t("Variante", "Line"), path),
                     (t("Bewertung", "Evaluation"), lambda c, o, r, a: c[4])],
                    {0, 1, 2, 3, 4}, {1}, 1)
        if view == VIEW_SUM:
            def total(i, j):
                return lambda c, o, r, a: (str(c[i][1] + c[j][1]), c[i][1] + c[j][1])
            return ([(heads[0], lambda c, o, r, a: c[0]), (heads[3], lambda c, o, r, a: c[3]),
                     (t("dringend", "urgent"), total(6, 9)), (t("hoch", "high"), total(5, 8)),
                     (t("Matt", "Mate"), lambda c, o, r, a: c[10])],
                    {0, 3, 10}, set(), 0)
        if view == VIEW_DB:
            return ([(heads[0], lambda c, o, r, a: c[0]), (pos_head, path),
                     (heads[6], lambda c, o, r, a: c[6]),
                     (t("Anteil Repertoirezug", "Repertoire move share"), lambda c, o, r, a: c[8])],
                    {0, 2, 3, 6, 8}, {1}, 1)
        if view == VIEW_REV:
            return ([(heads[0], lambda c, o, r, a: c[0]), (heads[2], lambda c, o, r, a: c[2]),
                     (pos_head, path), (heads[6], lambda c, o, r, a: c[6])],
                    {0, 2, 3, 4, 6}, {2}, 3)
        return [(h, (lambda i: lambda c, o, r, a: c[i])(i)) for i, h in enumerate(heads)], \
            set(range(len(heads))), set(), len(heads) - 1

    def sort_by(self, column: int, descending: bool = True) -> None:
        """Innerhalb jedes Kapitels nach ``column`` sortieren (Kopfzeile anklicken)."""
        self._sort = (column, descending)
        self.fill_table()

    def _header_clicked(self, column: int) -> None:
        col, desc = getattr(self, "_sort", (0, True))
        self.sort_by(column, (not desc) if column == col else column == 0)

    def result_rows(self) -> list:
        """``(Zeile, Objekt)`` aller Ergebniszeilen (ohne Kapitel-Zwischenzeilen)."""
        out = []
        for r in range(self.table.rowCount()):
            it = self.table.item(r, 0)
            if it is not None and not it.data(_HEADER_ROLE):
                out.append((r, it.data(QtCore.Qt.UserRole)))
        return out

    def fill_table(self) -> None:
        heads, rows = self._rows()
        need = self.min_prio.currentData()
        needle = self.text_filter.text().strip().lower()
        crit = self.criterion.currentData()
        view = self.view.currentData()
        cols, used, left, stretch = self._table_layout(view, heads)
        i_chap = heads.index(t("Kapitel", "Chapter")) if t("Kapitel", "Chapter") in heads else None
        i_path = heads.index(t("Variantenpfad", "Variation path")) if t("Variantenpfad", "Variation path") in heads \
            else None
        shown = []
        for cells, obj, rel, ab, fen in rows:
            rank = rel if crit == CRIT_REL else ab if crit == CRIT_ABS else max(rel, ab)
            if need == 99 and rank != th.PRIO_RANK[th.PRIO_MATE]:
                continue
            if need not in (-1, 99) and rank < need:
                continue
            tcells = [fn(cells, obj, rel, ab) for _h, fn in cols]
            if needle and not any(needle in c[0].lower() or (isinstance(c[1], str) and needle in c[1].lower())
                                  for c in list(cells) + tcells):      # auch der Kapitelname der PGN-Datei
                continue
            chapter = cells[i_chap][1] if (i_chap is not None and obj is not None) else None   # Kapitelname (Schlüssel)
            info = {"chapter": chapter,
                    "path": ttab.book_path(cells[i_path][1] or "") if i_path is not None else None,
                    "extras": [(heads[i], cells[i][0]) for i in range(len(heads)) if i not in used]}
            shown.append((tcells, obj, rank, info))
        col, desc = getattr(self, "_sort", (0, True))
        if col >= len(cols):
            col, desc = 0, True
        key = lambda s: s[0][col][1]                                                 # noqa: E731
        if view == VIEW_SUM:
            groups = [(None, sorted(shown, key=key, reverse=desc))]
        else:
            groups = ttab.group_by_chapter(shown, chapter=lambda s: self._group_key(s[1]) if s[3]["chapter"] else "", rank=lambda s: s[2],
                                           sort_key=key, descending=desc)
        tb = self.table
        tb.setSortingEnabled(False)
        tb.clear()
        tb.clearSpans()
        tb.setColumnCount(len(cols))
        tb.setHorizontalHeaderLabels([h for h, _fn in cols])
        hh = tb.horizontalHeader()
        # linksbündig: bei breiten Spalten stünde die Überschrift sonst mittig außerhalb
        hh.setDefaultAlignment(QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter)
        hh.setSortIndicatorShown(True)
        hh.setSortIndicator(col, QtCore.Qt.DescendingOrder if desc else QtCore.Qt.AscendingOrder)
        self._elide.left_cols = set(left)
        self._info_by_obj = {}
        tb.setRowCount(sum(len(items) + (1 if ch is not None else 0) for ch, items in groups))
        r = 0
        bold = QtGui.QFont(tb.font())
        bold.setBold(True)
        for ch, items in groups:
            if ch is not None:
                n = len(items)
                head = _SortItem(f"{(self._group_title(ch) if ch else '') or t('(ohne Kapitel)', '(no chapter)')}  ·  "
                                 + t(f"{n} Stellung" + ("en" if n != 1 else ""),
                                     f"{n} position" + ("s" if n != 1 else "")))
                head.setFlags(QtCore.Qt.ItemIsEnabled)
                head.setFont(bold)
                head.setData(_HEADER_ROLE, True)
                head.setBackground(tb.palette().alternateBase())
                tb.setItem(r, 0, head)
                if len(cols) > 1:
                    tb.setSpan(r, 0, 1, len(cols))
                r += 1
            for tcells, obj, _rank, info in items:
                for c, (text, k) in enumerate(tcells):
                    it = _SortItem(text, k)
                    if len(text) > 24:
                        it.setToolTip(text)
                    if c == 0:
                        it.setData(QtCore.Qt.UserRole, obj)
                        it.setData(_INFO_ROLE, info)
                    tb.setItem(r, c, it)
                if obj is not None:
                    self._info_by_obj[id(obj)] = info
                r += 1
        self._fit = (set(left) | {stretch}, stretch)
        self._fit_columns()
        self._update_actions()

    def _fit_columns(self) -> None:
        """Spalten auf die sichtbare Breite verteilen — nie seitlich scrollen.
        Passt alles, bekommt die Dehn-Spalte den Rest; sonst werden nur die
        Text-Spalten (Zugfolge, Begründung) schmaler und gekürzt."""
        tb = self.table
        n = tb.columnCount()
        if not n:
            return
        shrink, stretch = getattr(self, "_fit", (set(), n - 1))
        hh = tb.horizontalHeader()
        hh.setStretchLastSection(False)
        # Kapitel-Zwischenzeilen spannen alle Spalten, Qt misst ihren Text aber in Spalte 0 mit:
        # während des Messens leeren
        heads = [(it, it.text()) for it in (tb.item(r, 0) for r in range(tb.rowCount()))
                 if it is not None and it.data(_HEADER_ROLE)]
        for it, _text in heads:
            it.setText("")
        widths = []
        for c in range(n):
            hh.setSectionResizeMode(c, QtWidgets.QHeaderView.ResizeToContents)
            widths.append(hh.sectionSize(c))
            hh.setSectionResizeMode(c, QtWidgets.QHeaderView.Interactive)
        for it, text in heads:
            it.setText(text)
        # Platz für die senkrechte Bildlaufleiste immer freihalten (sie erscheint erst
        # nach dem Füllen — sonst stünde die letzte Spalte ein paar Punkte über)
        avail = tb.width() - 2 * tb.frameWidth() - tb.verticalScrollBar().sizeHint().width()
        over = sum(widths) - avail
        if over < 0 and stretch is not None and stretch < n:
            widths[stretch] -= over
        elif over > 0:
            # erst die Dehn-Spalte (z. B. Begründung) bis auf 220 Punkte, dann die übrigen
            # Textspalten (Zugfolge) bis auf 120 Punkte schmaler machen
            order = [stretch] + sorted(c for c in shrink if c != stretch)
            for c in order:
                if c is None or c >= n or over <= 0:
                    continue
                floor = 220 if c == stretch and len(shrink) > 1 else 120
                cut = min(over, max(0, widths[c] - floor))
                widths[c] -= cut
                over -= cut
        for c in range(n):
            tb.setColumnWidth(c, max(40, widths[c]))

    def eventFilter(self, obj, ev):  # noqa: N802
        if obj is getattr(self, "table", None) and ev.type() == QtCore.QEvent.Resize:
            QtCore.QTimer.singleShot(0, self._fit_columns)
        return super().eventFilter(obj, ev)

    def _table_menu(self, pos) -> None:
        """Rechtsklick auf eine Zeile: dieselben Aktionen wie »Gewählte Stellung …«."""
        if getattr(self, "shown_obj", None) is not None and self.pos_btn.isEnabled():
            self.pos_menu.popup(self.table.viewport().mapToGlobal(pos))

    def _show_selected(self) -> None:
        """Stellung des gewählten Eintrags aufs Brett übernehmen + Details zeigen."""
        rows = self.table.selectionModel().selectedRows() if self.table.selectionModel() else []
        if not rows:
            return
        first = self.table.item(rows[0].row(), 0)
        if first is None or first.data(_HEADER_ROLE):        # Kapitel-Zwischenzeile
            return
        obj = first.data(QtCore.Qt.UserRole)
        if obj is None:                          # Kapitelübersicht: keine einzelne Stellung
            info = first.data(_INFO_ROLE) or {}
            self.detail.setText("\n".join([first.text()] + [f"{h}: {v}" for h, v in info.get("extras", [])]))
            self.shown_obj = None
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
        info = getattr(self, "_info_by_obj", {}).get(id(obj)) or {}
        lines = []
        if info.get("chapter"):
            opening = self._ch(info["chapter"], obj)
            lines.append(t("Eröffnung: ", "Opening: ") + opening)
            if opening != info["chapter"]:
                lines.append(t("Kapitel in der PGN-Datei: ", "Chapter in the PGN file: ") + info["chapter"])
        if info.get("path") is not None:
            lines.append(t("Zugfolge: ", "Moves: ") + (info["path"] or t("(Start)", "(start)")))
        lines += [f"{h}: {v}" for h, v in info.get("extras", [])]
        if lines:
            lines.append("")
        top = len(lines)                       # Konflikthinweise kommen direkt hierhin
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
        lines[top:top] = self.conflict_lines(obj)
        lines += self.rev_detail_lines(obj)
        lines += self.db_detail_lines(obj)
        lines += ["", f"FEN: {obj.fen}"]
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
