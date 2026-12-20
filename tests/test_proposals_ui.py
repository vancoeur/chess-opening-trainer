"""Ablauf A+B im echten Fenster (Achim 2026-12-17): Befund -> Vorschlag als Anhang (Datei
unverändert) -> Vergleich im Hintergrund -> Aufnehmen in EIN Kapitel / Vermerken / Zurücknehmen.
Ersatz-Engine, keine Netzabfragen, echte QSettings unberührt."""
import hashlib
import os
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import chess  # noqa: E402
import pytest  # noqa: E402
from PySide6 import QtCore, QtWidgets  # noqa: E402

from opening_trainer import proposal_analysis as pan  # noqa: E402
from opening_trainer import proposals as pr  # noqa: E402
from opening_trainer.tree_sync import tree_move_paths  # noqa: E402

_app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

PATH = ["e2e4", "d7d6", "d2d4", "g8f6", "b1c3", "g7g6", "f1c4", "f8g7", "d1e2"]
PGN = ('[Event "Pirc A6a"]\n\n1. e4 d6 2. d4 Nf6 3. Nc3 g6 4. Bc4 Bg7 5. Qe2 O-O { mein Plan } 6. e5 Nfd7 *\n\n'
       '[Event "Pirc A6b"]\n\n1. e4 d6 2. d4 Nf6 3. Nc3 g6 4. Bc4 Bg7 5. Qe2 O-O 6. Nf3 Nc6 *\n\n'
       '[Event "Model Game Pirc"]\n\n1. e4 d6 2. d4 Nf6 3. Nc3 g6 4. Be3 Bg7 5. Qd2 c6 6. f3 *\n')
SMALL = pan.Settings(root_depth=1, move_depth=1, leaf_depth=1, horizon=6, branch_opp=1, max_opp=2)


class FakeEngine:
    def multipv(self, board, n, depth, root_moves=None):
        moves = sorted(root_moves or board.legal_moves, key=lambda m: m.uci())
        return [(m, 50 - 10 * i) for i, m in enumerate(moves[:n])]

    def evaluate(self, board, depth):
        return len(board.move_stack)

    def single(self, board, move, nodes, tick=None):
        cp = {"b8c6": 120, "e8g8": 0}.get(move.uci(), 20)
        return {"half": cp, "full": cp, "pv": [move], "depth": 1}


def _md5(p):
    return hashlib.md5(p.read_bytes()).hexdigest()


def _win(tmp_path, monkeypatch):
    import qt_app.main_window as mw
    monkeypatch.setattr(QtCore.QSettings, "setValue", lambda *a, **k: None)
    data = tmp_path / "data"
    data.mkdir()
    monkeypatch.setattr(mw, "data_dir", lambda: data)
    pgn = tmp_path / "Schwarz - Pirc.pgn"
    pgn.write_text(PGN, encoding="utf-8")
    win = mw.MainWindow()
    win.settings_store.update(pgn_sources=(str(pgn),))
    for ch in ("Pirc A6a", "Pirc A6b", "Model Game Pirc"):
        win.opening_sides.set_side(pgn.name, ch, "black")
    win._sync_auto_trees()
    c = win.proposal_center
    c.engine_factory = FakeEngine
    c.masters_override = lambda b: None
    c.settings = SMALL
    return win, pgn, data


def _finding(win, pgn, monkeypatch):
    tp = win.theory_page
    from opening_trainer import theory as th
    tp.report = th.TheoryReport(th.STATE_DONE, th.Progress(total=1, done=1, state=th.STATE_DONE), positions=[
        {"position_key": "k1", "occurrences": [{"chapter": "Pirc A6a", "path": "p", "history_uci": PATH}]}],
        max_plies=tp.max_plies())
    monkeypatch.setattr(tp, "_source_and_chapter", lambda ch, h: (pgn, pgn.name, 0, ""))
    r = SimpleNamespace(fen=pr.board_after(PATH).fen(), move_uci="e8g8", best_uci="b8c6", position_key="k1",
                        chapter="Pirc A6a")
    tp.flow.cur = r
    tp.flow.refresh = lambda: None          # Liste braucht einen echten Bericht — hier nur der Ablauf
    monkeypatch.setattr(tp, "_color_steps", lambda: None)
    return tp, r


