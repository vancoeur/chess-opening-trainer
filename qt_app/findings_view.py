"""»Befunde durchgehen« im Stil des Entwurfs: Liste links, Brett mit Pfeilen, Entscheidung rechts.

Arbeitet auf den vorhandenen Befunden (eigene Züge, bei denen Stockfish einen besseren Zug sieht) und
den vorhandenen Vorschlägen/Status der Revision — es entsteht keine zweite Buchführung.
"""
from __future__ import annotations

import chess
from PySide6 import QtCore, QtGui, QtWidgets

from opening_trainer import revision as rv
from opening_trainer import revision_changes as rc
from opening_trainer import theory as th
from opening_trainer import theory_table as ttab
from qt_app import fonts
from qt_app.board_view import ARROW_BEST, ARROW_MINE, BoardView
from qt_app.i18n import t
from qt_app.ui_blocks import RowList, SegSwitch, WrapLabel
from opening_trainer.comments import is_instructional

BLUE, ORANGE = ARROW_BEST, ARROW_MINE


def _num(x: float) -> str:
    s = f"{x:.2f}"
    return s.replace(".", ",") if t("d", "e") == "d" else s


def _move_label(fen: str, san: str) -> str:
    b = chess.Board(fen)
    return f"{b.fullmove_number}.{san}" if b.turn == chess.WHITE else f"{b.fullmove_number}...{san}"


def _numbered_line(fen: str, sans, start: int, stop: int) -> str:
    """Ausschnitt einer Fortsetzung mit Zugnummern wie im Buch: »7.Nd1 c5 8.g4 Nc6«."""
    b = chess.Board(fen)
    ply = 2 * b.fullmove_number - (2 if b.turn == chess.WHITE else 1)
    out = []
    for k, san in enumerate(sans[start:stop], start):
        no, white = (ply + k) // 2 + 1, (ply + k) % 2 == 0
        out.append(f"{no}.{san}" if white else san if out else f"{no}…{san}")
    return " ".join(out)


