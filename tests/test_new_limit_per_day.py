"""Neue Stellungen: höchstens NEW_PER_DAY (Achim 2026-12-07: 5) je Seite je TAG
(nicht je Übungsrunde). Abnahme-Liste Satz 9."""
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



def test_app_default_is_five_new_per_side_per_day():
    """Satz 9: Ohne ausdrückliche Grenze (so ruft die App auf) kommen je Seite
    höchstens 5 neue am Tag — Weiß und Schwarz getrennt, auch in Runde 2 keine weiteren."""
    import chess
    from opening_trainer.position_schedule_store import NEW_PER_DAY
    from opening_trainer.repertoire_tree import RepertoireTree, WHITE, BLACK
    from opening_trainer.tree_session import build_user_position_index, due_drill_items
    assert NEW_PER_DAY == 5
    today = date(2026, 12, 7)
    white = RepertoireTree.new("w", WHITE)               # 1.e4 + 7 schwarze Antworten mit eigenem Zug
    e4 = white.add_child(white.root_id, "e2e4").id
    for a, b in [("e7e5", "g1f3"), ("c7c5", "g1f3"), ("c7c6", "d2d4"), ("e7e6", "d2d4"),
                 ("d7d6", "d2d4"), ("g7g6", "d2d4"), ("d7d5", "e4d5")]:
        white.add_child(white.add_child(e4, a).id, b)
    black = RepertoireTree.new("b", BLACK)               # 7 weiße Eröffnungszüge mit eigener Antwort
    for a, b in [("e2e4", "c7c6"), ("d2d4", "g8f6"), ("c2c4", "e7e5"), ("g1f3", "d7d5"),
                 ("b2b3", "e7e5"), ("g2g3", "d7d5"), ("f2f4", "d7d5")]:
        black.add_child(black.add_child(black.root_id, a).id, b)
    st = PositionScheduleStore()
    for side, t in ((chess.WHITE, white), (chess.BLACK, black)):
        assert len(build_user_position_index([t], side)) > 5
        first = due_drill_items([t], side, st, today)
        assert len(first) == 5, side
        index = build_user_position_index([t], side)
        for epd, item in index.items():
            if item in first:
                st.set_card(epd, review(st.card_for(epd), True, today))
        assert due_drill_items([t], side, st, today) == []      # Runde 2: keine weiteren neuen
