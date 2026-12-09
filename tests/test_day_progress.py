from datetime import date, timedelta

from opening_trainer.day_progress import DayProgress

D = date(2026, 12, 9)


def test_roundtrip_same_day(tmp_path):
    p = tmp_path / "day_progress.json"
    dp = DayProgress.load(p, D)
    assert dp.practised == 0 and dp.pending_recall == []
    dp.add_practised(3)
    dp.add_recall("a")
    dp.add_recall("b")
    dp.add_recall("a")                     # doppelt -> einmal
    dp.save()
    back = DayProgress.load(p, D)
    assert back.practised == 3 and back.pending_recall == ["a", "b"]
    back.recall_done("a")
    back.recall_done("zzz")                # unbekannt: kein Fehler
    back.save()
    assert DayProgress.load(p, D).pending_recall == ["b"]


def test_other_day_starts_empty(tmp_path):
    p = tmp_path / "day_progress.json"
    dp = DayProgress.load(p, D)
    dp.add_practised(5)
    dp.add_recall("a")
    dp.save()
    nxt = DayProgress.load(p, D + timedelta(days=1))
    assert nxt.practised == 0 and nxt.pending_recall == []


def test_broken_file_is_ignored(tmp_path):
    p = tmp_path / "day_progress.json"
    p.write_text("{kaputt", encoding="utf-8")
    assert DayProgress.load(p, D).practised == 0
    p.write_text('{"date": "2026-12-09", "practised": "x", "pending_recall": [1, "e"]}', encoding="utf-8")
    dp = DayProgress.load(p, D)
    assert dp.practised == 0 and dp.pending_recall == ["e"]
