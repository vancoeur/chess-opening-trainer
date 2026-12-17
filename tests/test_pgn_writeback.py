"""Editor-Änderung wird in die PGN-Datei zurückgeschrieben — nur das eine Kapitel,
mit Sicherung; bei Unklarheit wird NICHT geschrieben (Entscheidung B6)."""
import pytest
from opening_trainer.pgn_tree_import import import_pgn_text
from opening_trainer.pgn_writeback import WritebackError, write_chapter_back
from opening_trainer.tree_sync import tree_move_paths

PGN = ('[Event "Caro Advance"]\n[Annotator "A"]\n\n1. e4 c6 2. d4 d5 3. e5 Bf5 { Plan: Bf5 } *\n\n'
       '[Event "Caro Classical"]\n\n1. e4 c6 2. d4 d5 3. Nc3 dxe4 *\n\n'
       '[Event "Caro Panov"]\n\n1. e4 c6 2. d4 d5 3. exd5 cxd5 4. c4 *\n')


def _setup(tmp_path, text=PGN):
    f = tmp_path / "Schwarz - Caro.pgn"
    f.write_text(text, encoding="utf-8")
    trees = import_pgn_text(text, "black")
    return f, trees


def test_only_the_edited_chapter_changes(tmp_path):
    f, trees = _setup(tmp_path)
    tr = trees[1]                                    # Classical
    before = tree_move_paths(tr)
    node = [n for n in tr.nodes.values() if n.move_uci == "d5e4"][0]
    tr.add_child(node.id, "c3e4")                    # 4.Nxe4 ergänzt
    res = write_chapter_back(f, before, tr, tmp_path / "bak")
    new = f.read_text()
    assert "Nxe4" in new
    # die anderen beiden Kapitel sind Zeichen für Zeichen gleich
    assert '[Event "Caro Advance"]\n[Annotator "A"]\n\n1. e4 c6 2. d4 d5 3. e5 Bf5 { Plan: Bf5 } *' in new
    assert '[Event "Caro Panov"]\n\n1. e4 c6 2. d4 d5 3. exd5 cxd5 4. c4 *' in new
    # Sicherung = alter Stand
    assert (tmp_path / "bak").exists() and open(res["backup"]).read() == PGN
    again = import_pgn_text(new, "black")
    assert [t.name for t in again] == ["Caro Advance", "Caro Classical", "Caro Panov"]
    assert tree_move_paths(again[1]) == tree_move_paths(tr)


def test_comment_change_is_written(tmp_path):
    f, trees = _setup(tmp_path)
    tr = trees[0]
    before = tree_move_paths(tr)
    node = [n for n in tr.nodes.values() if n.move_uci == "c8f5"][0]
    node.comment = "Plan: Bf5, e6, c5"
    write_chapter_back(f, before, tr, tmp_path / "bak")
    assert "Plan: Bf5, e6, c5" in f.read_text()


def test_refuses_when_file_changed_meanwhile(tmp_path):
    f, trees = _setup(tmp_path)
    tr = trees[1]
    before = tree_move_paths(tr)
    f.write_text(PGN.replace("3. Nc3 dxe4", "3. Nd2 dxe4"))       # Datei woanders geändert
    tr.add_child(tr.root_id, "d2d4")
    with pytest.raises(WritebackError):
        write_chapter_back(f, before, tr, tmp_path / "bak")
    assert "Nd2" in f.read_text()                                 # nichts überschrieben


def test_refuses_when_chapter_has_unreadable_parts(tmp_path):
    bad = PGN.replace("3. Nc3 dxe4 *", "3. Nc3 dxe4 4. Qxz9 *")
    f, trees = _setup(tmp_path, bad)
    tr = [t for t in trees if t.name == "Caro Classical"][0]
    before = tree_move_paths(tr)
    tr.add_child(tr.root_id, "d2d4")
    with pytest.raises(WritebackError):
        write_chapter_back(f, before, tr, tmp_path / "bak")
    assert f.read_text() == bad


def test_refuses_when_chapter_has_illegal_move(tmp_path):
    bad = PGN.replace("3. Nc3 dxe4 *", "3. Nc3 dxe4 4. Qd5 *")
    f, trees = _setup(tmp_path, bad)
    tr = [t for t in trees if t.name == "Caro Classical"][0]
    before = tree_move_paths(tr)
    tr.add_child(tr.root_id, "d2d4")
    with pytest.raises(WritebackError):
        write_chapter_back(f, before, tr, tmp_path / "bak")
    assert f.read_text() == bad


def test_nags_and_castling_are_no_unknown_tokens():
    from opening_trainer.pgn_writeback import unknown_tokens
    txt = '[Event "x"]\n\n1. e4 $1 e5 2. Nf3!? Nc6 3. Bc4 Bc5 4. O-O Nf6 5. d3 d6 (5... O-O) *\n'
    tr = import_pgn_text(txt, "white")[0]
    assert unknown_tokens(txt, tr) == []


def test_refuses_when_a_comment_stands_before_a_variation(tmp_path):
    # ChessBase schreibt so etwas: ( {Idee} 3...dxe4 ) — der Baum kennt diesen Kommentar nicht,
    # beim Zurückschreiben ginge er still verloren (Redteam 2026-12-17, B2)
    text = PGN.replace("3. Nc3 dxe4 *", "3. Nc3 dxe4 ( { Idee: } 3... g6 ) *")
    f, trees = _setup(tmp_path, text)
    tr = [t for t in trees if t.name == "Caro Classical"][0]
    before = tree_move_paths(tr)
    tr.add_child(tr.root_id, "d2d4")
    with pytest.raises(WritebackError, match="vor einer Nebenvariante"):
        write_chapter_back(f, before, tr, tmp_path / "bak")
    assert f.read_text() == text
