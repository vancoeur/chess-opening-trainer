"""Editor-Änderung wird in die PGN-Datei zurückgeschrieben — nur das eine Kapitel,
mit Sicherung; bei Unklarheit wird NICHT geschrieben (Entscheidung B6)."""
import pytest
from opening_trainer.pgn_tree_import import import_pgn_text
from opening_trainer.pgn_writeback import WritebackError, snapshot, write_chapter_back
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
    before = snapshot(tr)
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
    before = snapshot(tr)
    node = [n for n in tr.nodes.values() if n.move_uci == "c8f5"][0]
    node.comment = "Plan: Bf5, e6, c5"
    write_chapter_back(f, before, tr, tmp_path / "bak")
    assert "Plan: Bf5, e6, c5" in f.read_text()


def test_refuses_when_file_changed_meanwhile(tmp_path):
    f, trees = _setup(tmp_path)
    tr = trees[1]
    before = snapshot(tr)
    f.write_text(PGN.replace("3. Nc3 dxe4", "3. Nd2 dxe4"))       # Datei woanders geändert
    tr.add_child(tr.root_id, "d2d4")
    with pytest.raises(WritebackError):
        write_chapter_back(f, before, tr, tmp_path / "bak")
    assert "Nd2" in f.read_text()                                 # nichts überschrieben


def test_refuses_when_chapter_has_unreadable_parts(tmp_path):
    bad = PGN.replace("3. Nc3 dxe4 *", "3. Nc3 dxe4 4. Qxz9 *")
    f, trees = _setup(tmp_path, bad)
    tr = [t for t in trees if t.name == "Caro Classical"][0]
    before = snapshot(tr)
    tr.add_child(tr.root_id, "d2d4")
    with pytest.raises(WritebackError):
        write_chapter_back(f, before, tr, tmp_path / "bak")
    assert f.read_text() == bad


def test_refuses_when_chapter_has_illegal_move(tmp_path):
    bad = PGN.replace("3. Nc3 dxe4 *", "3. Nc3 dxe4 4. Qd5 *")
    f, trees = _setup(tmp_path, bad)
    tr = [t for t in trees if t.name == "Caro Classical"][0]
    before = snapshot(tr)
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
    before = snapshot(tr)
    tr.add_child(tr.root_id, "d2d4")
    with pytest.raises(WritebackError, match="vor einer Nebenvariante"):
        write_chapter_back(f, before, tr, tmp_path / "bak")
    assert f.read_text() == text


@pytest.mark.parametrize("old,new", [("{ Plan: Bf5 }", "{ Plan: Bf5 } $1"), ("3. e5 Bf5", "3. e5 { von außen } Bf5"),
                                     ('[Annotator "A"]', '[Annotator "B"]'), ("3. e5 Bf5", "3. e5 $1 Bf5")])
def test_additions_made_outside_the_app_are_never_overwritten(tmp_path, old, new):
    """Redteam 2026-12-18: Kommentar/Zeichen aus ChessBase ging still verloren."""
    f, trees = _setup(tmp_path)
    tr = trees[0]
    before = snapshot(tr)
    tr.root.comment = "neu"
    f.write_text(PGN.replace(old, new, 1), encoding="utf-8")
    text = f.read_text(encoding="utf-8")
    with pytest.raises(WritebackError, match="außerhalb der App"):
        write_chapter_back(f, before, tr, tmp_path / "bak")
    assert f.read_text(encoding="utf-8") == text
    # eine Änderung in einem ANDEREN Kapitel stört nicht und bleibt erhalten
    f.write_text(PGN.replace("3. Nc3 dxe4", "3. Nc3 { fremd } dxe4"), encoding="utf-8")
    write_chapter_back(f, before, tr, tmp_path / "bak")
    assert "fremd" in f.read_text(encoding="utf-8")


def test_backups_are_never_overwritten_and_line_ends_stay(tmp_path):
    f, trees = _setup(tmp_path)
    f.write_bytes(PGN.replace("\n", "\r\n").encode())
    tr, seen = trees[0], []
    for k in range(3):
        before = snapshot(tr)
        seen.append(f.read_bytes())
        tr.root.comment = f"Stand {k}"
        res = write_chapter_back(f, before, tr, tmp_path / "bak")
        assert open(res["backup"], "rb").read() == seen[-1]
    assert len(list((tmp_path / "bak").iterdir())) == 3
    assert f.read_bytes().count(b"\r\n") == f.read_bytes().count(b"\n")


def test_a_move_listed_twice_keeps_both_comments_and_both_continuations():
    from opening_trainer.pgn_tree_import import import_pgn_text
    t = import_pgn_text('[Event "X"]\n\n1. e4 e5 (1... c5 { erster } 2. Nf3) (1... c5 $5 { zweiter } 2. Nc3) *', "black", "x")[0]
    e4 = t.nodes[t.root.children_ids[0]]
    c5 = t.child_with_move(e4.id, "c7c5")
    assert c5.comment == "erster zweiter" and c5.nags == [5]
    assert [t.nodes[c].move_uci for c in c5.children_ids] == ["g1f3", "b1c3"]