def test_saving_a_finding_keeps_the_file_and_computes_in_background(tmp_path, monkeypatch):
    win, pgn, data = _win(tmp_path, monkeypatch)
    before = _md5(pgn)
    tp, _r = _finding(win, pgn, monkeypatch)
    tp.flow.take()
    c = win.proposal_center
    assert c.wait_idle(20000)
    assert _md5(pgn) == before                                          # Datei unverändert
    [item] = c.store.items
    assert item["status"] == pr.OPEN and item["chapters"] == ["Pirc A6a", "Pirc A6b"]
    assert item["analysis"]["state"] == pr.AN_DONE
    assert tp.rev_state.status("k1") == "vorschlag_gespeichert"
    att = data / pr.FOLDER_NAME / "Schwarz - Pirc - Vorschlaege.pgn"
    assert att.exists() and "Vorschlag: 5…Nc6 statt 5…O-O" in att.read_text(encoding="utf-8")
    # ein zweites Speichern legt kein Duplikat an
    tp.flow.take()
    c.wait_idle(20000)
    assert len(c.store.items) == 1
    # Repertoire-Baum: ◆ am bisherigen Zug (Entwurf E3)
    from opening_trainer.tree_session import variation_outline
    trees = [t for t in win.tree_store.all() if t.side == "black"]
    groups = c.decorate(variation_outline(trees, chess.BLACK), chess.BLACK)

    def marked(nodes):
        return any(n.get("mark") or marked(n.get("children") or []) for n in nodes)
    assert any(marked(g["nodes"]) for g in groups)


def test_adopt_then_undo_through_the_page(tmp_path, monkeypatch):
    win, pgn, data = _win(tmp_path, monkeypatch)
    original = pgn.read_text(encoding="utf-8")
    tp, _r = _finding(win, pgn, monkeypatch)
    tp.flow.take()
    win.proposal_center.wait_idle(20000)
    win._open_proposals_page()
    page = win.proposals_page
    assert page.cur is not None and page.cur["status"] == pr.OPEN
    old_paths = tree_move_paths(next(t for t in win.tree_store.all() if t.name == "Pirc A6a"))
    rec = page.adopt_dialog(chapter="Pirc A6a", mode="variation", ask=False)
    assert rec is not None
    text = pgn.read_text(encoding="utf-8")
    assert "Nc6" in text.split('[Event "Pirc A6b"]')[0] and "mein Plan" in text
    assert '[Event "Pirc A6b"]\n\n1. e4 d6 2. d4 Nf6 3. Nc3 g6 4. Bc4 Bg7 5. Qe2 O-O 6. Nf3 Nc6 *' in text
    a6a = next(t for t in win.tree_store.all() if t.name == "Pirc A6a")      # neu eingelesen
    assert old_paths <= tree_move_paths(a6a)
    assert win.proposal_center.store.items[0]["status"] == pr.ADOPTED
    assert any((data / "PGN-Sicherungen").iterdir())
    page.seg.setCurrentIndex(1)
    page.refill(win.proposal_center.store.items[0]["id"])
    page.undo()
    assert tree_move_paths(next(t for t in win.tree_store.all() if t.name == "Pirc A6a")) == old_paths
    assert win.proposal_center.store.items[0]["status"] == pr.OPEN
    assert pgn.read_text(encoding="utf-8").count("Nc6") == original.count("Nc6")


