"""Drei Unterseiten aus dem Entwurf: »Geladene Dateien«, »Analyseprofile«, »Neue Fassung«.

Jede Seite ist ein eigenes Widget, das ``win`` (das Hauptfenster) kennt und nur dessen
vorhandene Funktionen aufruft — die Logik (Quellen entfernen, Profile speichern, Fassung
erzeugen) steckt weiter an ihrem alten Ort.
"""
from __future__ import annotations

from pathlib import Path

import chess
from PySide6 import QtCore, QtGui, QtWidgets

from qt_app.i18n import t


def _scroll(inner: QtWidgets.QWidget) -> QtWidgets.QScrollArea:
    area = QtWidgets.QScrollArea()
    area.setWidgetResizable(True)
    area.setFrameShape(QtWidgets.QFrame.NoFrame)
    area.setWidget(inner)
    return area


def _line() -> QtWidgets.QFrame:
    f = QtWidgets.QFrame()
    f.setObjectName("hline")
    f.setFixedHeight(1)
    return f


def _back_link(win, text: str, target) -> QtWidgets.QPushButton:
    b = QtWidgets.QPushButton(text)
    b.setObjectName("linkbtn")
    b.setCursor(QtCore.Qt.PointingHandCursor)
    b.clicked.connect(target)
    return b


