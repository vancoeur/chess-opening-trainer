"""Phase A (Auftrag 2): strenger PGN-Validierungsmodus + fixierte python-chess-Version."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import chess  # noqa: E402

from opening_trainer import pgn_errors as pe  # noqa: E402

EXPECTED_CHESS_VERSION = "1.11.2"


def test_python_chess_version_is_pinned():
    # Die PGN-Fehler-Erholung (pgn_errors._TracingBuilder) ist gegen genau diese
    # Version geprüft. Schlägt dieser Test an: docs/ABHAENGIGKEITEN.md befolgen.
    assert chess.__version__ == EXPECTED_CHESS_VERSION


def test_requirements_pin_matches():
    from pathlib import Path
    req = Path(__file__).resolve().parent.parent / "requirements.txt"
    assert f"chess=={EXPECTED_CHESS_VERSION}" in req.read_text()


def _issue(file, kind, chapter="K"):
    return pe.PgnIssue(file=file, chapter=chapter, kind=kind)


def test_strict_mode_blocks_any_import_error():
    issues = [_issue("a.pgn", pe.ILLEGAL_MOVE), _issue("b.pgn", pe.EMPTY_CHAPTER)]
    status = {s.file: s.released for s in pe.theory_release(issues, ["a.pgn", "b.pgn", "c.pgn"])}
    assert status == {"a.pgn": False, "b.pgn": False, "c.pgn": True}
    assert pe.theory_analysis_allowed(issues, ["a.pgn", "b.pgn", "c.pgn"]) is False


def test_lenient_mode_only_blocks_whole_file_problems():
    issues = [_issue("a.pgn", pe.ILLEGAL_MOVE), _issue("b.pgn", pe.UNREADABLE_FILE, "")]
    status = {s.file: s.released for s in pe.theory_release(issues, ["a.pgn", "b.pgn"], strict=False)}
    assert status == {"a.pgn": True, "b.pgn": False}


def test_clean_sources_are_released_and_empty_set_is_not():
    assert pe.theory_analysis_allowed([], ["a.pgn"]) is True
    assert pe.theory_analysis_allowed([], []) is False


def test_missing_source_and_orphan_issue_block():
    issues = [_issue("weg.pgn", pe.MISSING_SOURCE, ""), _issue("", pe.OTHER, "")]
    status = pe.theory_release(issues, ["a.pgn"])
    assert [(s.file, s.released) for s in status] == [("a.pgn", True), ("weg.pgn", False), ("", False)]
    assert pe.theory_analysis_allowed(issues, ["a.pgn"], strict=False) is False


def test_ui_reports_release_status(tmp_path, monkeypatch):
    from tests.test_analysis_cache import _win_with_line
    mw, win = _win_with_line(tmp_path, monkeypatch, '[Event "A"]\n\n1. e4 e5 (1... c5 2. Ke3) 2. Nf3 *\n')
    monkeypatch.setattr(win, "_strict_pgn", lambda: True)   # echte QSettings nicht anfassen
    allowed, status = win._theory_release()
    assert allowed is False and [s.file for s in status if not s.released] == ["W.pgn"]
    win._show_pgn_protocol()
    assert "✗" in win._pgn_release_text and "W.pgn" in win._pgn_release_text
    win._pgn_protocol_dialog.close()
    monkeypatch.setattr(win, "_strict_pgn", lambda: False)   # tolerant: verkürzte Variante ok
    assert win._theory_release()[0] is True


def test_ui_release_granted_for_clean_file(tmp_path, monkeypatch):
    from tests.test_analysis_cache import _win_with_line
    mw, win = _win_with_line(tmp_path, monkeypatch, '[Event "A"]\n\n1. e4 e5 2. Nf3 *\n')
    monkeypatch.setattr(win, "_strict_pgn", lambda: True)
    assert win._theory_release()[0] is True
    assert "✓" in win._theory_release_text()