def test_note_only_writes_a_comment_and_trains_nothing_new(tmp_path, monkeypatch):
    win, pgn, data = _win(tmp_path, monkeypatch)
    tp, _r = _finding(win, pgn, monkeypatch)
    tp.flow.take()
    win.proposal_center.wait_idle(20000)
    win._open_proposals_page()
    before = tree_move_paths(next(t for t in win.tree_store.all() if t.name == "Pirc A6b"))
    assert win.proposals_page.note_only(chapter="Pirc A6b") is not None
    assert "Vorschlag 5…Nc6 statt 5…O-O" in pgn.read_text(encoding="utf-8")
    assert tree_move_paths(next(t for t in win.tree_store.all() if t.name == "Pirc A6b")) == before
    assert win.proposal_center.store.items[0]["status"] == pr.NOTED


def test_no_proposals_for_study_material(tmp_path, monkeypatch):
    win, pgn, data = _win(tmp_path, monkeypatch)
    path = ["e2e4", "d7d6", "d2d4", "g8f6", "b1c3", "g7g6", "c1e3", "f8g7", "d1d2"]
    with pytest.raises(pr.ProposalError, match="Lehrmaterial|study material"):
        win.proposal_center.add(pgn.name, "black", path, "c7c6", "e8g8")
    assert win.proposal_center.store.items == []


def test_old_style_take_can_no_longer_delete_a_move(tmp_path, monkeypatch):
    """Die Befund-Karte legt keinen »Zug ersetzen«-Vorschlag mehr an (Redteam B1)."""
    win, pgn, data = _win(tmp_path, monkeypatch)
    tp, _r = _finding(win, pgn, monkeypatch)
    tp.flow.take()
    win.proposal_center.wait_idle(20000)
    assert not [p for p in tp.rev_state.proposals if p["kind"] == "replace_move"]


def test_old_take_decisions_become_open_proposals_with_backup(tmp_path, monkeypatch):
    """Redteam B12: die drei schon »bestätigten« Ersetzungen werden offene Vorschläge."""
    from opening_trainer import revision_changes as rc
    win, pgn, data = _win(tmp_path, monkeypatch)
    tp = win.theory_page
    p1 = rc.new_proposal("replace_move", pgn.name, 0, "Pirc A6a", PATH,
                         {"old_uci": "e8g8", "new_uci": "b8c6", "line_uci": [], "keep_old": False}, "alt", "k1")
    p2 = rc.new_proposal("replace_move", pgn.name, 2, "Model Game Pirc",
                         ["e2e4", "d7d6", "d2d4", "g8f6", "b1c3", "g7g6", "c1e3", "f8g7", "d1d2"],
                         {"old_uci": "c7c6", "new_uci": "e8g8", "line_uci": [], "keep_old": False}, "alt", "k2")
    for p in (p1, p2):
        rc.decide(p, rc.CONFIRMED)
        tp.rev_state.proposals.append(p)
    tp.rev_state.set_status("k1", "aenderung_bestaetigt", "")
    tp.save_rev_state()
    before = _md5(pgn)
    items = win.proposal_center.migrate_legacy(tp)
    assert len(items) == 2 and _md5(pgn) == before
    a, b = items
    assert a["status"] == pr.OPEN and not a["instructional"] and a["chapters"] == ["Pirc A6a", "Pirc A6b"]
    assert b["instructional"]                                       # nur Lehrmaterial: nur zur Kenntnis
    assert all(p["status"] == rc.REJECTED and p["migrated_to"] for p in (p1, p2))
    assert tp.rev_state.status("k1") == "vorschlag_gespeichert"
    assert list(tp.rev_state_path().parent.glob("revision_state_vor_Vorschlaegen_*.json"))
    assert win.proposal_center.migrate_legacy(tp) == []             # nur einmal
    # »Neue Fassung« bietet nichts mehr an
    assert not [p for p in tp.rev_state.proposals if p["status"] == rc.CONFIRMED]