class FindingsFlow(QtWidgets.QWidget):
    """Befunde durchgehen: nur eigene Züge mit besserem Engine-Vorschlag ab Priorität »hoch«."""

    def __init__(self, page) -> None:
        super().__init__()
        self.page = page
        self.items: list = []
        self.cur = None
        self._build()

    # ---------- Aufbau ----------
    def _build(self) -> None:
        root = QtWidgets.QVBoxLayout(self)
        root.setContentsMargins(44, 30, 44, 24)
        root.setSpacing(14)
        top = QtWidgets.QHBoxLayout()
        col = QtWidgets.QVBoxLayout()
        col.setSpacing(2)
        back = QtWidgets.QPushButton(t("Zurück zur Theorieanalyse", "Back to theory analysis"))
        back.setObjectName("linkbtn")
        back.setCursor(QtCore.Qt.PointingHandCursor)
        back.setStyleSheet("padding-left: 0px;")
        back.clicked.connect(lambda: self.page.tabs.setCurrentIndex(0))
        col.addWidget(back, 0, QtCore.Qt.AlignLeft)
        title = QtWidgets.QLabel(t("Befunde durchgehen", "Review findings"))
        title.setObjectName("name")
        col.addWidget(title)
        top.addLayout(col, 1)
        self.fassung_lbl = QtWidgets.QLabel("")
        self.fassung_lbl.setObjectName("hint")
        self.fassung_lbl.setAlignment(QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter)
        top.addWidget(self.fassung_lbl)
        self.fassung_btn = QtWidgets.QPushButton("")
        self.fassung_btn.clicked.connect(self._open_proposals)
        top.addWidget(self.fassung_btn)
        root.addLayout(top)

        body = QtWidgets.QHBoxLayout()
        body.setSpacing(28)
        root.addLayout(body, 1)
        # links: Liste
        left = QtWidgets.QVBoxLayout()
        left.setSpacing(10)
        self.seg = SegSwitch([t("Offen", "Open"), t("Entschieden", "Decided")])
        self.seg.currentChanged.connect(lambda _i: self.refill())
        left.addWidget(self.seg)
        self.search = QtWidgets.QLineEdit()
        self.search.setPlaceholderText(t("Eröffnung oder Zug suchen", "Search opening or move"))
        self.search.textChanged.connect(lambda _s: self.refill())
        left.addWidget(self.search)
        self.list = RowList()
        self.list.setObjectName("findlist")
        self.list.setVerticalScrollMode(QtWidgets.QAbstractItemView.ScrollPerPixel)
        self.list.currentRowChanged.connect(self._on_row)
        left.addWidget(self.list, 1)
        note = QtWidgets.QLabel(t("Die Zahl rechts zeigt, um wie viele Bauern der Vorschlag besser ist.",
                                  "The number on the right shows how many pawns better the suggestion is."))
        note.setObjectName("hint")
        note.setWordWrap(True)
        left.addWidget(note)
        lw = QtWidgets.QWidget()
        lw.setLayout(left)
        lw.setMinimumWidth(280)
        lw.setMaximumWidth(380)
        body.addWidget(lw, 3)
        # Mitte: Brett
        mid = QtWidgets.QVBoxLayout()
        self.board = BoardView(square_size=40, margin=20)
        self.board.set_rounded(True)
        self.board.set_preferred_square(66)
        mid.addWidget(self.board, 0, QtCore.Qt.AlignTop | QtCore.Qt.AlignHCenter)
        nav = QtWidgets.QHBoxLayout()
        prev_b = QtWidgets.QPushButton("‹")
        next_b = QtWidgets.QPushButton("›")
        for b in (prev_b, next_b):
            b.setFixedWidth(52)
        prev_b.clicked.connect(lambda: self._step(-1))
        next_b.clicked.connect(lambda: self._step(1))
        legend = QtWidgets.QLabel(t("Blau: Vorschlag, Orange: dein Zug", "Blue: suggestion, orange: your move"))
        legend.setObjectName("hint")
        nav.addWidget(prev_b)
        nav.addWidget(next_b)
        nav.addWidget(legend, 1)
        mid.addLayout(nav)
        self.path_lbl = QtWidgets.QLabel("")
        self.path_lbl.setObjectName("hint")
        self.path_lbl.setWordWrap(True)
        mid.addWidget(self.path_lbl)
        mid.addStretch(1)
        mw = QtWidgets.QWidget()
        mw.setLayout(mid)
        mw.setMinimumWidth(300)
        body.addWidget(mw, 4)
        # rechts: Entscheidung
        right = QtWidgets.QVBoxLayout()
        right.setSpacing(7)
        self.eyebrow = QtWidgets.QLabel("")
        self.eyebrow.setObjectName("hint")
        right.addWidget(self.eyebrow)
        self.eyebrow_name = QtWidgets.QLabel("")
        self.eyebrow_name.setObjectName("steptitle")
        self.eyebrow_name.setWordWrap(True)
        right.addWidget(self.eyebrow_name)
        self.headline = WrapLabel()
        self.headline.setObjectName("drilltitle")
        self.headline.setWordWrap(True)
        self.headline.setSizePolicy(QtWidgets.QSizePolicy.Preferred, QtWidgets.QSizePolicy.Minimum)
        right.addWidget(self.headline)
        self.explain = WrapLabel()
        self.explain.setObjectName("drillhint")
        self.explain.setWordWrap(True)
        self.explain.setSizePolicy(QtWidgets.QSizePolicy.Preferred, QtWidgets.QSizePolicy.Minimum)
        right.addWidget(self.explain)
        self.warn_lbl = WrapLabel()
        self.warn_lbl.setObjectName("propwarn")
        self.warn_lbl.setWordWrap(True)
        self.warn_lbl.setVisible(False)
        right.addWidget(self.warn_lbl)
        self.card_best = self._card(BLUE)
        self.card_mine = self._card(ORANGE)
        right.addWidget(self.card_best[0])
        right.addWidget(self.card_mine[0])
        self.cont_title = QtWidgets.QLabel("")
        self.cont_title.setObjectName("zugtitle")
        right.addWidget(self.cont_title)
        self.cont = QtWidgets.QLabel("")
        self.cont.setObjectName("drillhint")
        self.cont.setWordWrap(True)
        self.cont.setSizePolicy(QtWidgets.QSizePolicy.Preferred, QtWidgets.QSizePolicy.Minimum)
        right.addWidget(self.cont)
        self.cmp_title = QtWidgets.QLabel(t("Vergleich über 10 Züge", "Comparison over 10 moves"))
        self.cmp_title.setObjectName("zugtitle")
        self.cmp_title.setWordWrap(True)
        right.addWidget(self.cmp_title)
        self.cmp = WrapLabel()
        self.cmp.setObjectName("drillhint")
        self.cmp.setWordWrap(True)
        self.cmp.setSizePolicy(QtWidgets.QSizePolicy.Preferred, QtWidgets.QSizePolicy.Minimum)
        right.addWidget(self.cmp)
        right.addStretch(1)
        self.take_btn = QtWidgets.QPushButton("")
        self.take_btn.setObjectName("primary")
        self.take_btn.clicked.connect(self.take)
        self.keep_btn = QtWidgets.QPushButton("")
        self.keep_btn.clicked.connect(self.keep)
        self.later_btn = QtWidgets.QPushButton(t("Später entscheiden", "Decide later"))
        self.later_btn.setObjectName("linkbtn")
        self.later_btn.setCursor(QtCore.Qt.PointingHandCursor)
        self.later_btn.clicked.connect(lambda: self._step(1))
        for b in (self.take_btn, self.keep_btn):
            right.addWidget(b)
        right.addWidget(self.later_btn, 0, QtCore.Qt.AlignHCenter)
        self.saved_lbl = QtWidgets.QLabel("")
        self.saved_lbl.setObjectName("hint")
        self.saved_lbl.setWordWrap(True)
        self.saved_lbl.setSizePolicy(QtWidgets.QSizePolicy.Preferred, QtWidgets.QSizePolicy.Minimum)
        right.addWidget(self.saved_lbl)
        rw = QtWidgets.QWidget()
        rw.setLayout(right)
        body.addWidget(rw, 4)
        self.empty = QtWidgets.QLabel("")
        self.empty.setObjectName("hint")
        self.empty.setWordWrap(True)
        right.insertWidget(0, self.empty)

    def _card(self, color: QtGui.QColor):
        box = QtWidgets.QFrame()
        box.setObjectName("evalcard")
        h = QtWidgets.QHBoxLayout(box)
        h.setContentsMargins(14, 10, 16, 10)
        bar = QtWidgets.QFrame()
        bar.setFixedSize(6, 40)
        bar.setStyleSheet(f"background:{color.name()}; border-radius:3px;")
        h.addWidget(bar)
        v = QtWidgets.QVBoxLayout()
        v.setSpacing(0)
        cap = QtWidgets.QLabel("")
        cap.setObjectName("hint")
        mv = QtWidgets.QLabel("")
        mv.setObjectName("steptitle")
        v.addWidget(cap)
        v.addWidget(mv)
        h.addLayout(v, 1)
        val = QtWidgets.QLabel("")
        val.setObjectName("steptitle")
        h.addWidget(val)
        return box, cap, mv, val

    # ---------- Daten ----------
    def _collect(self) -> list:
        pg = self.page
        rep = pg.report
        out = []
        if rep is None:
            return out
        for r in rep.own:
            if not r.best_uci or r.best_uci == r.move_uci or r.loss_cp is None:
                continue
            if th.PRIO_RANK.get(r.priority, 0) < th.PRIO_RANK[th.PRIO_CHECK] or not r.position_key:
                continue
            out.append(r)
        out.sort(key=lambda r: -(r.loss_cp or 0))
        seen, uniq = set(), []
        for r in out:                                   # eine Stellung nur einmal
            if r.position_key not in seen:
                seen.add(r.position_key)
                uniq.append(r)
        # Lehrmaterial ans Ende: oben steht immer ein Befund, den du auch speichern kannst
        uniq.sort(key=self._teaching)
        return uniq

    def _occurrences(self, r) -> list:
        """Fundstellen der Stellung außerhalb von Lehrmaterial, jede nur einmal."""
        pos = next((p for p in self.page.report.positions if p["position_key"] == r.position_key), None)
        out = []
        for o in (pos or {}).get("occurrences", ()):
            if not is_instructional(o["chapter"] or "") and \
                    not any(o["chapter"] == x["chapter"] and o["path"] == x["path"] for x in out):
                out.append(o)
        return out

    def _same_proposal(self, occs) -> bool:
        """Gleiche Zugfolge in derselben Datei: jede Wahl ergäbe denselben Vorschlag — nicht fragen.
        (In welches Kapitel aufgenommen wird, fragt erst »Aufnehmen«.)"""
        if len({tuple(o["history_uci"]) for o in occs}) != 1:
            return False
        files = self.page._files_of(occs)
        return all(len(f) == 1 for f in files) and len(set().union(*files)) == 1

    def _teaching(self, r) -> bool:
        """Steht die Stellung NUR in Lehrmaterial (Musterpartien, Pläne)?"""
        return is_instructional(r.chapter or "") and not self._occurrences(r)

    def _is_open(self, r) -> bool:
        return self.page.rev_state.status(r.position_key) in rv.OPEN_STATUSES + ("zurueckgestellt",)

    def refresh(self) -> None:
        self.items = self._collect()
        n_open = self._center().counts() if self._center() is not None else 0
        self.fassung_lbl.setText(t("Deine PGN-Dateien werden\nhier nie geändert.",
                                   "Your PGN files are\nnever changed here."))
        self.fassung_btn.setText(t(f"Offene Vorschläge ({n_open})", f"Open proposals ({n_open})"))
        self.refill()

    def refill(self) -> None:
        want_open = self.seg.currentIndex() == 0
        n_open = sum(1 for r in self.items if self._is_open(r))
        self.seg.setLabel(0, t(f"Offen {n_open}", f"Open {n_open}"))
        self.seg.setLabel(1, t(f"Entschieden {len(self.items) - n_open}", f"Decided {len(self.items) - n_open}"))
        q = self.search.text().strip().lower()
        keep_key = self.cur.position_key if self.cur is not None else None
        self.list.blockSignals(True)
        self.list.clear()
        self._rows = []
        for r in self.items:
            if self._is_open(r) != want_open:
                continue
            name = self.page._ch(r.chapter, r)
            mine = _move_label(r.fen, r.move_san)
            best = _move_label(r.fen, r.best_san or "")
            sub = t(f"{mine}, besser {best}", f"{mine}, better {best}")
            if self._teaching(r):
                sub += t(" · nur Lehrmaterial", " · study material only")
            if q and q not in f"{name} {sub}".lower():
                continue
            self.list.add_row(name, [sub], _num((r.loss_cp or 0) / 100))
            self._rows.append(r)
        self.list.blockSignals(False)
        if self._rows:
            idx = next((i for i, r in enumerate(self._rows) if r.position_key == keep_key), 0)
            self.list.setCurrentRow(idx)
            self._show(self._rows[idx])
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
    def _show(self, r) -> None:
        self.cur = r
        has = r is not None
        for w in (self.headline, self.explain, self.card_best[0], self.card_mine[0], self.cont_title, self.cont,
                  self.take_btn, self.keep_btn, self.later_btn, self.eyebrow, self.eyebrow_name,
                  self.cmp_title, self.cmp):
            w.setVisible(has)
        self.empty.setVisible(not has)
        if not has:
            self.warn_lbl.setVisible(False)
            self.empty.setText(t("Keine eigenen Züge, die Stockfish besser findet.\n"
                                 "Fehlende Gegnerzüge und Variantenenden stehen in der Tabelle (»Alle Befunde als Tabelle«).",
                                 "No own moves that Stockfish finds better.\n"
                                 "Missing opponent moves and variation ends are in the table (»All findings as a table«).")
                               if self.page.report is not None else
                               t("Erst die Analyse starten (Theorieanalyse, Schritt 1).",
                                 "Start the analysis first (theory analysis, step 1)."))
            self.board.set_arrows([])
            return
        b = chess.Board(r.fen)
        mv_mine = chess.Move.from_uci(r.move_uci)
        mv_best = chess.Move.from_uci(r.best_uci)
        self.board.set_flipped(self.page.color.currentData() == chess.BLACK)
        self.board.set_board(b)
        self.board.set_arrows([(mv_best.from_square, mv_best.to_square, BLUE),
                               (mv_mine.from_square, mv_mine.to_square, ORANGE)])
        mine = _move_label(r.fen, r.move_san)
        best = _move_label(r.fen, r.best_san or "")
        side = t("Weiß", "White") if b.turn == chess.WHITE else t("Schwarz", "Black")
        self.eyebrow.setText(t(f"{side} am Zug", f"{side} to move"))
        self.eyebrow_name.setText(self.page._ch(r.chapter, r))
        self.headline.setText(t(f"{best} könnte besser sein als dein {mine}",
                                f"{best} might be better than your {mine}"))
        from qt_app.proposals_ui import sign_note
        depth = f" {t('Suchtiefe', 'Search depth')} {r.reached_depth}." if r.reached_depth else ""
        self.explain.setText(t(f"{sign_note(b.turn == chess.WHITE)}{depth} Nur EIN Zug, "
                               "ohne Folgezüge.",
                               f"{sign_note(b.turn == chess.WHITE)}{depth} Just ONE move, "
                               "without what follows."))
        games = self._master_games(r)
        few = games.get(r.best_uci, 0) if games is not None else None
        self.warn_lbl.setVisible(few is not None and few < 20)
        if few is not None and few < 20:
            self.warn_lbl.setText(t(
                f"⚠ {best} ist kaum erprobt (Meisterpartien: {few}).", f"⚠ {best} is hardly tested (master games: {few})."))
        for card, cap, mv, ev, uci in ((self.card_best, t("Vorschlag", "Proposal"), best, r.best_eval, r.best_uci),
                                       (self.card_mine, t("Dein Zug", "Your move"), mine, r.move_eval, r.move_uci)):
            n = games.get(uci) if games is not None else None
            if n is not None:
                cap += t(f" · {n} Meisterpartien", f" · {n} master games")
            card[1].setText(cap)
            card[2].setText(mv)
            card[3].setText(self._ev(ev))
        pv = ()
        for c in (r.candidates or ()):
            if c.san == r.best_san:
                pv = c.pv_san
                break
        self.cont_title.setText(t(f"So könnte es nach {best} weitergehen", f"How it could go after {best}"))
        self.cont.setText(_numbered_line(r.fen, pv, 1, 7) if len(pv) > 1 else "—")
        self.path_lbl.setText(ttab.book_path(r.path or ""))
        self.take_btn.setText(t("Als Vorschlag speichern", "Save as proposal"))
        self.keep_btn.setText(t(f"{mine} behalten (Befund schließen)", f"Keep {mine} (close finding)"))
        saved = None if self._is_open(r) else self._existing(r)
        if saved is not None:                         # schon gespeichert: der Knopf führt dorthin
            self.take_btn.setText(t("Gespeicherten Vorschlag ansehen", "View saved proposal"))
        self.take_btn.setEnabled(saved is not None or (self._is_open(r) and not self._teaching(r)))
        self.keep_btn.setEnabled(self._is_open(r))
        self.saved_lbl.setText("")
        self._fill_compare(r, best, mine)

    @staticmethod
    def _ev(ev, color=chess.WHITE) -> str:
        """Bewertung aus Sicht von ``color`` (+ = gut für diese Seite)."""
        if ev is None:
            return "—"
        if ev.is_mate:
            m = ev.mate_for(color)
            return t("Matt", "mate") if m == 0 else (f"#{m}" if m > 0 else f"#-{-m}")
        s = f"{ev.cp_for(color) / 100:+.2f}"
        return s.replace(".", ",").replace("-", "−") if t("d", "e") == "d" else s

    def _center(self):
        return getattr(getattr(self.page, "win", None), "proposal_center", None)

    def _open_proposals(self) -> None:
        win = getattr(self.page, "win", None)
        if win is not None and hasattr(win, "_open_proposals_page"):
            win._open_proposals_page()

    def _master_games(self, r):
        """{zug: Meisterpartien} aus der Datenbank-Abfrage der Theorieanalyse (falls vorhanden)."""
        db = getattr(self.page.report, "database", None)
        res = db.results.get(r.position_key) if db is not None else None
        if res is None or getattr(res, "status", "") != "ok":
            return None
        return {m.uci: m.total for m in res.moves}

    def _existing(self, r):
        c = self._center()
        if c is None:
            return None
        epd = chess.Board(r.fen).epd()
        return next((x for x in c.store.items if x["epd"] == epd and x["old_uci"] == r.move_uci
                     and x["new_uci"] == r.best_uci), None)

    def _fill_compare(self, r, best, mine) -> None:
        from qt_app.proposals_ui import fmt_cp
        from opening_trainer import proposals as pr
        x = self._existing(r)
        an = (x or {}).get("analysis") or {}
        if x is not None and an.get("state") == pr.AN_DONE:
            st = an.get("strands") or {}
            n, o = st.get("new") or {}, st.get("old") or {}
            self.cmp.setText(t(f"{best}: Ende {fmt_cp(x, n.get('main_cp'))}, ungünstigster Fall {fmt_cp(x, n.get('worst_cp'))}\n"
                               f"{mine} (bisher): Ende {fmt_cp(x, o.get('main_cp'))}, ungünstigster Fall "
                               f"{fmt_cp(x, o.get('worst_cp'))}",
                               f"{best}: end {fmt_cp(x, n.get('main_cp'))}, worst case {fmt_cp(x, n.get('worst_cp'))}\n"
                               f"{mine} (current): end {fmt_cp(x, o.get('main_cp'))}, worst case "
                               f"{fmt_cp(x, o.get('worst_cp'))}"))
        elif x is not None:
            self.cmp.setText(t("Gespeichert — der Vergleich wird im Hintergrund gerechnet.",
                               "Saved — the comparison is running in the background."))
        elif self._teaching(r):
            self.cmp.setText(t("Nur Lehrmaterial (Musterpartie oder Plan) — dort gibt es keine Vorschläge.",
                               "Study material only (model game or plan) — no proposals there."))
        elif not self._is_open(r):
            self.cmp.setText(t("Dieser Befund ist schon entschieden.", "This finding is already decided."))
        else:
            self.cmp.setText(t("Nach dem Speichern: beide Wege 10 Züge weit (2–3 Min., im Hintergrund).",
                               "After saving: both ways 10 moves deep (2–3 min, in the background)."))

    # ---------- Entscheidungen ----------
    def take(self) -> None:
        r = self.cur
        if r is None:
            return
        pg = self.page
        pg.shown_obj = r
        center = self._center()
        if center is None:
            return
        saved = None if self._is_open(r) else self._existing(r)
        if saved is not None:
            pg.win._open_proposals_page(saved["id"])
            return
        from opening_trainer import proposals as pr
        try:
            occs = self._occurrences(r)
            if not occs:
                raise pr.ProposalError(t("Diese Stellung steht nur in Lehrmaterial — dort gibt es keine Vorschläge.",
                                         "This position is only in study material — no proposals there."))
            occ = occs[0] if len(occs) == 1 or self._same_proposal(occs) else pg._choose_occurrence(occs, r)
            if occ is None:
                return
            _p, fname, _i, _fp = pg._source_and_chapter(occ["chapter"], occ["history_uci"])
            if pr.board_after(occ["history_uci"]).epd() != chess.Board(r.fen).epd():
                raise pr.ProposalError(t("Dieses Kapitel beginnt nicht mit der Grundstellung — dafür gibt es "
                                         "noch keine Vorschläge.",
                                         "This chapter does not start from the initial position — no proposals "
                                         "for it yet."))
            color = "white" if chess.Board(r.fen).turn == chess.WHITE else "black"
            item, _new = center.add(fname, color, list(occ["history_uci"]), r.move_uci, r.best_uci,
                                    reason=t("aus »Befunde durchgehen«", "from »Review findings«"),
                                    finding_id=r.position_key, source="stockfish")
        except (rc.ChangeError, pr.ProposalError, StopIteration, ValueError) as e:
            QtWidgets.QMessageBox.warning(self, t("Vorschlag", "Proposal"), str(e))
            return
        pg.rev_state.set_status(r.position_key, "vorschlag_gespeichert", "")
        pg.save_rev_state()
        self.refresh()
        self.saved_lbl.setText(t(f"✓ {item['new_label']} gespeichert, Datei unverändert.",
                                 f"✓ {item['new_label']} saved, file unchanged."))

    def keep(self) -> None:
        r = self.cur
        if r is None:
            return
        self.page.rev_state.set_status(r.position_key, "beibehalten", "")
        self.page.save_rev_state()
        self.refresh()
