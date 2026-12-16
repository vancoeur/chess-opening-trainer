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
from qt_app import fonts
from qt_app.board_view import ARROW_BEST, ARROW_MINE, BoardView
from qt_app.i18n import t
from qt_app.ui_blocks import SegSwitch

BLUE, ORANGE = ARROW_BEST, ARROW_MINE


def _num(x: float) -> str:
    s = f"{x:.2f}"
    return s.replace(".", ",") if t("d", "e") == "d" else s


def _move_label(fen: str, san: str) -> str:
    b = chess.Board(fen)
    return f"{b.fullmove_number}.{san}" if b.turn == chess.WHITE else f"{b.fullmove_number}...{san}"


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
        self.fassung_btn = QtWidgets.QPushButton(t("Neue Fassung ansehen", "View new version"))
        self.fassung_btn.clicked.connect(lambda: self.page.win._open_new_version_page() if hasattr(self.page, 'win') else self.page.proposals_dialog())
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
        self.list = QtWidgets.QListWidget()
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
        right.setSpacing(10)
        self.eyebrow = QtWidgets.QLabel("")
        self.eyebrow.setObjectName("hint")
        right.addWidget(self.eyebrow)
        self.eyebrow_name = QtWidgets.QLabel("")
        self.eyebrow_name.setObjectName("steptitle")
        self.eyebrow_name.setWordWrap(True)
        right.addWidget(self.eyebrow_name)
        self.headline = QtWidgets.QLabel("")
        self.headline.setObjectName("drilltitle")
        self.headline.setWordWrap(True)
        right.addWidget(self.headline)
        self.explain = QtWidgets.QLabel("")
        self.explain.setObjectName("drillhint")
        self.explain.setWordWrap(True)
        right.addWidget(self.explain)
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
        right.addWidget(self.cont)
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
        return uniq

    def _is_open(self, r) -> bool:
        return self.page.rev_state.status(r.position_key) in rv.OPEN_STATUSES + ("zurueckgestellt",)

    def refresh(self) -> None:
        self.items = self._collect()
        n_conf = sum(1 for p in self.page.rev_state.proposals if p["status"] == rc.CONFIRMED)
        self.fassung_lbl.setText(t(f"Neue Fassung: {n_conf} Änderung{'' if n_conf == 1 else 'en'}\nDeine PGN-Dateien bleiben unverändert.",
                                   f"New version: {n_conf} change{'' if n_conf == 1 else 's'}\nYour PGN files stay unchanged."))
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
            if q and q not in f"{name} {sub}".lower():
                continue
            it = QtWidgets.QListWidgetItem()
            w = QtWidgets.QWidget()
            w.setAttribute(QtCore.Qt.WA_TranslucentBackground, True)
            h = QtWidgets.QHBoxLayout(w)
            h.setContentsMargins(14, 8, 14, 8)
            v = QtWidgets.QVBoxLayout()
            v.setSpacing(0)
            a = QtWidgets.QLabel(name)
            a.setObjectName("steptitle")
            a.setWordWrap(True)
            b = QtWidgets.QLabel(sub)
            b.setObjectName("hint")
            b.setWordWrap(True)
            v.addWidget(a)
            v.addWidget(b)
            h.addLayout(v, 1)
            val = QtWidgets.QLabel(_num((r.loss_cp or 0) / 100))
            val.setObjectName("steptitle")
            h.addWidget(val)
            for lab in (a, b, val):
                lab.setAttribute(QtCore.Qt.WA_TransparentForMouseEvents)
            it.setSizeHint(QtCore.QSize(10, max(64, w.sizeHint().height() + 14)))
            self.list.addItem(it)
            self.list.setItemWidget(it, w)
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
                  self.take_btn, self.keep_btn, self.later_btn, self.eyebrow, self.eyebrow_name):
            w.setVisible(has)
        self.empty.setVisible(not has)
        if not has:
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
        self.headline.setText(t(f"{best} ist stärker als dein {mine}", f"{best} is stronger than your {mine}"))
        depth = f" {t('Suchtiefe', 'Search depth')} {r.reached_depth}." if r.reached_depth else ""
        self.explain.setText(t(f"Stockfish bewertet {best} mit {self._ev(r.best_eval)}, {mine} mit "
                               f"{self._ev(r.move_eval)}.{depth}",
                               f"Stockfish rates {best} at {self._ev(r.best_eval)}, {mine} at "
                               f"{self._ev(r.move_eval)}.{depth}"))
        for card, cap, mv, ev in ((self.card_best, t("Vorschlag von Stockfish", "Stockfish suggestion"),
                                   best, r.best_eval),
                                  (self.card_mine, t("Dein Zug im Repertoire", "Your repertoire move"),
                                   mine, r.move_eval)):
            card[1].setText(cap)
            card[2].setText(mv)
            card[3].setText(self._ev(ev))
        pv = ()
        for c in (r.candidates or ()):
            if c.san == r.best_san:
                pv = c.pv_san
                break
        self.cont_title.setText(t(f"So könnte es nach {best} weitergehen", f"How it could go after {best}"))
        self.cont.setText("   ".join(pv[1:7]) if len(pv) > 1 else "—")
        self.path_lbl.setText(r.path or "")
        self.take_btn.setText(t(f"{best} übernehmen", f"Take {best}"))
        self.keep_btn.setText(t(f"{mine} behalten", f"Keep {mine}"))
        self.take_btn.setEnabled(self._is_open(r))
        self.keep_btn.setEnabled(self._is_open(r))

    @staticmethod
    def _ev(ev) -> str:
        from qt_app.theory_page import eval_text
        s = eval_text(ev)
        return s.replace(".", ",") if t("d", "e") == "d" else s

    # ---------- Entscheidungen ----------
    def take(self) -> None:
        r = self.cur
        if r is None:
            return
        pg = self.page
        pg.shown_obj = r
        try:
            p = pg.propose_change("replace_move", {"old_uci": r.move_uci, "new_uci": r.best_uci, "line_uci": [],
                                                   "keep_old": False},
                                  t("Übernommen aus »Befunde durchgehen«", "Taken from »Review findings«"))
        except rc.ChangeError as e:
            QtWidgets.QMessageBox.warning(self, t("Vorschlag", "Proposal"), str(e))
            return
        if p is None:
            return
        rc.decide(p, rc.CONFIRMED, "")
        pg.rev_state.set_status(r.position_key, "aenderung_bestaetigt", "")
        pg.save_rev_state()
        self.refresh()

    def keep(self) -> None:
        r = self.cur
        if r is None:
            return
        self.page.rev_state.set_status(r.position_key, "beibehalten", "")
        self.page.save_rev_state()
        self.refresh()