def test_continuation_is_numbered_like_a_book():
    import chess
    from qt_app.findings_view import _numbered_line
    black = "rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1"
    assert _numbered_line(black, ("e5", "Nf3", "Nc6", "Bb5"), 1, 7) == "2.Nf3 Nc6 3.Bb5"
    assert _numbered_line(chess.STARTING_FEN, ("e4", "e5", "Nf3"), 1, 7) == "1…e5 2.Nf3"


def test_rows_are_tall_enough_for_their_text():
    from PySide6 import QtWidgets
    from qt_app.ui_blocks import RowList
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    lst = RowList()
    lst.resize(240, 400)
    lst.add_row("B07 · Pirc Defense: Kholmov System — 1.e4 d6 2.d4 Nf6 3.Nc3 g6 4.Bc4 Bg7 5.Qe2 O-O 6.Nf3 Nc6", ["a", "b"], "0,52")
    lst.add_row("B00", ["kurz"])
    lst.show()
    app.processEvents()
    for i in range(2):
        for lab in lst.itemWidget(lst.item(i)).findChildren(QtWidgets.QLabel):
            assert lab.height() >= lab.heightForWidth(lab.width()) or not lab.wordWrap()
    assert lst.item(0).sizeHint().height() > lst.item(1).sizeHint().height()
    lst.close()


def _own(key, chapter, loss):
    return SimpleNamespace(fen=pr.board_after(PATH).fen(), move_uci="e8g8", move_san="O-O", best_uci="b8c6",
                           best_san="Nc6", position_key=key, chapter=chapter, loss_cp=loss, priority="pruefen",
                           candidates=(), reached_depth=16, best_eval=None, move_eval=None, path="1.e4 1...d6")


def test_save_button_says_why_it_is_locked_and_study_material_comes_last(tmp_path, monkeypatch):
    """Achim 2026-12-18: »Save as proposal« war gesperrt, ohne dass man den Grund sah."""
    from opening_trainer import theory as th
    win, pgn, _data = _win(tmp_path, monkeypatch)
    tp, _r = _finding(win, pgn, monkeypatch)
    flow = tp.flow
    monkeypatch.setattr(tp, "_ch", lambda ch, *a: ch)
    monkeypatch.setattr(flow, "_master_games", lambda r: None)
    occ = lambda ch: {"chapter": ch, "path": "p", "history_uci": PATH}                        # noqa: E731
    teach, both, own = _own("t", "Model Game Pirc", 90), _own("b", "Model Game Pirc", 70), _own("k1", "Pirc A6a", 50)
    for r in (teach, both, own):
        r.priority = th.PRIO_CHECK
    tp.report.positions = [{"position_key": "t", "occurrences": [occ("Model Game Pirc")]},
                           {"position_key": "b", "occurrences": [occ("Model Game Pirc"), occ("Pirc A6b")]},
                           {"position_key": "k1", "occurrences": [occ("Pirc A6a")]}]
    tp.report.own = [teach, both, own]
    from opening_trainer import finding_check as fc
    win.proposal_center.checker.settings = fc.Settings(nodes=10)
    flow.items = flow._collect()
    flow._show(own)
    assert not flow.take_btn.isEnabled() and "geprüft" in flow.take_btn.text()      # erst prüfen, dann speichern
    flow.start_checks()
    assert win.proposal_center.checker.wait_idle(20000)
    assert [r.position_key for r in flow._collect()] == ["b", "k1", "t"]
    flow._show(teach)
    assert not flow.take_btn.isEnabled()
    assert "Lehrmaterial" in flow.cmp.text() or "Study material" in flow.cmp.text()
    flow._show(both)                                   # steht auch in einem normalen Kapitel
    assert flow.take_btn.isEnabled()
    flow._show(own)
    assert flow.take_btn.isEnabled()
    flow.take()
    assert win.proposal_center.wait_idle(20000)
    flow._show(own)                                    # gespeichert: der Knopf führt zum Vorschlag
    assert flow.take_btn.isEnabled() and flow.take_btn.text() in ("Gespeicherten Vorschlag ansehen", "View saved proposal")
    flow.take_btn.click()
    assert win.stack.currentIndex() == 20 and win.proposals_page.cur["new_uci"] == "b8c6"
    win.proposal_center.reject(win.proposals_page.cur)
    flow.take()
    assert win.proposals_page.seg.currentIndex() == 1 and win.proposals_page.cur["status"] == pr.REJECTED


