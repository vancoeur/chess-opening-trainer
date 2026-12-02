from opening_trainer.theory_table import book_line, book_path, group_by_chapter, numbered


def test_book_path_drops_black_numbers_after_white_move():
    assert book_path("1.e4 1…c5 2.c3 2…d5 3.exd5") == "1.e4 c5 2.c3 d5 3.exd5"


def test_book_path_keeps_number_of_leading_black_move():
    assert book_path("5…Bg4 6.Nf3 6…e6") == "5…Bg4 6.Nf3 e6"
    assert book_path("") == ""


def test_numbered_and_book_line():
    assert numbered(5, "Nf3", True) == "5.Nf3"
    assert numbered(5, "Bg4", False) == "5…Bg4"
    assert numbered(5, "", True) == "—"
    assert book_line("1.e4 1…c5 2.c3", 2, "d5", False) == "1.e4 c5 2.c3 d5"
    assert book_line("1.e4 1…e5", 2, "Qh5", True) == "1.e4 e5 2.Qh5"
    assert book_line("", 1, "e4", True) == "1.e4"
    assert book_line("1.e4", 1, "", False) == "1.e4"


def test_group_by_chapter_orders_by_importance_then_first_seen():
    rows = [("A", 0, 1), ("B", 2, 2), ("A", 1, 3), ("C", 2, 4), ("B", 0, 5)]
    g = group_by_chapter(rows, chapter=lambda r: r[0], rank=lambda r: r[1], sort_key=lambda r: r[1])
    assert [c for c, _ in g] == ["B", "C", "A"]
    assert [r[2] for r in g[0][1]] == [2, 5]          # innerhalb: wichtigste zuerst
    assert [r[2] for r in g[2][1]] == [3, 1]


def test_group_by_chapter_ascending_and_stable():
    rows = [("A", 0, 1), ("A", 0, 2), ("A", 0, 3)]
    g = group_by_chapter(rows, chapter=lambda r: r[0], rank=lambda r: r[1], sort_key=lambda r: r[1],
                         descending=False)
    assert [r[2] for r in g[0][1]] == [1, 2, 3]
