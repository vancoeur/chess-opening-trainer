"""»Befunde durchgehen« im Stil des Entwurfs: Liste links, Brett mit Pfeilen, Entscheidung rechts.

Arbeitet auf den vorhandenen Befunden (eigene Züge, bei denen Stockfish einen besseren Zug sieht) und
den vorhandenen Vorschlägen/Status der Revision — es entsteht keine zweite Buchführung.
"""
from __future__ import annotations

from types import SimpleNamespace

import chess
from PySide6 import QtCore, QtGui, QtWidgets

from opening_trainer import engine_eval as ee
from opening_trainer import finding_check as fc
from opening_trainer import revision as rv
from opening_trainer import revision_changes as rc
from opening_trainer import theory as th
from opening_trainer import theory_table as ttab
from qt_app import fonts
from qt_app.board_view import ARROW_BEST, ARROW_MINE, BoardView
from qt_app.i18n import t
from qt_app.ui_blocks import RowList, SegSwitch, WrapLabel
from opening_trainer.comments import is_instructional
from opening_trainer.opening_id import eco_title

STILL_GOOD = 60        # ab so viel Vorteil für dich ist dein Zug kein »Fehler«, nur nicht der stärkste
BLUE, ORANGE = ARROW_BEST, ARROW_MINE
MATE_CP = 10000


def _num(x: float) -> str:
    s = f"{x:.2f}"
    return s.replace(".", ",") if t("d", "e") == "d" else s


def _move_label(fen: str, san: str) -> str:
    b = chess.Board(fen)
    return f"{b.fullmove_number}.{san}" if b.turn == chess.WHITE else f"{b.fullmove_number}...{san}"


def _numbered_line(fen: str, sans, start: int, stop: int) -> str:
    """Ausschnitt einer Fortsetzung mit Zugnummern wie im Buch: »7.Nd1 c5 8.g4 Nc6«."""
    return " ".join(_numbered(fen, sans, start, stop))


def _numbered(fen: str, sans, start: int = 0, stop: int | None = None) -> list[str]:
    b = chess.Board(fen)
    ply = 2 * b.fullmove_number - (2 if b.turn == chess.WHITE else 1)
    out = []
    for k, san in enumerate(sans[start:stop], start):
        no, white = (ply + k) // 2 + 1, (ply + k) % 2 == 0
        out.append(f"{no}.{san}" if white else san if out else f"{no}…{san}")
    return out


def _fid(r) -> str:
    return f"{r.position_key}|{r.move_uci}"