def test_no_chapter_question_when_every_choice_gives_the_same_proposal(tmp_path, monkeypatch):
    win, pgn, _data = _win(tmp_path, monkeypatch)
    tp, r = _finding(win, pgn, monkeypatch)
    occ = lambda ch, h=PATH: {"chapter": ch, "path": "p", "history_uci": h}                  # noqa: E731
    tp.report.positions[0]["occurrences"] = [occ("Pirc A6a"), occ("Pirc A6b")]
    asked = []
    monkeypatch.setattr(tp, "_choose_occurrence", lambda occs, obj=None: asked.append(1))
    monkeypatch.setattr(tp, "_files_of", lambda occs: [{pgn} for _o in occs])
    tp.flow.take()
    assert not asked and len(win.proposal_center.store.items) == 1
    assert win.proposal_center.wait_idle(20000)
    # zwei Dateien oder verschiedene Zugfolgen: weiterhin fragen
    monkeypatch.setattr(tp, "_files_of", lambda occs: [{o["chapter"]} for o in occs])
    assert not tp.flow._same_proposal([occ("Pirc A6a"), occ("Pirc A6b")])
    assert not tp.flow._same_proposal([occ("Pirc A6a"), occ("Pirc A6a", PATH[:-1])])


def test_lines_table_and_supplement_for_older_comparisons(tmp_path, monkeypatch):
    from qt_app.proposals_ui import AdoptDialog
    win, pgn, _data = _win(tmp_path, monkeypatch)
    tp, _r = _finding(win, pgn, monkeypatch)
    tp.flow.take()
    c = win.proposal_center
    assert c.wait_idle(20000)
    [item] = c.store.items
    strands = item["analysis"]["strands"]
    del item["analysis"]["replies"]                       # Vergleich von vor der Erweiterung
    c.resume()
    assert item["analysis"]["state"] == pr.AN_DONE        # bleibt sichtbar, während nachgerechnet wird
    assert c.wait_idle(20000)
    assert {x["uci"] for x in item["analysis"]["replies"]["rows"]} == {"e4e5", "g1f3"}
    assert item["analysis"]["strands"] == strands
    win._open_proposals_page(item["id"])
    page = win.proposals_page
    texts = [page.rep_table.itemAt(i).widget().text() for i in range(page.rep_table.count())]
    assert "6.e5" in texts and "6.Nf3" in texts
    assert "Auf keines davon hast du" in page.rep_note.text()
    dlg = AdoptDialog(page, c, item, "Pirc A6a")
    assert any("Stockfish: 6…" in lab.text() for lab in dlg.findChildren(QtWidgets.QLabel))
    dlg.close()


def test_lines_follow_the_file_and_the_board_stays_where_you_are(tmp_path, monkeypatch):
    """Redteam 18.12.: neue Antwort in der Datei -> nachrechnen; Hintergrund setzt das Brett nicht zurück."""
    win, pgn, _data = _win(tmp_path, monkeypatch)
    tp, _r = _finding(win, pgn, monkeypatch)
    tp.flow.take()
    c = win.proposal_center
    assert c.wait_idle(20000)
    [item] = c.store.items
    win.show()
    win._open_proposals_page(item["id"])
    page = win.proposals_page
    assert c._thread is None                              # nichts zu tun: keine neue Rechnung
    page.board.set_board(chess.Board())                   # du bist gerade woanders auf dem Brett
    here = page.board.board.fen()
    pgn.write_text(pgn.read_text(encoding="utf-8")
                   + '\n[Event "Pirc A6d"]\n\n1. e4 d6 2. d4 Nf6 3. Nc3 g6 4. Bc4 Bg7 5. Qe2 O-O 6. Bg5 *\n',
                   encoding="utf-8")
    win._sync_auto_trees()
    win.opening_sides.set_side(pgn.name, "Pirc A6d", "black")
    win._sync_auto_trees()
    c.resume()
    assert c.wait_idle(20000)
    assert "c1g5" in {x["uci"] for x in item["analysis"]["replies"]["rows"]}
    assert page.board.board.fen() == here
    win.hide()


