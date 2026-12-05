"""Ein einzelner kaputter Eintrag darf beim Start nie den ganzen Speicher löschen.

Regression (Red-Team 2026-12-05): ``"reps": "4x"`` in EINER Karte ließ
``PositionScheduleStore.load`` still einen LEEREN Lernplan liefern, den der Start
sofort zurückschrieb — alle Wiederholungen weg, keine Kopie, keine Meldung.
Jetzt: kaputter Eintrag wird übersprungen, der Rest bleibt, eine »….defekt«-Kopie
liegt daneben und ``damaged`` ist gesetzt (die App meldet es beim Start).
"""
import json
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from opening_trainer.atomic_io import keep_damaged_copy  # noqa: E402
from opening_trainer.line_notes import LineNotes  # noqa: E402
from opening_trainer.opening_sides import OpeningSides  # noqa: E402
from opening_trainer.position_schedule_store import PositionScheduleStore  # noqa: E402
from opening_trainer.repertoire_store import RepertoireStore  # noqa: E402
from opening_trainer.repertoire_tree_store import RepertoireTreeStore  # noqa: E402
from opening_trainer.schedule_store import ScheduleStore  # noqa: E402
from opening_trainer.settings_store import SettingsStore  # noqa: E402


def _card(epd, **kw):
    c = {"epd": epd, "interval_days": 3, "ease": 2.5, "due": "2026-12-01", "reps": 2,
         "last_reviewed": "2026-11-28"}
    c.update(kw)
    return c


def test_one_broken_card_keeps_all_others(tmp_path):
    f = tmp_path / "position_schedule.json"
    cards = [_card(f"pos{i}") for i in range(5)]
    cards[2]["reps"] = "4x"
    original = json.dumps({"cards": cards})
    f.write_text(original, encoding="utf-8")

    store = PositionScheduleStore.load(f)
    assert sorted(store.cards) == ["pos0", "pos1", "pos3", "pos4"]
    assert store.damaged
    assert (tmp_path / "position_schedule.json.defekt").read_text(encoding="utf-8") == original


def test_nan_ease_is_dropped_and_out_of_range_values_are_clamped(tmp_path):
    f = tmp_path / "position_schedule.json"
    f.write_text('{"cards": [{"epd": "a", "ease": NaN}, '
                 '{"epd": "b", "ease": 0.1, "interval_days": 999999, "reps": -3}]}')
    store = PositionScheduleStore.load(f)
    assert "a" not in store.cards
    b = store.cards["b"]
    assert b.ease == 1.3 and b.interval_days == 3650 and b.reps == 0


def test_healthy_file_leaves_no_copy_and_no_flag(tmp_path):
    f = tmp_path / "position_schedule.json"
    f.write_text(json.dumps({"cards": [_card("x")]}))
    store = PositionScheduleStore.load(f)
    assert not store.damaged
    assert not list(tmp_path.glob("*.defekt*"))


def test_missing_file_is_not_damage(tmp_path):
    assert not PositionScheduleStore.load(tmp_path / "nope.json").damaged


def test_line_schedule_skips_single_entry(tmp_path):
    f = tmp_path / "schedule.json"
    good = {"source_name": "s", "line_name": "a", "reps": 1}
    f.write_text(json.dumps({"cards": [good, {"line_name": "ohne Quelle"}]}))
    store = ScheduleStore.load(f)
    assert list(store.cards) == [("s", "a")] and store.damaged


def test_cards_not_a_list_counts_as_damage(tmp_path):
    f = tmp_path / "position_schedule.json"
    f.write_text('{"cards": "kaputt"}')
    store = PositionScheduleStore.load(f)
    assert store.cards == {} and store.damaged
    assert (tmp_path / "position_schedule.json.defekt").exists()


def test_broken_tree_skipped_others_kept(tmp_path):
    f = tmp_path / "repertoire_trees.json"
    good = {"id": "t1", "name": "Gut", "side": "white", "root_id": "r",
            "nodes": [{"id": "r", "move_uci": None, "parent_id": None, "children_ids": []}]}
    bad = {"id": "t2", "name": "Kaputt", "root_id": "fehlt", "nodes": []}
    f.write_text(json.dumps({"trees": [good, bad, "kein Objekt"]}))
    store = RepertoireTreeStore.load(f)
    assert list(store.trees) == ["t1"] and store.damaged


def test_sides_and_notes_skip_single_entries(tmp_path):
    s = tmp_path / "opening_sides.json"
    s.write_text(json.dumps({"sides": [{"source_name": "a", "line_name": "b", "side": "white"},
                                       {"side": "black"}, 7]}))
    sides = OpeningSides.load(s)
    assert len(sides.sides) == 1 and sides.damaged
    n = tmp_path / "line_notes.json"
    n.write_text(json.dumps({"notes": [{"source_name": "a", "line_name": "b", "note": "Plan"},
                                       {"note": "ohne Schlüssel"}]}))
    notes = LineNotes.load(n)
    assert len(notes.notes) == 1 and notes.damaged


def test_repertoire_json_in_wrong_encoding_does_not_crash(tmp_path):
    f = tmp_path / "repertoire.json"
    f.write_bytes('{"categories": [{"name": "Königsindisch"}]}'.encode("latin-1"))
    store = RepertoireStore.load(f)
    assert store.damaged and (tmp_path / "repertoire.json.defekt").exists()
    f.write_text('{"categories": "abc"}')
    assert RepertoireStore.load(f).damaged


def test_settings_with_wrong_shape_is_reported(tmp_path):
    f = tmp_path / "settings.json"
    f.write_text('{"pgn_sources": "/eine/Datei.pgn"}')
    store = SettingsStore.load(f)
    assert store.damaged and store.settings.pgn_sources == ()


def test_older_damaged_copy_is_never_overwritten(tmp_path):
    f = tmp_path / "x.json"
    f.write_text("alt")
    keep_damaged_copy(f)
    keep_damaged_copy(f)                       # gleicher Inhalt: keine zweite Kopie
    f.write_text("neu")
    keep_damaged_copy(f)
    assert (tmp_path / "x.json.defekt").read_text() == "neu"
    older = [p for p in tmp_path.glob("x.json.defekt-*")]
    assert len(older) == 1 and older[0].read_text() == "alt"


def test_app_start_keeps_plan_and_reports_damage(tmp_path, monkeypatch):
    from PySide6 import QtWidgets
    QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    import qt_app.main_window as mw
    data = tmp_path / "data"
    data.mkdir()
    cards = [_card(f"pos{i}") for i in range(5)]
    cards[0]["reps"] = "4x"
    (data / "position_schedule.json").write_text(json.dumps({"cards": cards}))
    from opening_trainer.migration_v2 import MARKER_NAME
    (data / MARKER_NAME).write_text("ok")      # wie bei jeder bestehenden Installation
    monkeypatch.setattr(mw, "data_dir", lambda: data)
    win = mw.MainWindow()
    try:
        assert win._damaged_files == ["position_schedule.json"]
        saved = PositionScheduleStore.load(data / "position_schedule.json")
        assert len(saved.cards) == 4              # nicht 0 wie vorher
        assert (data / "position_schedule.json.defekt").exists()
    finally:
        win._stop_all_threads()
        win.deleteLater()