# ---------------------------------------------------------------- Geladene Dateien
class SourcesPage(QtWidgets.QScrollArea):
    COLS = (130, 90, 110)          # Farbe | Kapitel | Entfernen

    def __init__(self, win) -> None:
        super().__init__()
        self.win = win
        self.setWidgetResizable(True)
        self.setFrameShape(QtWidgets.QFrame.NoFrame)
        inner = QtWidgets.QWidget()
        self.setWidget(inner)
        col = QtWidgets.QVBoxLayout(inner)
        col.setContentsMargins(44, 30, 44, 36)
        col.setSpacing(6)
        col.addWidget(_back_link(win, t("Zurück zu allen Eröffnungen", "Back to all openings"), win._open_library),
                      0, QtCore.Qt.AlignLeft)
        head = QtWidgets.QHBoxLayout()
        head.addWidget(win._lbl("name", t("Geladene Dateien", "Loaded files")), 1)
        for text, fn in ((t("PGN laden", "Load PGN"), win._load_pgn_dialog),
                         (t("Ordner laden", "Load folder"), win._load_folder_dialog)):
            b = QtWidgets.QPushButton(text)
            b.clicked.connect(fn)
            head.addWidget(b)
        col.addLayout(head)
        self.status = win._lbl("rowname", "")
        self.status.setWordWrap(True)
        col.addWidget(self.status)
        self.sub = win._lbl("hint", "")
        self.sub.setWordWrap(True)
        col.addWidget(self.sub)
        col.addSpacing(8)

        th = QtWidgets.QWidget()
        hl = QtWidgets.QHBoxLayout(th)
        hl.setContentsMargins(0, 4, 0, 4)
        hl.addWidget(win._lbl("hint", t("Datei", "File")), 1)
        for text, w, right in ((t("Farbe", "Colour"), self.COLS[0], False),
                               (t("Kapitel", "Chapters"), self.COLS[1], True), ("", self.COLS[2], True)):
            lab = win._lbl("hint", text)
            lab.setFixedWidth(w)
            if right:
                lab.setAlignment(QtCore.Qt.AlignRight)
            hl.addWidget(lab)
        col.addWidget(th)
        col.addWidget(_line())
        self.rows = QtWidgets.QVBoxLayout()
        self.rows.setSpacing(0)
        col.addLayout(self.rows)

        col.addSpacing(26)
        col.addWidget(win._lbl("sectitle", t("Eigene Bäume", "Own trees")))
        col.addWidget(win._lbl("hint", t("Bäume, die du selbst im Editor gebaut hast, gehören zu keiner Datei.",
                                         "Trees you built yourself in the editor belong to no file.")))
        col.addSpacing(6)
        own = QtWidgets.QPushButton(t("Eigene Bäume verwalten", "Manage own trees"))
        own.clicked.connect(win._manage_trees)
        col.addWidget(own, 0, QtCore.Qt.AlignLeft)
        col.addSpacing(18)
        col.addWidget(_line())
        col.addSpacing(18)
        col.addWidget(win._lbl("sectitle", t("Repertoire leeren", "Clear repertoire")))
        d = win._lbl("hint", t("Entfernt alle Dateien und alle Bäume aus dem Programm. Deine PGN-Dateien bleiben auf dem "
                               "Mac, und eine Sicherung der Bäume bleibt im Datenordner.",
                               "Removes all files and all trees from the program. Your PGN files stay on the Mac and a "
                               "backup of the trees stays in the data folder."))
        d.setWordWrap(True)
        col.addWidget(d)
        col.addSpacing(6)
        clear = QtWidgets.QPushButton(t("Alles leeren", "Clear everything"))
        clear.setObjectName("danger")
        clear.clicked.connect(win._reset_repertoire)
        col.addWidget(clear, 0, QtCore.Qt.AlignLeft)
        col.addStretch(1)

    def refresh(self) -> None:
        from opening_trainer.tree_sync import pgn_files_of_source
        win = self.win
        theme = __import__("qt_app.main_window", fromlist=["UI_THEMES"]).UI_THEMES[win._ui_theme]
        while self.rows.count():
            it = self.rows.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        cat = win._catalog()
        by_file: dict = {}
        for e in cat:
            by_file.setdefault(e.source_name, []).append(e)
        sources = win._effective_sources()
        total_ch = 0
        def side_of(entries) -> str:
            sides = {win._side_of_line(e) for e in entries} - {None}
            return (t("Weiß", "White") if sides == {"white"} else t("Schwarz", "Black") if sides == {"black"}
                    else t("Gemischt", "Mixed") if sides else t("nicht zugeordnet", "not assigned"))

        def add_row(name: str, tip: str, side: str, n, src=None, indent=0, bold=True) -> None:
            w = QtWidgets.QWidget()
            h = QtWidgets.QHBoxLayout(w)
            h.setContentsMargins(indent, 14 if bold else 9, 0, 14 if bold else 9)
            nm = QtWidgets.QLabel(name)
            nm.setObjectName("duename" if bold else "rowsub")
            nm.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Preferred)
            nm.setToolTip(tip)
            h.addWidget(nm, 1)
            c1 = QtWidgets.QLabel(side)
            c1.setFixedWidth(self.COLS[0])
            c2 = QtWidgets.QLabel(str(n))
            c2.setFixedWidth(self.COLS[1])
            c2.setAlignment(QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter)
            h.addWidget(c1)
            h.addWidget(c2)
            if src is not None:
                rm = QtWidgets.QPushButton(t("Entfernen", "Remove"))
                rm.setObjectName("linkbtn")
                rm.setCursor(QtCore.Qt.PointingHandCursor)
                rm.clicked.connect(lambda _=False, s=src: self._remove(s))
            else:
                rm = QtWidgets.QLabel("")
            rm.setFixedWidth(self.COLS[2])
            h.addWidget(rm)
            self.rows.addWidget(w)
            if bold:
                self.rows.addWidget(_line())

        total_files = 0
        for src in sources:
            p = Path(src)
            files = pgn_files_of_source(src)
            names = [f.name for f in files] or [p.name]
            total_files += len(names)
            entries = [e for n in names for e in by_file.get(n, [])]
            total_ch += len(entries)
            if p.is_dir():
                add_row(p.name, src, side_of(entries), len(entries), src=src)
                for n in sorted(names):
                    ent = by_file.get(n, [])
                    add_row(Path(n).stem, n, side_of(ent), len(ent), indent=18, bold=False)
                self.rows.addWidget(_line())
            else:
                add_row(p.stem if p.suffix.lower() == ".pgn" else p.name, src, side_of(entries), len(entries), src=src)
        issues = win._pgn_issues
        if not sources:
            self.status.setText(t("Noch keine Datei geladen.", "No file loaded yet."))
            self.sub.setText(t("Lade eine PGN-Datei oder einen Ordner mit PGN-Dateien.",
                               "Load a PGN file or a folder of PGN files."))
        else:
            if issues:
                self.status.setText("⚠ " + win._pgn_issue_summary())
            else:
                self.status.setText(t(f"Alle {total_files} Dateien sind vollständig eingelesen." if total_files != 1
                                      else "Die Datei ist vollständig eingelesen.",
                                      f"All {total_files} files were read completely."))
            self.status.setStyleSheet(f"color: {theme['bad'] if issues else theme['ok']};")
            self.sub.setText(t(f"Sie enthalten {total_ch} Kapitel. Wenn du eine Datei entfernst, verschwindet sie nur "
                               "aus dem Programm, nicht von deinem Mac.",
                               f"They contain {total_ch} chapters. Removing a file only removes it from the "
                               "program, not from your Mac."))

    def _remove(self, src: str) -> None:
        win = self.win
        name = Path(src).name
        if QtWidgets.QMessageBox.warning(
                self, t("Repertoire entfernen?", "Remove repertoire?"),
                t(f"»{name}« aus der App entfernen?\n\nDie Eröffnungen werden ausgeladen. Deine PGN-Datei auf der "
                  "Platte bleibt erhalten.",
                  f"Remove »{name}« from the app?\n\nIts openings get unloaded. Your PGN file on disk is kept."),
                QtWidgets.QMessageBox.StandardButton.Yes | QtWidgets.QMessageBox.StandardButton.Cancel,
                QtWidgets.QMessageBox.StandardButton.Cancel) == QtWidgets.QMessageBox.StandardButton.Yes:
            win._remove_pgn_source(src)
            self.refresh()