def test_page_shows_white_view_and_warns(tmp_path, monkeypatch):
    """Achim 2026-12-18: »… dass nach 7.h4 oder 7.Bh6 Weiß enorm besser steht« — Anzeige darf nicht täuschen."""
    from test_proposals import _lion
    win, _pgn, _data = _win(tmp_path, monkeypatch)
    c = win.proposal_center
    x = _lion()
    c.store.items.append(x)
    monkeypatch.setattr(c, "resume", lambda: None)
    win._open_proposals_page(x["id"])
    page = win.proposals_page
    cells = [page.rep_table.itemAt(i).widget().text() for i in range(page.rep_table.count())]
    assert "−2,14 Schwarz" in cells and "+0,98 Weiß" in cells and "+0,15" not in " ".join(cells)
    assert cells.index("7.dxc5\n+0,49 Weiß") < cells.index("7.Bh6")           # stärkste Antwort oben
    assert "schwach für Weiß: 7.h4, 7.Bh6. Am stärksten ist 7.dxc5" in page.rep_note.text()
    warn = page.warn_lbl.text()
    assert "kostet dich einen Bauern" in warn and "nur 3 Meisterpartien" in warn and "nur Stockfish" in warn
    assert "Weiß steht besser" in page.table_note.text()


# ---------- Sicherheitsprüfung im Hintergrund (Redteam 2026-12-18) ----------
class _Slow(FakeEngine):
    """Rechnet, bis die Engine geschlossen wird — wie Stockfish mitten in einer langen Suche."""
    live = []

    def __init__(self):
        import threading
        self.gone = threading.Event()
        _Slow.live.append(self)

    def close(self):
        self.gone.set()

    def single(self, board, move, nodes, tick=None):
        if not self.gone.wait(20):
            raise AssertionError("Engine wurde nicht geschlossen")
        raise RuntimeError("engine process died unexpectedly (exit code: -9)")


def _flow(tmp_path, monkeypatch, rows):
    from opening_trainer import theory as th
    win, pgn, _data = _win(tmp_path, monkeypatch)
    tp, _r = _finding(win, pgn, monkeypatch)
    monkeypatch.setattr(tp, "_ch", lambda ch, *a: ch)
    monkeypatch.setattr(tp.flow, "_master_games", lambda r: None)
    del tp.flow.refresh                                 # hier zählt die echte Liste
    for r in rows:
        r.priority = th.PRIO_CHECK
    tp.report.own = list(rows)
    tp.report.positions = [{"position_key": k, "occurrences": [{"chapter": "Pirc A6a", "path": "p", "history_uci": PATH}]}
                           for k in {r.position_key for r in rows}]
    return win, tp.flow, win.proposal_center.checker


def _until(cond, s=10):
    import time
    end = time.monotonic() + s
    while not cond() and time.monotonic() < end:
        QtCore.QCoreApplication.processEvents(QtCore.QEventLoop.AllEvents, 20)
        time.sleep(0.005)
    return cond()