class FindingsFlow(QtWidgets.QWidget):
    """Befunde durchgehen. Als Vorschlag erscheint ein Zug erst, wenn er alle Prüfstufen bestanden hat
    (``finding_check``); alles andere steht getrennt unter »Zur Info«."""

    def __init__(self, page) -> None:
        super().__init__()
        self.page = page
        self.items: list = []
        self.cur = None
        self._wired = False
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
        body.setSpacing(16)
        root.addLayout(body, 1)
        # links: Liste
        left = QtWidgets.QVBoxLayout()
        left.setSpacing(10)
        self.seg = SegSwitch(["", "", ""])
        self.seg.setStyleSheet("QPushButton#seg2 { padding: 8px 2px; }")      # drei Felder samt Anzahl müssen passen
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
        self.progress_lbl = WrapLabel()
        self.progress_lbl.setObjectName("hint")
        left.addWidget(self.progress_lbl)
        lw = QtWidgets.QWidget()
        lw.setLayout(left)
        lw.setMinimumWidth(316)
        lw.setMaximumWidth(420)
        body.addWidget(lw, 3)
        # Mitte: Brett
        mid = QtWidgets.QVBoxLayout()
        self.board = BoardView(square_size=40, margin=20)
        self.board.set_rounded(True)
        self.board.set_preferred_square(66)
        mid.addWidget(self.board, 0, QtCore.Qt.AlignTop | QtCore.Qt.AlignHCenter)
        nav = QtWidgets.QHBoxLayout()
        self.back_btn = prev_b = QtWidgets.QPushButton("‹")
        self.fwd_btn = next_b = QtWidgets.QPushButton("›")
        for b in (prev_b, next_b):
            b.setFixedWidth(52)
        prev_b.clicked.connect(lambda: self._play(self._at - 1))
        next_b.clicked.connect(lambda: self._play(self._at + 1))
        self._line, self._at = [], 0        # Fortsetzung nach dem anderen Zug, gezeigter Halbzug (0 = Stellung)
        legend = QtWidgets.QLabel(t("Blau: anderer Zug, Orange: deiner", "Blue: other move, orange: yours"))
        legend.setObjectName("hint")
        legend.setWordWrap(True)
        nav.addWidget(prev_b)
        nav.addWidget(next_b)
        nav.addWidget(legend, 1)
        mid.addLayout(nav)
        self.path_lbl = QtWidgets.QLabel("")
        self.path_lbl.setObjectName("hint")
        self.path_lbl.setWordWrap(True)
        mid.addWidget(self.path_lbl)
        mid.addSpacing(8)
        self.cont_title = QtWidgets.QLabel("")
        self.cont_title.setObjectName("zugtitle")
        self.cont_title.setWordWrap(True)
        mid.addWidget(self.cont_title)
        self.cont = WrapLabel()
        self.cont.setObjectName("drillhint")
        self.cont.setTextFormat(QtCore.Qt.RichText)
        self.cont.linkActivated.connect(lambda k: self._play(int(k)))
        mid.addWidget(self.cont)
        mid.addStretch(1)
        mw = QtWidgets.QWidget()
        mw.setLayout(mid)
        mw.setMinimumWidth(300)
        body.addWidget(mw, 4)
        # rechts: Entscheidung
        right = QtWidgets.QVBoxLayout()
        right.setSpacing(7)
        self.eyebrow = WrapLabel()
        self.eyebrow.setObjectName("hint")
        right.addWidget(self.eyebrow)
        self.eyebrow_name = QtWidgets.QLabel("")
        self.eyebrow_name.setObjectName("steptitle")
        self.eyebrow_name.setWordWrap(True)
        right.addWidget(self.eyebrow_name)
        self.headline = WrapLabel()
        self.headline.setObjectName("drilltitle")
        self.headline.setStyleSheet("font-size: 25px;")      # sonst passt die Seite nicht auf das MacBook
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
        self.cmp_title = QtWidgets.QLabel("")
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
        self.later_btn.setStyleSheet("padding-left: 2px; padding-right: 2px;")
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
        h.setContentsMargins(14, 6, 16, 6)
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
            if not r.best_uci or r.best_uci == r.move_uci or (r.loss_cp is None and not getattr(r, "mate_flag", False)):
                continue
            # feste Untergrenze: verstellte Prüfschwellen dürfen ordnen und ergänzen, aber nichts verschwinden lassen
            if not r.position_key or (th.PRIO_RANK.get(r.priority, 0) < th.PRIO_RANK[th.PRIO_CHECK]
                                      and (r.loss_cp or 0) < th.Thresholds().investigate):
                continue
            out.append(r)
        out.sort(key=lambda r: -(MATE_CP if r.loss_cp is None else r.loss_cp))
        seen, uniq = set(), []
        for r in out:                                   # jeder deiner Züge einmal — zwei Züge in einer Stellung sind zwei Befunde
            if _fid(r) not in seen:
                seen.add(_fid(r))
                uniq.append(r)
        # Lehrmaterial ans Ende: oben steht immer ein Befund, den du auch speichern kannst
        uniq.sort(key=self._teaching)
        return uniq

    def _occurrences(self, r) -> list:
        """Fundstellen der Stellung außerhalb von Lehrmaterial, jede nur einmal."""
        rep = self.page.report
        if getattr(self, "_pos_of", None) is None or self._pos_of[0] is not rep.positions:
            self._pos_of = (rep.positions, {p["position_key"]: p for p in rep.positions})
        pos = self._pos_of[1].get(r.position_key)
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
        """Entschieden wird je Stellung UND Zug. Ältere Einträge gelten nur der Stellung."""
        st, fid = self.page.rev_state, _fid(r)
        known = st.findings
        if fid not in known and any(k.startswith(f"{r.position_key}|") for k in known):
            return True
        return st.status(fid if fid in known else r.position_key) in rv.OPEN_STATUSES + ("zurueckgestellt",)

    def _set_status(self, r, status: str) -> None:
        st = self.page.rev_state
        st.set_status(_fid(r), status, "")
        if sum(x.position_key == r.position_key for x in self.items) <= 1:
            st.set_status(r.position_key, status, "")          # die Tabelle zählt je Stellung
        self.page.save_rev_state()

    def _prepared(self, r) -> set:
        """Andere eigene Züge, die du in dieser Stellung schon vorbereitet hast."""
        own = self.page.report.own
        if getattr(self, "_own_of", None) is None or self._own_of[0] is not own:
            d: dict = {}
            for x in own:
                d.setdefault(x.position_key, set()).add(x.move_uci)
            self._own_of = (own, d)
        return self._own_of[1].get(r.position_key, set()) - {r.move_uci}

    # ---------- Sicherheitsprüfung ----------
    def _check(self, r) -> dict | None:
        c = self._center()
        return c.checker.result(r.fen, r.move_uci) if c is not None else None

    def _state(self, r) -> str:
        """"decided" · "vorschlag" · "info" · "wartet" (Prüfung steht noch aus) · "fehler" """
        if not self._is_open(r):
            return "decided"
        if self._teaching(r):
            return "info"
        res = self._check(r)
        if res is not None:
            return "info" if res["new"] in self._prepared(r) else res["state"]
        c = self._center()
        return "fehler" if c is not None and c.checker.key(r.fen, r.move_uci) in c.checker.failed else "wartet"

    def _view(self, r):
        """Der Befund, wie er nach der Prüfung gilt: neuer Zug und Zahlen aus der tieferen Rechnung."""
        res = self._check(r)
        if res is None or not res.get("new"):
            return r
        b = chess.Board(r.fen)
        ev = res["evals"]

        def white(cp):
            if abs(cp) >= 9000:
                n = MATE_CP - abs(cp)
                return ee.Evaluation.mate_in((n or 1) * (1 if (cp > 0) == (b.turn == chess.WHITE) else -1))
            return ee.Evaluation.cp(cp if b.turn == chess.WHITE else -cp)
        d = dict(vars(r))
        old, new = ev[res["old"]][1], ev[res["new"]][1]
        d.update(best_uci=res["new"], best_san=b.san(chess.Move.from_uci(res["new"])), reached_depth=res["depth"],
                 loss_cp=new - old, best_eval=white(new), move_eval=white(old))
        return SimpleNamespace(**d)

    def n_proposals(self) -> tuple[int, int]:
        """(geprüfte Vorschläge, noch in Prüfung) — für die Übersicht der Theorieseite."""
        states = [self._state(r) for r in self._collect()]
        return states.count(fc.PASS), states.count("wartet")

    def start_checks(self) -> None:
        c = self._center()
        if c is None:
            return
        c.checker.busy = lambda: getattr(self.page, "_thread", None) is not None
        c.checker.want([(r.fen, r.move_uci, [r.best_uci] + [x.move_uci for x in (r.candidates or ())][:3])
                        for r in self.items if self._state(r) == "wartet"])

    def _on_checked(self) -> None:
        if self.items and self.isVisible():
            self.refill(soft=True)
        self.page._color_steps()

    def _on_stepped(self) -> None:
        self.progress_lbl.setText(self._progress_text())

    def _progress_text(self) -> str:
        c = self._center()
        n = sum(self._state(r) == "wartet" for r in self.items)
        notes = [x for x in (self.page.stale_text(), self.page.unchecked_text()) if x]
        return "\n".join(notes + [self._check_text(c, n)])

    def _check_text(self, c, n: int) -> str:
        plies = getattr(self.page.report, "max_plies", None)
        limit = t(f"Geprüft werden nur deine Züge bis Zug {(plies + 1) // 2}.",
                  f"Only your moves up to move {(plies + 1) // 2} are checked.") if plies else ""
        if not n:
            return (t("Die Zahl rechts: um so viele Bauern ist der andere Zug besser.",
                      "Number on the right: how many pawns better the other move is.") + " " + limit).strip()
        head = t(f"{n} Befunde werden noch geprüft, je etwa 1 Minute." if n > 1 else "1 Befund wird noch geprüft, etwa 1 Minute.",
                 f"{n} findings still being checked, about 1 minute each." if n > 1 else "1 finding still being checked, about 1 minute.")
        if c is not None and c.checker.running:
            head += "\n" + t(f"Stockfish rechnet: {_num(c.checker.step / 10)} Mio. Stellungen.",
                             f"Stockfish is working: {_num(c.checker.step / 10)} million positions.")
        else:
            head += "\n" + t("Wartet, bis die andere Rechnung fertig ist.", "Waiting for the other calculation to finish.")
        return f"{head}\n{limit}".strip()

    def _reason(self, r, res) -> str:
        """Warum nur zur Information — in einem Satz."""
        if self._teaching(r):
            return t("Steht nur in Lehrmaterial (Musterpartie oder Plan).", "Only in study material (model game or plan).")
        if res is None:
            return ""
        new, old = _move_label(r.fen, r.best_san), _move_label(r.fen, r.move_san)
        g = res.get("games") or {}
        n, mine, gap, why = g.get(r.best_uci, 0), g.get(r.move_uci, 0), _num(max(0, r.loss_cp or 0) / 100), res["why"]
        if res["new"] in self._prepared(r):
            return t(f"{new} hast du hier schon vorbereitet. Im Editor kannst du den Zug zum Hauptzug machen.",
                     f"You have already prepared {new} here. In the editor you can make it the main move.")
        if why == fc.R_SMALL:
            return t(f"Genauer gerechnet ist dein {old} praktisch gleich gut.",
                     f"Calculated more precisely, your {old} is practically as good.")
        if why == fc.R_CLOSE:
            return t(f"Knapp: {new} ist {gap} besser. Du kannst bei {old} bleiben.",
                     f"Close: {new} is {gap} better. You can stay with {old}.")
        if why == fc.R_TOO_LITTLE:
            s = res["settings"]
            own = mine >= s["min_games"]
            need = _num(((s["strong"] if own else s["weak"]) + s["margin"]) / 100)
            return t((f"Dein {old} ist erprobt, {new} nur {gap} besser." if own else f"{new} ist nur {gap} besser.")
                     + f" Vorgeschlagen wird erst ab {need}.",
                     (f"Your {old} is well tested, {new} only {gap} better." if own else f"{new} is only {gap} better.")
                     + f" Proposals start at {need}.")
        if why == fc.R_MATERIAL and res.get("games") is None:
            return t(f"{new} ist {gap} besser, kostet aber Material. Geprüft wurde ohne Meisterpartien, deshalb bleibt es offen.",
                     f"{new} is {gap} better but costs material. It was checked without master games, so it stays open.")
        if why == fc.R_MATERIAL:
            return t(f"{new} kostet Material und ist kaum erprobt (Meisterpartien: {n}).",
                     f"{new} costs material and is hardly tested (master games: {n}).")
        if why == fc.R_NODATA and not getattr(self.page.win, "_lichess_token", ""):
            return t(f"{new} ist {gap} besser. Ohne Meisterpartien wird erst ab 0,75 vorgeschlagen.",
                     f"{new} is {gap} better. Without master games, proposals start at 0.75.")
        if why == fc.R_NODATA:
            return t("Ohne Meisterdaten nicht prüfbar. Die App versucht es morgen wieder.",
                     "Cannot be checked without master data. The app will try again tomorrow.")
        return t(f"{new} ist kaum erprobt (Meisterpartien: {n}, dein Zug: {mine}).",
                 f"{new} is hardly tested (master games: {n}, your move: {mine}).")

    def _material_note(self, r, res) -> str:
        m = (res or {}).get("material") or {}
        n = m.get(r.best_uci, 0)
        if n >= 0 or n >= m.get(r.move_uci, 0):
            return ""
        new = _move_label(r.fen, r.best_san)
        return t(f"{new} kostet dich einen Bauern.", f"{new} costs you a pawn.") if n == -1 else \
            t(f"{new} kostet dich Material im Wert von {-n} Bauern.", f"{new} costs you material worth {-n} pawns.")

    def _earlier_note(self, r) -> str:
        """Steht der Gegner auch nach dem besseren Zug klar besser, liegt das Problem meist früher."""
        b = chess.Board(r.fen)
        if r.best_eval is None or r.best_eval.is_mate or r.best_eval.cp_for(b.turn) > -60:
            return ""
        occ = self._occurrences(r)
        hist = list(occ[0].get("history_uci") or ()) if occ else []
        opp = t("Schwarz", "Black") if b.turn == chess.WHITE else t("Weiß", "White")
        new = _move_label(r.fen, r.best_san)
        prev = ""
        if len(hist) >= 2:
            pb = chess.Board()
            try:
                for u in hist[:-2]:
                    pb.push_uci(u)
                prev = _move_label(pb.fen(), pb.san(chess.Move.from_uci(hist[-2])))
            except (ValueError, AssertionError):
                prev = ""
        return t(f"Auch nach {new} steht {opp} besser. Die Ursache liegt wohl früher"
                 + (f", sieh dir {prev} an." if prev else "."),
                 f"Even after {new}, {opp} is better. The cause is probably earlier"
                 + (f"; look at {prev}." if prev else "."))

    def _proof(self, r, res) -> str:
        """Nachweis mit den Zahlen dazu."""
        g, ev, m = res.get("games"), res["evals"], res.get("material") or {}
        new, old = r.best_uci, r.move_uci
        a, b = (ev[new][k] - ev[old][k] for k in (0, 1))

        def lead(x):
            return t("Matt", "mate") if abs(x) >= 5000 else _num(x / 100)
        out = [t(f"Zweimal gemessen: {lead(a)} und {lead(b)} besser", f"Measured twice: {lead(a)} and {lead(b)} better"),
               t("Meisterpartien: nicht einbezogen", "Master games: not included") if g is None else
               t(f"Meisterpartien: {g.get(new, 0)}, dein Zug {g.get(old, 0)}",
                 f"Master games: {g.get(new, 0)}, your move {g.get(old, 0)}")]
        from qt_app.proposals_ui import material_text
        plies = res["settings"]["plies"] // 2
        out.append(t(f"Material nach bis zu {plies} Zügen: {material_text(m.get(new, 0))}",
                     f"Material after up to {plies} moves: {material_text(m.get(new, 0))}"))
        return "\n".join(out)

    def _names(self, r) -> tuple[str, str]:
        """(dein Kapitel, Name aus der Eröffnungs-Datenbank) — dein Name steht vorn (Achim 2026-12-18)."""
        occ = self._occurrences(r)
        chapter = occ[0]["chapter"] if occ else r.chapter or ""
        more = f" +{len(occ) - 1}" if len(occ) > 1 else ""
        hist = (occ[0].get("history_uci") if occ else None) or []
        return f"{chapter}{more}", (eco_title(list(hist)) if hist else "") or self.page._ch(r.chapter, r)

    def refresh(self) -> None:
        self.items = self._collect()
        c = self._center()
        if c is not None and not self._wired:
            self._wired = True
            c.checker.changed.connect(self._on_checked)
            c.checker.stepped.connect(self._on_stepped)
        self.start_checks()
        n_open = self._center().counts() if self._center() is not None else 0
        self.fassung_lbl.setText(t("Deine PGN-Dateien werden\nhier nie geändert.",
                                   "Your PGN files are\nnever changed here."))
        self.fassung_btn.setText(t(f"Offene Vorschläge ({n_open})", f"Open proposals ({n_open})"))
        self.refill()

    def refill(self, soft: bool = False) -> None:
        """``soft``: ein Ergebnis kam im Hintergrund — der Befund, den du ansiehst, bleibt stehen."""
        scroll = self.list.verticalScrollBar().value()
        tab = {fc.PASS: 0, "decided": 2}
        states = {id(r): self._state(r) for r in self.items}
        count = [sum(tab.get(s, 1) == i for s in states.values()) for i in range(3)]
        for i, text in enumerate((t("Vorschläge", "Proposals"), t("Zur Info", "For info"), t("Erledigt", "Decided"))):
            self.seg.setLabel(i, f"{text} {count[i]}")
        self.progress_lbl.setText(self._progress_text())
        q = self.search.text().strip().lower()
        keep_key = _fid(self.cur) if self.cur is not None else None
        self.list.blockSignals(True)
        self.list.clear()
        self._rows = []
        for raw in self.items:
            st = states[id(raw)]
            if tab.get(st, 1) != self.seg.currentIndex():
                continue
            r = self._view(raw)
            name, eco = self._names(r)
            mine = _move_label(r.fen, r.move_san)
            best = _move_label(r.fen, r.best_san or "")
            better = r.loss_cp is None or r.loss_cp >= fc.Settings.same
            sub = t(f"{mine}, besser {best}", f"{mine}, better {best}") if better else \
                t(f"{mine}, gleich gut {best}", f"{mine}, as good {best}")
            if self._teaching(r):
                sub += t(" · nur Lehrmaterial", " · study material only")
            elif st == "wartet":
                sub += t(" · wird noch geprüft", " · still being checked")
            if q and q not in f"{name} {eco} {sub}".lower():
                continue
            self.list.add_row(name, [sub, eco] if eco and eco != name else [sub],
                              t("Matt", "mate") if r.loss_cp is None or r.loss_cp >= 5000 else _num(max(0, r.loss_cp) / 100))
            self._rows.append(r)
        self.list.blockSignals(False)
        idx = next((i for i, r in enumerate(self._rows) if _fid(r) == keep_key), None)
        if soft and idx is None and self.cur is not None:       # gehört jetzt in eine andere Liste: stehen lassen
            raw = next((x for x in self.items if _fid(x) == keep_key), None)
            self.list.blockSignals(True)
            self.list.setCurrentRow(-1)
            self.list.blockSignals(False)
            if raw is not None:
                self._show(self._view(raw))
        elif self._rows:
            self.list.blockSignals(True)
            self.list.setCurrentRow(idx or 0)
            self.list.blockSignals(False)
            self._show(self._rows[idx or 0])
        else:
            self._show(None)
        if soft:
            self.list.verticalScrollBar().setValue(scroll)

    def _on_row(self, row: int) -> None:
        if 0 <= row < len(self._rows):
            self._show(self._rows[row])

    def _fill_line(self) -> None:
        """Fortsetzung wie im Buch; jeder Zug ist anklickbar, der gezeigte steht fett."""
        toks = _numbered(self.cur.fen, [s for s, _m in self._line]) if self.cur is not None else []
        out = [f'<a href="{k}" style="text-decoration:none; color:{self._color("text")};">'
               + (f"<b>{x}</b>" if k == self._at else x) + "</a>" for k, x in enumerate(toks, 1)]
        if self._at:
            out.append(f'<a href="0" style="text-decoration:none; font-weight:600; color:{self._color("accent")};">{t("zurück zur Stellung", "back to the position")}</a>')
        self.cont.setText(" ".join(out) if len(toks) > 1 else "—")
        self.back_btn.setEnabled(self._at > 0)
        self.fwd_btn.setEnabled(self._at < len(self._line))

    def _color(self, key: str) -> str:
        from qt_app.main_window import UI_THEMES
        return UI_THEMES[getattr(getattr(self.page, "win", None), "_ui_theme", "light")][key]

    def _play(self, k: int) -> None:
        """Brett auf den ``k``-ten Halbzug der Fortsetzung stellen (0 = die Stellung selbst)."""
        if self.cur is None or not 0 <= k <= len(self._line):
            return
        self._at = k
        b = chess.Board(self.cur.fen)
        for _s, mv in self._line[:k]:
            b.push(mv)
        self.board.set_board(b)
        if k:
            mv = self._line[k - 1][1]
            self.board.set_arrows([(mv.from_square, mv.to_square, BLUE)])
        else:
            mine, best = chess.Move.from_uci(self.cur.move_uci), chess.Move.from_uci(self.cur.best_uci)
            self.board.set_arrows([(best.from_square, best.to_square, BLUE), (mine.from_square, mine.to_square, ORANGE)])
        self._fill_line()

    def _step(self, d: int) -> None:
        n = self.list.count()
        if n:
            self.list.setCurrentRow((self.list.currentRow() + d) % n)

    # ---------- Anzeige ----------
    def _show(self, r) -> None:
        played = (_fid(self.cur), [m for _s, m in self._line[:self._at]]) if self.cur is not None else None
        self.cur = r
        has = r is not None
        self._line, self._at = [], 0
        for w in (self.headline, self.explain, self.card_best[0], self.card_mine[0], self.cont_title, self.cont,
                  self.take_btn, self.keep_btn, self.later_btn, self.eyebrow, self.eyebrow_name,
                  self.cmp_title, self.cmp):
            w.setVisible(has)
        self.empty.setVisible(not has)
        if not has:
            self.warn_lbl.setVisible(False)
            waiting = sum(self._state(x) == "wartet" for x in self.items)
            self.empty.setText(t("Noch kein Vorschlag hat die Prüfung bestanden. Sie läuft im Hintergrund — "
                                 "du kannst weiterarbeiten.",
                                 "No proposal has passed the check yet. It runs in the background — "
                                 "you can keep working.")
                               if waiting and self.seg.currentIndex() == 0 else
                               t("Kein anderer Zug hat die Prüfung bestanden. Die übrigen Befunde stehen unter »Zur Info«.",
                                 "No other move passed the check. The other findings are under »For info«.")
                               if self.items and self.seg.currentIndex() == 0 else
                               t("Nichts in dieser Liste.", "Nothing in this list.")
                               if self.items else
                               self.page.unchecked_text() + "\n" +
                               t("Bisher kein eigener Zug, zu dem Stockfish einen besseren findet.",
                                 "So far no own move that Stockfish improves on.")
                               if self.page.unchecked_text() else
                               t("Keine eigenen Züge, die Stockfish besser findet.\n"
                                 "Fehlende Gegnerzüge und Variantenenden stehen in der Tabelle (»Alle Befunde als Tabelle«).",
                                 "No own moves that Stockfish finds better.\n"
                                 "Missing opponent moves and variation ends are in the table (»All findings as a table«).")
                               if self.page.report is not None else
                               t("Erst die Analyse starten (Theorieanalyse, Schritt 1).",
                                 "Start the analysis first (theory analysis, step 1)."))
            self.board.set_arrows([])
            self._fill_line()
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
        name, eco = self._names(r)
        self.eyebrow_name.setText(name)
        self.eyebrow.setText(t(f"{side} am Zug", f"{side} to move") + (f" · {eco}" if eco and eco != name else ""))
        state, res = self._state(r), self._check(r)
        why = res["why"] if res is not None else ""
        ev = r.move_eval
        still_good = ev is not None and not ev.is_mate and ev.cp_for(b.turn) >= STILL_GOOD
        self.headline.setText(
            t(f"{mine} wird noch geprüft", f"{mine} is still being checked") if state == "wartet" else
            t("Prüfung abgebrochen", "Check stopped") if state == "fehler" else
            t(f"Dein {mine} ist gut, {best} noch stärker", f"Your {mine} is good, {best} even stronger")
            if state == fc.PASS and why == fc.K_BLUNDER and still_good else
            t(f"Dein {mine} ist ein Fehler", f"Your {mine} is a mistake") if state == fc.PASS and why == fc.K_BLUNDER else
            t(f"Vorschlag: {best} statt {mine}", f"Proposal: {best} instead of {mine}") if state == fc.PASS else
            t(f"{best} statt {mine}", f"{best} instead of {mine}") if state == "decided" else
            t("Noch nicht prüfbar", "Cannot be checked yet") if why == fc.R_NODATA else
            t(f"Offen: {mine} oder {best}", f"Open: {mine} or {best}")
            if why == fc.R_MATERIAL and res.get("games") is None else
            t(f"Dein {mine} kann bleiben", f"Your {mine} can stay"))
        from qt_app.proposals_ui import sign_note
        reason = self._reason(r, res) if state == "info" else ""
        self.explain.setText(f"{reason}\n{sign_note(b.turn == chess.WHITE)}".strip())
        games = res.get("games") if res is not None else None       # {} = geprüft, keine einzige Partie
        if games is None:
            games = self._master_games(r)
        few = games.get(r.best_uci, 0) if games is not None else None
        warn = []
        if state == "fehler":
            warn.append(t("Noch kein Urteil: Stockfish wurde unterbrochen.", "No verdict yet: Stockfish was interrupted."))
        elif state == fc.PASS and games is None:
            warn.append(t("Ohne Meisterpartien geprüft. Für den Vorschlag spricht nur Stockfish.",
                          "Checked without master games. Only Stockfish speaks for the proposal."))
        elif state == fc.PASS and games is not None and not few and not games.get(r.move_uci, 0):
            warn.append(t("Zu beiden Zügen gibt es keine Meisterpartie. Für den Vorschlag spricht nur Stockfish.",
                          "No master games with either move. Only Stockfish speaks for the proposal."))
        elif state == fc.PASS and few is not None and few < 20:
            warn.append(t(f"{best} ist kaum erprobt (Meisterpartien: {few}).", f"{best} is hardly tested (master games: {few})."))
        if state in (fc.PASS, "info") and res is not None and why != fc.R_MATERIAL:
            warn.append(self._material_note(r, res))
        if state in (fc.PASS, "info") and res is not None:
            warn.append(self._earlier_note(r))
        warn = " ".join(w for w in warn if w)
        self.warn_lbl.setText(warn)
        self.warn_lbl.setVisible(bool(warn))
        for card, cap, mv, ev, uci in ((self.card_best, t("Vorschlag", "Proposal") if state == fc.PASS else t("Anderer Zug", "Other move"), best, r.best_eval, r.best_uci),
                                       (self.card_mine, t("Dein Zug", "Your move"), mine, r.move_eval, r.move_uci)):
            if games is not None:
                n = games.get(uci, 0)
                cap += t(f" · {n} Meisterpartie{'n' if n != 1 else ''}", f" · {n} master game{'s' if n != 1 else ''}")
            card[1].setText(cap)
            card[2].setText(mv)
            card[3].setText(self._ev(ev))
        self.cont_title.setText(t(f"So könnte es nach {best} weitergehen", f"How it could go after {best}"))
        line = ((res or {}).get("lines") or {}).get(r.best_uci) or []      # aus der genaueren Rechnung
        uci = len(line) > 1
        if not uci:
            line = next((c.pv_san for c in (r.candidates or ()) if c.san == r.best_san), ())
        self._line, b2 = [], chess.Board(r.fen)
        for x in line:
            try:
                mv = b2.parse_uci(x) if uci else b2.parse_san(x)
            except ValueError:
                break
            self._line.append((b2.san(mv), mv))
            b2.push(mv)
        self._fill_line()
        if played and played[0] == _fid(r) and played[1] and [m for _s, m in self._line[:len(played[1])]] == played[1]:
            self._play(len(played[1]))             # nur aufgefrischt: das Brett bleibt, wo du gerade bist
        self.path_lbl.setText(ttab.book_path(r.path or ""))
        self.take_btn.setText(t("Als Vorschlag speichern", "Save as proposal") if state in (fc.PASS, "decided") else
                              t("Erneut prüfen", "Check again") if state == "fehler" else
                              t("Wird noch geprüft", "Still being checked") if state == "wartet" else
                              t("Trotzdem als Vorschlag speichern", "Save as proposal anyway"))
        self.keep_btn.setText(t("Wieder öffnen", "Reopen") if state == "decided" else
                              t(f"{mine} behalten (Befund schließen)", f"Keep {mine} (close finding)"))
        saved = None if self._is_open(r) else self._existing(r)
        if saved is not None:                         # schon gespeichert: der Knopf führt dorthin
            self.take_btn.setText(t("Gespeicherten Vorschlag ansehen", "View saved proposal"))
        self.take_btn.setEnabled(saved is not None or (self._is_open(r) and not self._teaching(r) and state != "wartet"))
        main = self.take_btn if state in (fc.PASS, "fehler") or saved is not None else self.keep_btn      # der blaue Knopf = die Empfehlung
        if main is self.keep_btn and state == "info" and why == fc.R_MATERIAL and res.get("games") is None:
            main = None                               # offen heißt offen: keine Empfehlung
        for b_ in (self.take_btn, self.keep_btn):
            want = "primary" if b_ is main else ""
            if b_.objectName() != want:
                b_.setObjectName(want)
                b_.style().unpolish(b_)
                b_.style().polish(b_)
        teach = self._teaching(r)
        self.take_btn.setVisible(saved is not None or (state != "decided" and not teach))
        for w in (self.cmp_title, self.cmp):
            w.setVisible(not teach)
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
        if getattr(db, "source", "masters") != "masters":
            return None                               # Partien von Vereinsspielern sind keine Meisterpartien
        res = db.results.get(r.position_key) if db is not None else None
        if res is None or getattr(res, "status", "") != "ok":
            return None
        return {m.uci: m.total for m in res.moves}

    def _existing(self, r):
        c = self._center()
        if c is None:
            return None
        epd = chess.Board(r.fen).epd()
        hits = [x for x in c.store.items if x["epd"] == epd and x["old_uci"] == r.move_uci]
        return next((x for x in hits if x["new_uci"] == r.best_uci), hits[-1] if hits and not self._is_open(r) else None)

    def _fill_compare(self, r, best, mine) -> None:
        from qt_app.proposals_ui import fmt_cp
        from opening_trainer import proposals as pr
        x = self._existing(r)
        an = (x or {}).get("analysis") or {}
        res = self._check(r)
        proof = res is not None and self._is_open(r) and not self._teaching(r)
        self.cmp_title.setText(t("Geprüft", "Checked") if proof else t("Vergleich über 10 Züge", "Comparison over 10 moves")
                               if x is not None else t("Prüfung", "Check"))
        if proof:
            self.cmp.setText(self._proof(r, res))
        elif self._teaching(r):
            self.cmp.setText(t("Nur Lehrmaterial (Musterpartie oder Plan) — dort gibt es keine Vorschläge.",
                               "Study material only (model game or plan) — no proposals there."))
        elif x is not None and an.get("state") == pr.AN_DONE:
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
        elif not self._is_open(r):
            self.cmp.setText(t("Dieser Befund ist schon entschieden.", "This finding is already decided."))
        else:
            self.cmp.setText(t("Stockfish rechnet jeden Zug einzeln und genauer, dazu kommen Meisterpartien und Material.",
                               "Stockfish calculates each move separately and more precisely, plus master games and material."))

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
        if self._state(r) == "fehler":
            center.checker.retry(r.fen, r.move_uci)
            self.refresh()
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
        self._set_status(r, "vorschlag_gespeichert")
        self.refresh()
        others = sorted(set().union(*self.page._files_of(occs)) - {fname}) if len(occs) > 1 else []
        self.saved_lbl.setText(t(f"✓ Gespeichert: {item['new_label']} statt {item['old_label']}. Datei unverändert.",
                                 f"✓ Saved: {item['new_label']} instead of {item['old_label']}. File unchanged.")
                               + (t(f" Gilt nur für »{fname}«; die Stellung steht auch in »{others[0]}«.",
                                    f" Applies only to »{fname}«; the position is also in »{others[0]}«.") if others else ""))

    def keep(self) -> None:
        r = self.cur
        if r is None:
            return
        self._set_status(r, "beibehalten" if self._is_open(r) else "offen")
        self.refresh()