# ---------------------------------------------------------------- Analyseprofile
class ProfilesPage(QtWidgets.QScrollArea):
    FIELDS = (("depth", ("Suchtiefe", "Depth")), ("multipv", ("Varianten", "Variations")),
              ("threads", ("Rechenkerne", "Cores")), ("hash_mb", ("Speicher (MB)", "Memory (MB)")))
    DESCR = {"schnell": ("Gleich genau, lässt dem Mac mehr Rechenkerne frei", "Just as accurate, leaves the Mac more free cores"),
             "theorie": ("Voreinstellung", "Default"),
             "tiefe": ("Für einzelne schwierige Stellungen", "For single difficult positions"),
             "referenz": ("Liefert bei jedem Lauf dasselbe Ergebnis", "Gives the same result on every run")}
    NAMES = {"schnell": ("Schonend", "Gentle"), "theorie": ("Theorieanalyse", "Theory analysis"),
             "tiefe": ("Tiefe", "Deep"), "referenz": ("Referenz", "Reference")}

    def __init__(self, win) -> None:
        super().__init__()
        from opening_trainer.engine_config import PROFILE_ORDER
        self.win = win
        self.setWidgetResizable(True)
        self.setFrameShape(QtWidgets.QFrame.NoFrame)
        inner = QtWidgets.QWidget()
        self.setWidget(inner)
        col = QtWidgets.QVBoxLayout(inner)
        col.setContentsMargins(44, 30, 44, 36)
        col.setSpacing(6)
        col.addWidget(_back_link(win, t("Zurück zu den Einstellungen", "Back to settings"), win._open_settings),
                      0, QtCore.Qt.AlignLeft)
        col.addWidget(win._lbl("name", t("Analyseprofile", "Analysis profiles")))
        intro = win._lbl("hint", t("Sie legen fest, wie gründlich Stockfish in der Theorieanalyse rechnet. Training, "
                                   "Partien gegen Stockfish und Repertoire-Prüfung bleiben davon unberührt.",
                                   "They set how thoroughly Stockfish calculates in the theory analysis. Training, "
                                   "games against Stockfish and the repertoire check are not affected."))
        intro.setWordWrap(True)
        col.addWidget(intro)
        col.addSpacing(16)
        grid = QtWidgets.QGridLayout()
        grid.setHorizontalSpacing(18)
        grid.setVerticalSpacing(0)
        grid.setColumnStretch(0, 1)
        grid.addWidget(win._lbl("hint", t("Profil", "Profile")), 0, 0)
        for c, (_f, (de, en)) in enumerate(self.FIELDS, 1):
            grid.addWidget(win._lbl("hint", t(de, en)), 0, c)
        grid.addWidget(win._lbl("hint", t("Speicher leeren", "Clear memory")), 0, len(self.FIELDS) + 1)
        grid.addWidget(_line(), 1, 0, 1, len(self.FIELDS) + 2)
        self.fields: dict = {}
        self.order = list(PROFILE_ORDER)
        for r, key in enumerate(self.order):
            row = 2 + r * 2
            box = QtWidgets.QVBoxLayout()
            box.setSpacing(1)
            box.setContentsMargins(0, 10, 0, 10)
            box.addWidget(win._lbl("rowname", t(*self.NAMES[key])))
            box.addWidget(win._lbl("hint", t(*self.DESCR[key])))
            holder = QtWidgets.QWidget()
            holder.setLayout(box)
            grid.addWidget(holder, row, 0)
            for c, (field, _l) in enumerate(self.FIELDS, 1):
                sp = QtWidgets.QSpinBox()
                sp.setFixedWidth(110)
                grid.addWidget(sp, row, c, QtCore.Qt.AlignVCenter)
                self.fields[(key, field)] = sp
            cb = QtWidgets.QCheckBox()
            grid.addWidget(cb, row, len(self.FIELDS) + 1, QtCore.Qt.AlignVCenter)
            self.fields[(key, "clear_hash")] = cb
            grid.addWidget(_line(), row + 1, 0, 1, len(self.FIELDS) + 2)
        col.addLayout(grid)
        col.addSpacing(14)
        expl = win._lbl("hint", t("Suchtiefe: wie viele Halbzüge Stockfish vorausrechnet. Varianten: wie viele beste "
                                  "Züge es vergleicht. Speicher leeren: Jede Stellung beginnt ohne Vorwissen aus der "
                                  "vorigen.",
                                  "Depth: how many plies Stockfish calculates ahead. Variations: how many best moves "
                                  "it compares. Clear memory: every position starts without knowledge of the last."))
        expl.setWordWrap(True)
        col.addWidget(expl)
        self.warn = win._lbl("hint", "")
        self.warn.setWordWrap(True)
        col.addWidget(self.warn)
        col.addSpacing(10)
        btns = QtWidgets.QHBoxLayout()
        self.save_btn = QtWidgets.QPushButton(t("Speichern", "Save"))
        self.save_btn.setObjectName("primary")
        self.save_btn.clicked.connect(self.save)
        self.reset_btn = QtWidgets.QPushButton(t("Voreinstellungen wiederherstellen", "Restore defaults"))
        self.reset_btn.clicked.connect(self.restore_defaults)
        btns.addWidget(self.save_btn)
        btns.addWidget(self.reset_btn)
        btns.addStretch(1)
        col.addLayout(btns)
        col.addStretch(1)
        self._caps = None

    def refresh(self) -> None:
        from opening_trainer.engine_config import minimum
        win = self.win
        caps, _err = win._engine_probe(win.engine_settings.stockfish_path or "")
        self._caps = caps
        if caps is not None:
            b = caps.bounds()
            for (key, field), w in self.fields.items():
                if field != "clear_hash":
                    lo, hi = int(b[field][0]), int(b[field][1])
                    w.setRange(min(max(lo, minimum(field) or 0), hi), hi)
        self.fill(win.engine_settings.profiles)
        self.warn.setText("")

    def fill(self, profiles) -> None:
        for key in self.order:
            p = profiles[key]
            for field, _l in self.FIELDS:
                self.fields[(key, field)].setValue(int(getattr(p, field)))
            self.fields[(key, "clear_hash")].setChecked(bool(p.clear_hash))

    def restore_defaults(self) -> None:
        from opening_trainer.engine_config import DEFAULT_PROFILES
        self.fill(DEFAULT_PROFILES)

    def save(self) -> None:
        from dataclasses import replace
        from opening_trainer.engine_config import EngineSettings, validate_profile
        win = self.win
        if self._caps is None:
            self.warn.setText(t("✗ Engine nicht nutzbar — Pfad unter Einstellungen → Stockfish prüfen.",
                                "✗ Engine not usable — check the path under Settings → Stockfish."))
            return
        settings = EngineSettings(stockfish_path=win.engine_settings.stockfish_path,
                                  profiles=dict(win.engine_settings.profiles))
        hard, soft = [], []
        for key in self.order:
            vals = {f: int(self.fields[(key, f)].value()) for f, _l in self.FIELDS}
            vals["clear_hash"] = self.fields[(key, "clear_hash")].isChecked()
            prof = replace(settings.profile(key), **vals)
            for prob in validate_profile(prof, self._caps):
                msg = f"{t(*self.NAMES[key])}: {prob.field} = {prob.value} ({prob.low}–{prob.high})"
                (hard if prob.hard else soft).append(msg)
            settings.profiles[key] = prof
        if hard:
            self.warn.setText("✗ " + "; ".join(hard))
            return
        settings.save(win.engine_settings_path)
        win.engine_settings = settings
        from qt_app.engine import set_custom_stockfish
        set_custom_stockfish(settings.stockfish_path)
        self.warn.setText(("⚠ " + t("Mehr als die Hardware hergibt: ", "More than the hardware offers: ")
                           + "; ".join(soft) + "  ·  ") if soft else "")
        self.warn.setText(self.warn.text() + t("✓ Gespeichert.", "✓ Saved."))


