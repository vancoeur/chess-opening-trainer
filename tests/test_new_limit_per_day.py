"""Neue Stellungen: höchstens 10 je Seite je TAG (nicht je Übungsrunde)."""
from datetime import date, timedelta
from opening_trainer.position_schedule_store import PositionScheduleStore
from opening_trainer.scheduler import review


def test_second_round_same_day_brings_no_extra_new():
    today = date(2026, 12, 6)
    st = PositionScheduleStore()
    book = [f"epd{i}" for i in range(30)]
    first = st.due_positions(book, today, new_limit=10)
    assert len(first) == 10
    for epd in first:                                  # alle 10 heute gelernt
        st.set_card(epd, review(st.card_for(epd), True, today))
    assert st.due_positions(book, today, new_limit=10) == []
    # am nächsten Tag wieder 10 neue (plus Wiederholungen der ersten 10)
    nxt = st.due_positions(book, today + timedelta(days=1), new_limit=10)
    assert len([e for e in nxt if e not in first]) == 10


def test_partial_round_leaves_rest_of_quota():
    today = date(2026, 12, 6)
    st = PositionScheduleStore()
    book = [f"epd{i}" for i in range(30)]
    for epd in book[:4]:
        st.set_card(epd, review(st.card_for(epd), True, today))
    news = [e for e in st.due_positions(book, today, new_limit=10) if e not in book[:4]]
    assert len(news) == 6


def test_introduced_survives_save_and_load(tmp_path):
    today = date(2026, 12, 6)
    st = PositionScheduleStore()
    st.set_card("a", review(st.card_for("a"), False, today))
    st.set_card("a", review(st.card_for("a"), True, today))   # zweite Wiederholung: Tag bleibt
    p = tmp_path / "s.json"; st.save(p)
    assert PositionScheduleStore.load(p).card_for("a").introduced == "2026-12-06"