def test_stopping_a_running_check_is_immediate_and_it_is_repeated(tmp_path, monkeypatch):
    import time
    win, flow, ck = _flow(tmp_path, monkeypatch, [_own("a", "Pirc A6a", 90)])
    win.proposal_center.engine_factory = _Slow
    _Slow.live.clear()
    flow.refresh()
    assert _until(lambda: _Slow.live and ck._engine is not None) and ck.running
    t0 = time.monotonic()
    ck.pause()                                          # z. B. Theorieanalyse beginnt
    ck.want()                                           # eine neue Anforderung verdrängt ihn nicht
    win.proposal_center.engine_factory = FakeEngine
    assert ck.wait_idle(8000) and time.monotonic() - t0 < 6
    assert not ck.failed and ck.result(flow.items[0].fen, "e8g8") is not None
    ck.store.items.clear()
    win.proposal_center.engine_factory = _Slow
    flow.refresh()
    assert _until(lambda: ck._engine is not None)
    t0 = time.monotonic()
    win.proposal_center.shutdown()
    assert time.monotonic() - t0 < 2 and ck.running is None and ck._thread is None
    win.proposal_center.engine_factory = FakeEngine
    flow.refresh()                                      # nach dem Sprachwechsel geht es weiter
    assert ck.wait_idle(8000) and flow._state(flow.items[0]) == "vorschlag"


def test_result_in_the_background_never_swaps_the_finding_you_look_at(tmp_path, monkeypatch):
    a, b = _own("a", "Pirc A6a", 90), _own("b", "Pirc A6a", 70)
    b.move_uci, b.move_san = "a7a6", "a6"
    win, flow, ck = _flow(tmp_path, monkeypatch, [a, b])
    monkeypatch.setattr(ck, "want", lambda jobs: None)
    monkeypatch.setattr(flow, "isVisible", lambda: True)
    flow.refresh()
    flow.seg.setCurrentIndex(1)
    flow.refill()
    assert flow.cur.position_key == "a"
    monkeypatch.setattr(ck, "want", type(ck).want.__get__(ck))      # wieder die echte Prüfung
    ck.want([(a.fen, a.move_uci, ["b8c6"])])            # a besteht und wechselt die Liste
    assert ck.wait_idle(8000) and flow._state(a) == "vorschlag"
    assert flow.cur.position_key == "a"
    flow.keep()
    assert not flow._is_open(a) and flow._is_open(b)


def test_two_own_moves_in_one_position_are_two_findings_and_can_be_reopened(tmp_path, monkeypatch):
    a, b = _own("p", "Pirc A6a", 90), _own("p", "Pirc A6a", 70)
    b.move_uci, b.move_san = "a7a6", "a6"
    win, flow, ck = _flow(tmp_path, monkeypatch, [a, b])
    flow.refresh()
    assert ck.wait_idle(8000) and len(flow.items) == 2
    flow._show(flow._view(a))
    flow.keep()
    assert not flow._is_open(a) and flow._is_open(b)
    flow._show(flow._view(a))
    assert flow.keep_btn.text() in ("Wieder öffnen", "Reopen")
    flow.keep()
    assert flow._is_open(a)
    b.move_uci, b.move_san = "b8c6", "Nc6"              # der bessere Zug ist schon vorbereitet
    flow._own_of = None
    assert flow._state(a) == "info" and "Nc6" in flow._reason(flow._view(a), flow._check(a))


def test_failed_check_says_so_and_can_be_repeated(tmp_path, monkeypatch):
    win, flow, ck = _flow(tmp_path, monkeypatch, [_own("a", "Pirc A6a", 90)])

    class Broken(FakeEngine):
        def single(self, *a, **k):
            raise RuntimeError("exit code: -9")
    win.proposal_center.engine_factory = Broken
    flow.refresh()
    assert ck.wait_idle(8000)
    flow.refill()
    flow._show(flow._view(flow.items[0]))
    assert flow._state(flow.items[0]) == "fehler" and "-9" not in flow.warn_lbl.text()
    win.proposal_center.engine_factory = FakeEngine
    flow.take()
    assert ck.wait_idle(8000) and flow._state(flow.items[0]) == "vorschlag"