# ---------------------------------------------------------------- Neue Fassung
class NewVersionPage(QtWidgets.QScrollArea):
    def __init__(self, win) -> None:
        super().__init__()
        from qt_app.board_panel import BoardPanel
        from qt_app.board_view import BoardView
        from qt_app.ui_blocks import SegSwitch  # noqa: F401  (Stil-Verwandtschaft)
        self.win = win
        self.setWidgetResizable(True)
        self.setFrameShape(QtWidgets.QFrame.NoFrame)
        inner = QtWidgets.QWidget()
        self.setWidget(inner)
        root = QtWidgets.QVBoxLayout(inner)
        root.setContentsMargins(44, 30, 44, 36)
        root.setSpacing(6)
        root.addWidget(_back_link(win, t("Zurück zu den Befunden", "Back to the findings"), self._back),
                       0, QtCore.Qt.AlignLeft)
        head = QtWidgets.QHBoxLayout()
        left = QtWidgets.QVBoxLayout()
        left.addWidget(win._lbl("name", t("Neue Fassung", "New version")))
        sub = win._lbl("hint", t("Aus den bestätigten Änderungen entsteht eine neue PGN-Datei. Deine bisherige Datei "
                                 "bleibt, wie sie ist.",
                                 "The confirmed changes produce a new PGN file. Your existing file stays as it is."))
        sub.setWordWrap(True)
        left.addWidget(sub)
        head.addLayout(left, 1)
        self.build_btn = QtWidgets.QPushButton("")
        self.build_btn.setObjectName("primary")
        self.build_btn.clicked.connect(self._build)
        head.addWidget(self.build_btn, 0, QtCore.Qt.AlignTop)
        root.addLayout(head)
        root.addSpacing(12)
        body = QtWidgets.QHBoxLayout()
        body.setSpacing(36)
        self.list = QtWidgets.QListWidget()
        self.list.setObjectName("plainlist")
        self.list.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
        self.list.currentItemChanged.connect(lambda cur, _p: self._show(cur))
        body.addWidget(self.list, 3)
        right = QtWidgets.QVBoxLayout()
        self.board = BoardView(square_size=40, margin=0)
        self.board.setFixedSize(8 * 40, 8 * 40)
        self.board.set_preferred_square(40)
        self.panel = BoardPanel(self.board, win.eval_service)
        right.addWidget(self.panel, 0, QtCore.Qt.AlignTop)
        self.moves = win._lbl("hint", "")
        self.moves.setWordWrap(True)
        right.addWidget(self.moves)
        legend = win._lbl("hint", t("Orangefarbener Pfeil: bisheriger Zug. Blauer Pfeil: neuer Zug.",
                                    "Orange arrow: current move. Blue arrow: new move."))
        legend.setWordWrap(True)
        right.addWidget(legend)
        right.addStretch(1)
        side = QtWidgets.QWidget()
        side.setLayout(right)
        side.setFixedWidth(8 * 40 + 80)
        body.addWidget(side, 0)
        root.addLayout(body)
        self.summary = win._lbl("rowname", "")
        root.addWidget(self.summary)
        self.result = QtWidgets.QPlainTextEdit()
        self.result.setReadOnly(True)
        self.result.setVisible(False)
        self.result.setMinimumHeight(140)
        root.addWidget(self.result)
        root.addStretch(1)

    def _back(self) -> None:
        self.win.stack.setCurrentIndex(14)

    def _props(self) -> list:
        st = getattr(self.win.theory_page, "rev_state", None)
        return list(st.proposals) if st is not None else []

    def refresh(self, keep: str | None = None) -> None:
        from opening_trainer import revision_changes as rc
        win = self.win
        theme = __import__("qt_app.main_window", fromlist=["UI_THEMES"]).UI_THEMES[win._ui_theme]
        de = i18n_de()
        self.list.blockSignals(True)
        self.list.clear()
        for p in self._props():
            it = QtWidgets.QListWidgetItem()
            it.setData(QtCore.Qt.UserRole, p["id"])
            row = self._row(p, rc, de, theme)
            it.setSizeHint(row.sizeHint())
            self.list.addItem(it)
            self.list.setItemWidget(it, row)
        self.list.blockSignals(False)
        self.list.setFixedHeight(sum(self.list.sizeHintForRow(i) for i in range(self.list.count())) + 6)
        props = self._props()
        conf = sum(1 for p in props if p["status"] == rc.CONFIRMED)
        rej = sum(1 for p in props if p["status"] == rc.REJECTED)
        self.summary.setText(t(f"{conf} bestätigt, {len(props) - conf - rej} offen, {rej} abgelehnt",
                               f"{conf} confirmed, {len(props) - conf - rej} open, {rej} rejected"))
        self.build_btn.setText(t(f"Fassung mit {conf} Änderungen erzeugen" if conf != 1
                                 else "Fassung mit 1 Änderung erzeugen",
                                 f"Create version with {conf} changes" if conf != 1 else "Create version with 1 change"))
        self.build_btn.setEnabled(conf > 0)
        if self.list.count():
            row = next((i for i in range(self.list.count()) if self.list.item(i).data(QtCore.Qt.UserRole) == keep), 0)
            self.list.setCurrentRow(row)
            self._show(self.list.item(row))
        else:
            self.moves.setText(t("Noch keine Änderungsvorschläge. Lege sie bei den Befunden an.",
                                 "No change proposals yet. Create them from the findings."))

    def _row(self, p: dict, rc, de: bool, theme: dict) -> QtWidgets.QWidget:
        import html
        w = QtWidgets.QWidget()
        h = QtWidgets.QHBoxLayout(w)
        h.setContentsMargins(12, 12, 12, 12)
        box = QtWidgets.QVBoxLayout()
        box.setSpacing(2)
        head = QtWidgets.QLabel(rc.describe(p, de))
        head.setTextFormat(QtCore.Qt.PlainText)
        head.setObjectName("duename")
        head.setWordWrap(True)
        head.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Preferred)
        sub = win_lbl = QtWidgets.QLabel(str(p.get("chapter", "")))
        sub.setTextFormat(QtCore.Qt.PlainText)
        sub.setObjectName("rowsub")
        sub.setWordWrap(True)
        sub.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Preferred)
        box.addWidget(head)
        box.addWidget(win_lbl)
        h.addLayout(box, 1)
        seg = QtWidgets.QFrame()
        seg.setObjectName("segwrap")
        sl = QtWidgets.QHBoxLayout(seg)
        sl.setContentsMargins(4, 4, 4, 4)
        sl.setSpacing(2)
        for status, label_done, label_todo in ((rc.CONFIRMED, t("Bestätigt", "Confirmed"), t("Bestätigen", "Confirm")),
                                               (rc.REJECTED, t("Abgelehnt", "Rejected"), t("Ablehnen", "Reject"))):
            on = p["status"] == status
            b = QtWidgets.QPushButton(label_done if on else label_todo)
            b.setObjectName("seg2")
            b.setFixedWidth(126)
            b.setCheckable(True)
            b.setChecked(on)
            b.clicked.connect(lambda _=False, pid=p["id"], s=status: self._decide(pid, s))
            sl.addWidget(b)
        h.addWidget(seg)
        return w

    def _decide(self, pid: str, status: str) -> None:
        from opening_trainer import revision_changes as rc
        win = self.win
        page = win.theory_page
        p = next((x for x in page.rev_state.proposals if x["id"] == pid), None)
        if p is None:
            return
        if p["status"] == status:           # zweiter Klick nimmt die Entscheidung zurück
            rc.decide(p, rc.PROPOSED, "")
        else:
            rc.decide(p, status, "")
        fid = p.get("finding_id")
        if fid:                             # Befund-Status folgt den Vorschlägen: bestätigt, solange einer bestätigt ist
            any_conf = any(x["status"] == rc.CONFIRMED for x in page.rev_state.proposals if x.get("finding_id") == fid)
            page.rev_state.set_status(fid, "aenderung_bestaetigt" if any_conf else "aenderung_vorgeschlagen", "")
        page.save_rev_state()
        self.refresh(keep=pid)

    def _show(self, item) -> None:
        from opening_trainer import revision_changes as rc
        if item is None:
            return
        p = next((x for x in self._props() if x["id"] == item.data(QtCore.Qt.UserRole)), None)
        if p is None:
            return
        board = chess.Board()
        san = []
        try:
            for u in p.get("path_uci", []):
                mv = chess.Move.from_uci(u)
                san.append(("" if board.turn == chess.BLACK else f"{board.fullmove_number}.") + board.san(mv)
                           if san or board.turn == chess.WHITE else f"{board.fullmove_number}…{board.san(mv)}")
                board.push(mv)
        except (ValueError, AssertionError):
            pass
        self.board.set_board(board)
        arrows = []
        prm = p.get("params", {})
        theme = __import__("qt_app.main_window", fromlist=["UI_THEMES"]).UI_THEMES[self.win._ui_theme]
        for key, color in (("old_uci", theme["warn"]), ("new_uci", theme["accent"])):
            u = prm.get(key)
            if u:
                try:
                    m = chess.Move.from_uci(u)
                    arrows.append((m.from_square, m.to_square, QtGui.QColor(color)))
                except ValueError:
                    pass
        self.board.set_arrows(arrows)
        self.moves.setText(" ".join(san))

    def _build(self) -> None:
        text = self.win.theory_page.build_new_version()
        if text:
            self.result.setPlainText(text)
            self.result.setVisible(True)
        self.refresh()


def i18n_de() -> bool:
    from qt_app import i18n
    return i18n.language() == "de"
