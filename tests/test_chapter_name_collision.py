"""Zwei Dateien mit gleichnamigen Kapiteln (»?«) dürfen NIE die Überschrift des anderen bekommen.
Anlass (2026-12-12): Katalanisch-Datei stand unter »Nimzo-Indisch«, weil beide Kapitel »?« hießen."""
import os
import re
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6 import QtWidgets  # noqa: E402

NIMZO = '[Event "?"]\n[White "Studie"]\n\n1. d4 Nf6 2. c4 e6 3. Nc3 Bb4 4. a3 Bxc3+ 5. bxc3 *\n'
CATALAN = '[Event "?"]\n[White "Studie"]\n\n1. d4 Nf6 2. c4 e6 3. g3 d5 4. Bg2 Be7 5. Nf3 *\n'


def _win(tmp_path, monkeypatch):
    import qt_app.main_window as mw
    _app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    data = tmp_path / "data"
    data.mkdir()
    monkeypatch.setattr(mw, "data_dir", lambda: data)
    for n in ("information", "warning", "critical", "question"):
        monkeypatch.setattr(QtWidgets.QMessageBox, n, staticmethod(lambda *a, **k: QtWidgets.QMessageBox.Ok))
    win = mw.MainWindow()
    for name, text in (("A-Nimzo.pgn", NIMZO), ("B-Katalanisch.pgn", CATALAN)):
        p = tmp_path / name
        p.write_text(text)
        win._add_pgn_source(str(p))
        win._assign_side_for_file(name, "white")
    trees = {tr.headers["_source"]: tr for tr in win.tree_store.all()}
    return win, trees["A-Nimzo.pgn"], trees["B-Katalanisch.pgn"]


def test_each_tree_gets_its_own_title(tmp_path, monkeypatch):
    win, nimzo, catalan = _win(tmp_path, monkeypatch)
    assert nimzo.name == catalan.name == "Studie"
    for fn in (win._tname, win._tname_unique):
        assert "Nimzo" in fn(nimzo) and "Catalan" in fn(catalan)
    assert "3.g3" in win._chapter_moves_text(catalan)


def test_an_ambiguous_name_is_never_guessed(tmp_path, monkeypatch):
    win, _n, _c = _win(tmp_path, monkeypatch)
    for fn in (win._tname, win._tname_unique):
        assert "Nimzo" not in fn("Studie") and "Catalan" not in fn("Studie")


def test_theory_report_of_one_file_uses_that_files_title(tmp_path, monkeypatch):
    from opening_trainer import theory as th
    win, _n, catalan = _win(tmp_path, monkeypatch)
    win._open_theory()
    page = win.theory_page
    plan = th.build_plan([catalan], True)
    page.report = th.TheoryReport(
        state=th.STATE_DONE, progress=th.Progress(total=plan.total),
        positions=[th._position_entry(t, None) for t in plan.tasks],
        sources=[{"file": "B-Katalanisch.pgn"}])
    assert "Catalan" in page._ch("Studie") and "Nimzo" not in page._ch("Studie")


def test_theory_groups_stay_apart_when_both_files_are_analysed(tmp_path, monkeypatch):
    from opening_trainer import theory as th
    win, nimzo, catalan = _win(tmp_path, monkeypatch)
    win._open_theory()
    page = win.theory_page
    plan = th.build_plan([nimzo, catalan], True)
    page.report = th.TheoryReport(
        state=th.STATE_DONE, progress=th.Progress(total=plan.total),
        positions=[th._position_entry(t, None) for t in plan.tasks],
        sources=[{"file": "A-Nimzo.pgn"}, {"file": "B-Katalanisch.pgn"}])
    keys = {}
    for t in plan.tasks:
        for o in t.occurrences:
            row = th.EndpointResult.__new__(th.EndpointResult)
            object.__setattr__(row, "chapter", o.chapter)
            object.__setattr__(row, "position_key", t.key)
            object.__setattr__(row, "path", o.path)
            keys[o.path] = page._group_key(row)
    nim = next(v for p, v in keys.items() if "3.Nc3" in p)
    cat = next(v for p, v in keys.items() if "3.g3" in p)
    assert nim != cat
    assert "Nimzo" in page._group_title(nim) and "Catalan" in page._group_title(cat)


def test_no_caller_looks_a_title_up_by_bare_name():
    """Wächter: in der Oberfläche darf kein Titel über ``irgendwas.name`` / ``["name"]``
    gesucht werden — immer den Baum selbst übergeben."""
    bad = re.compile(r"(_tname|_tname_unique|_tname_drill|_chapter_moves_text)\(\s*[\w.]+?(\.name\b|\[\"(name|source|line)\"\])")
    hits = []
    for f in (Path(__file__).parents[1] / "qt_app").glob("*.py"):
        for no, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
            if bad.search(line):
                hits.append(f"{f.name}:{no}: {line.strip()}")
    assert hits == []
