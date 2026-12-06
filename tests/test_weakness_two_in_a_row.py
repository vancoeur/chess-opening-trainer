"""Schwäche erledigt nach 2× richtig IN FOLGE (Entscheidung 2026-12-06)."""
from opening_trainer.stats_store import StatsStore


def _ev(st, ok, ts):
    st.add_event(source_name="", line_name="L", fen_before="fen", expected_san="d4",
                 played_san="d4" if ok else "c4", correct=ok, timestamp=ts)


def test_many_misses_cleared_by_two_rights_in_a_row():
    st = StatsStore()
    for i in range(4):
        _ev(st, False, f"2026-12-06T10:0{i}:00")
    _ev(st, True, "2026-12-06T10:05:00")
    assert st.error_positions_for_epd("fen") or st.error_positions_for_line(source_name="", line_name="L")
    _ev(st, True, "2026-12-06T10:06:00")
    assert st.error_positions_for_line(source_name="", line_name="L") == []


def test_miss_between_rights_restarts_count():
    st = StatsStore()
    _ev(st, False, "2026-12-06T10:00:00")
    _ev(st, True, "2026-12-06T10:01:00")
    _ev(st, False, "2026-12-06T10:02:00")
    _ev(st, True, "2026-12-06T10:03:00")
    assert len(st.error_positions_for_line(source_name="", line_name="L")) == 1