def test_a_good_own_move_is_not_called_a_mistake_and_missing_master_games_are_named(tmp_path, monkeypatch):
    from opening_trainer import finding_check as fc
    a = _own("a", "Pirc A6a", 90)
    win, flow, ck = _flow(tmp_path, monkeypatch, [a])
    monkeypatch.setattr(ck, "want", lambda jobs: None)
    res = {"state": fc.PASS, "why": fc.K_BLUNDER, "old": a.move_uci, "new": a.best_uci, "games": {}, "depth": 24,
           "evals": {a.move_uci: (136, 155), a.best_uci: (261, 281)}, "material": {}, "lines": {}, "settings": {}}
    monkeypatch.setattr(flow, "_check", lambda r: res)
    monkeypatch.setattr(flow, "_proof", lambda *x: "")
    flow.refresh()

    def shown():
        flow._show(flow._view(a))
        return flow.headline.text()
    assert ("ist gut" in shown() or "is good" in shown()) and "Fehler" not in shown() and "mistake" not in shown()
    warn = flow.warn_lbl.text()
    assert "keine Meisterpartie" in warn or "No master games" in warn
    assert "0 " in flow.card_best[1].text()
    res["evals"] = {a.move_uci: (-72, -67), a.best_uci: (84, 80)}
    assert "ist ein Fehler" in shown() or "is a mistake" in shown()


def test_continuation_is_long_and_can_be_played_on_the_board(tmp_path, monkeypatch):
    from opening_trainer import finding_check as fc
    a = _own("a", "Pirc A6a", 90)
    win, flow, ck = _flow(tmp_path, monkeypatch, [a])
    monkeypatch.setattr(ck, "want", lambda jobs: None)
    b, line = chess.Board(a.fen), [a.best_uci]
    b.push_uci(a.best_uci)
    while len(line) < 20:
        line.append(sorted(m.uci() for m in b.legal_moves)[0])
        b.push_uci(line[-1])
    res = {"state": fc.PASS, "why": fc.K_TESTED, "old": a.move_uci, "new": a.best_uci, "games": {}, "depth": 24,
           "evals": {a.move_uci: (-60, -60), a.best_uci: (10, 10)}, "material": {}, "lines": {a.best_uci: line}, "settings": {}}
    monkeypatch.setattr(flow, "_check", lambda r: res)
    monkeypatch.setattr(flow, "_proof", lambda *x: "")
    flow.refresh()
    flow._show(flow._view(a))
    assert flow.cont.text().count("<a ") == 20 and not flow.back_btn.isEnabled()
    for _ in range(3):
        flow.fwd_btn.click()
    c = chess.Board(a.fen)
    for u in line[:3]:
        c.push_uci(u)
    assert flow.board.board.epd() == c.epd() and "<b>" in flow.cont.text()
    flow.refill(soft=True)                              # im Hintergrund kam ein Ergebnis: Brett bleibt stehen
    assert flow.board.board.epd() == c.epd()
    flow.cont.linkActivated.emit("20")
    assert flow.board.board.epd() == b.epd() and not flow.fwd_btn.isEnabled()
    flow.cont.linkActivated.emit("0")
    assert flow.board.board.epd() == chess.Board(a.fen).epd() and len(flow.board._arrows) == 2


def test_short_old_continuations_are_recalculated_last_and_stay_valid(tmp_path, monkeypatch):
    a, b = _own("a", "Pirc A6a", 90), _own("b", "Pirc A6a", 70)
    b.move_uci, b.move_san = "a7a6", "a6"
    win, flow, ck = _flow(tmp_path, monkeypatch, [a, b])
    flow.refresh()
    assert ck.wait_idle(8000)
    old = ck.result(a.fen, a.move_uci)
    assert old.pop("line_plies") == 20
    monkeypatch.setattr(ck, "_next", lambda: None)
    del ck.store.items[ck.key(b.fen, b.move_uci)]
    ck.want([(a.fen, a.move_uci, [a.best_uci]), (b.fen, b.move_uci, [b.best_uci])])
    assert [j[1] for j in ck._queue] == [b.move_uci, a.move_uci] and ck.result(a.fen, a.move_uci) is old
