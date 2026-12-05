from opening_trainer.catalog import picker_entries


def test_sorted_by_text_eco_first():
    got = picker_entries([("C54 · Italian", 1), ("B19 · Caro-Kann", 2), ("a00 · x", 3)])
    assert [t for t, _ in got] == ["a00 · x", "B19 · Caro-Kann", "C54 · Italian"]
    assert [v for _, v in got] == [3, 2, 1]


def test_identical_texts_get_numbers_and_stay_distinct():
    got = picker_entries([("B26 · Closed", "a"), ("B26 · Closed", "b"), ("B26 · Closed", "c")])
    assert [t for t, _ in got] == ["B26 · Closed", "B26 · Closed (2)", "B26 · Closed (3)"]
    assert [v for _, v in got] == ["a", "b", "c"]      # stabile Reihenfolge
    assert len({t for t, _ in got}) == 3


def test_empty():
    assert picker_entries([]) == []
