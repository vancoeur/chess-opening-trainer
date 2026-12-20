"""Namenlose Kapitel (»?«) heißen nach den Angaben IN der Datei; der ECO-Code der Datei gilt.
Dazu: alles, was am alten Namen hing (Seite Weiß/Schwarz, Zurückschreiben, Vorschläge)."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import chess  # noqa: E402

from opening_trainer import opening_id as oid  # noqa: E402
from opening_trainer import revision_changes as rc  # noqa: E402
from opening_trainer.opening_sides import OpeningSides  # noqa: E402
from opening_trainer.pgn_tree_import import import_pgn_text  # noqa: E402

MOVES = "1. d4 Nf6 2. c4 e6 3. g3 d5 4. Bg2 Be7 5. Nf3 *"
KAT = (f'[Event "?"]\n[White "Katalanisch"]\n[Black "?"]\n[ECO "E05/01"]\n\n{MOVES}\n\n'
       f'[Event "?"]\n[White "Katalanisch"]\n[ECO "E05/01"]\n\n1. d4 d5 2. c4 *\n')


def names(text, source=""):
    return [t.name for t in import_pgn_text(text, "white", source)]


def test_unnamed_chapters_use_header_data_and_stay_unique():
    assert names(KAT, "k.pgn") == ["E05/01 · Katalanisch", "E05/01 · Katalanisch (2)"]


def test_generic_players_fall_back_to_the_file_name():
    text = f'[Event "?"]\n[White "Weiss"]\n[Black "Gegner"]\n\n{MOVES}\n'
    assert names(text, "Nimzo gegen d4.pgn") == ["Nimzo gegen d4"]
    assert names(f'[Event "?"]\n[ECO "E05"]\n\n{MOVES}\n', "Kat.pgn") == ["E05 · Kat"]


def test_named_chapters_keep_their_name():
    assert names(f'[Event "Mein Kapitel"]\n[ECO "E05"]\n\n{MOVES}\n', "k.pgn") == ["Mein Kapitel"]


def test_old_name_is_remembered_but_not_written_to_pgn():
    tr = import_pgn_text(KAT, "white", "k.pgn")
    assert [t.headers.get("_legacy_name") for t in tr] == ["?", "? (2)"]
    from opening_trainer.pgn_tree_export import tree_to_game
    assert "_legacy" not in str(tree_to_game(tr[0])) and 'Event "?"' in str(tree_to_game(tr[0]))


def test_file_eco_wins_over_guessing():
    moves = ["d2d4", "d7d5", "c2c4", "e7e6"]                       # sähe aus wie Damengambit
    assert oid.title_for({"ECO": "E05/01"}, moves).startswith("E05 · Catalan")
    assert oid.title_for({}, moves) == oid.eco_title(moves)
    assert oid.title_for({"ECO": "Unsinn"}, moves) == oid.eco_title(moves)
    assert oid.title_for({"ECO": "?"}, moves) == oid.eco_title(moves)
    assert oid.title_for({"ECO": "D30"}, moves) == oid.eco_title(moves)   # passt: genauer Name bleibt


def test_every_catalan_code_yields_a_catalan_title():
    for n in range(0, 10):
        assert "Catalan" in oid.title_for({"ECO": f"E0{n}"}, ["d2d4"])


def test_stored_colour_under_the_old_name_still_applies(tmp_path):
    from opening_trainer.position_schedule_store import PositionScheduleStore as PositionSchedule
    from opening_trainer.repertoire_tree_store import RepertoireTreeStore
    from opening_trainer.schedule_store import ScheduleStore
    from opening_trainer.tree_sync import sync_auto_trees
    p = tmp_path / "k.pgn"
    p.write_text(KAT)
    sides = OpeningSides()
    sides.set_side("k.pgn", "?", "black")
    sides.set_side("k.pgn", "? (2)", "white")
    store = RepertoireTreeStore()
    sync_auto_trees([p], sides, ScheduleStore(), store, PositionSchedule())
    got = {t.name: t.side for t in store.all()}
    assert got == {"E05/01 · Katalanisch": "black", "E05/01 · Katalanisch (2)": "white"}


def test_edited_chapter_with_old_name_is_not_built_twice(tmp_path):
    from opening_trainer.position_schedule_store import PositionScheduleStore as PositionSchedule
    from opening_trainer.repertoire_tree_store import RepertoireTreeStore
    from opening_trainer.schedule_store import ScheduleStore
    from opening_trainer.tree_sync import sync_auto_trees
    p = tmp_path / "k.pgn"
    p.write_text(KAT)
    old = import_pgn_text(KAT, "white")[0]
    old.name = "?"
    old.headers.update({"_edited": "1", "_from_source": "k.pgn"})
    store = RepertoireTreeStore()
    store.add(old)
    sync_auto_trees([p], OpeningSides(), ScheduleStore(), store, PositionSchedule())
    assert sorted(t.name for t in store.all()) == ["?", "E05/01 · Katalanisch (2)"]


def test_writeback_finds_renamed_and_legacy_chapters(tmp_path):
    from opening_trainer.pgn_writeback import locate_chapter, snapshot
    from opening_trainer.tree_sync import tree_move_paths
    tr = import_pgn_text(KAT, "white", "k.pgn")[1]
    for name in (tr.name, "? (2)"):
        start, end = locate_chapter(KAT, name, snapshot(tr), "white", "k.pgn")
        assert "1. d4 d5 2. c4" in KAT[start:end]


def test_proposals_use_the_same_names_as_the_app():
    games = rc.read_games(KAT)
    assert rc.chapter_names(games, "k.pgn")[1] == names(KAT, "k.pgn")
    assert rc.locate_chapters(games, "E05/01 · Katalanisch (2)", ["d2d4", "d7d5"], "k.pgn") == [1]


def test_redteam_hostile_headers():
    from opening_trainer.comments import is_instructional
    # Datei-/Spielername, der nach Lehrmaterial klingt, darf das Kapitel nicht aus dem Üben nehmen
    for src in ("Summary.pgn", "Catalan Quiz.pgn", "Introduction.pgn"):
        n = names(f'[Event "?"]\n\n{MOVES}\n', src)[0]
        assert not is_instructional(n), n
    n = names(f'[Event "?"]\n[White "a\tb"]\n\n{MOVES}\n')[0]
    assert "\t" not in n
    assert len(names(f'[Event "?"]\n[White "{"x" * 500}"]\n\n{MOVES}\n')[0]) <= 90
    assert names(f'[Event "  ?  "]\n[White "?"]\n\n{MOVES}\n') == ["?"]      # nichts da: bleibt »?«
    assert names(f'[Event "?"]\n[ECO "E5"]\n\n{MOVES}\n', "k.pgn") == ["k"]   # kaputter Code ignoriert


def test_redteam_generated_name_never_collides_with_a_real_one():
    text = (f'[Event "E05 · Katalanisch"]\n\n{MOVES}\n\n'
            f'[Event "?"]\n[White "Katalanisch"]\n[ECO "E05"]\n\n1. d4 d5 *\n\n'
            f'[Event "E05 · Katalanisch (2)"]\n\n1. c4 e6 *\n')
    got = names(text, "k.pgn")
    assert len(set(got)) == 3, got
    games = rc.read_games(text)
    assert rc.chapter_names(games, "k.pgn")[1] == got


def test_redteam_named_chapters_keep_their_title_from_the_moves():
    moves = ["d2d4", "d7d5", "c2c4", "e7e6"]
    for h in ({"ECO": "E05", "Event": "Mein Kapitel"}, {"ECO": "E05", "Event": "?", "ChapterName": "X"}):
        assert oid.title_for(h, moves) == oid.eco_title(moves)


def test_redteam_mismatching_code_shows_only_the_family():
    assert oid.title_for({"ECO": "E01"}, ["d2d4", "d7d5"]) == "E01 · Catalan Opening"


def test_redteam_a_repeated_node_id_never_overwrites_a_move(monkeypatch):
    from opening_trainer import repertoire_tree as rt
    tree = rt.RepertoireTree.new("x", "white")
    ids = iter(["aaaa", "bbbb", "aaaa", "cccc"])
    monkeypatch.setattr(rt, "_new_id", lambda: next(ids))
    a = tree.add_child(tree.root_id, "e2e4")
    b = tree.add_child(a.id, "e7e5")
    tree.add_child(b.id, "g1f3")
    assert sorted(n.move_uci for n in tree.nodes.values() if n.move_uci) == ["e2e4", "e7e5", "g1f3"]
