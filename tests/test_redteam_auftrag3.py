"""Entwicklungsauftrag 3, Abschnitt 2: Red-Team-Nachprüfung der Engine-Infrastruktur.
Jeder Test belegt einen Befund (vorher fehlerhaft/fehlend -> jetzt behoben)."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import chess  # noqa: E402
import chess.engine  # noqa: E402

from opening_trainer import engine_analysis as ea  # noqa: E402
from opening_trainer.analysis_cache import AnalysisCache  # noqa: E402
from opening_trainer.engine_config import DEFAULT_PROFILES, EngineSettings  # noqa: E402
from tests.test_engine_infra import MultiPVEngine  # noqa: E402

LIM = chess.engine.Limit(depth=20)


# --- MultiPV-Vollständigkeit, besonders bei Matt ---------------------------

def test_mate_line_below_requested_depth_is_incomplete():
    # Befund: früher galt jede Mattlinie als vollständig, auch bei zu geringer Tiefe.
    info = {"score": chess.engine.PovScore(chess.engine.Mate(2), chess.WHITE),
            "pv": [chess.Move.from_uci("e2e4")], "depth": 7}
    assert ea._info_complete(info, 20) is False
    assert ea._info_complete({**info, "depth": 20}, 20) is True


def test_terminal_positions_are_complete_with_their_own_evaluation():
    # Befund: Matt-/Pattstellungen (Variantenenden!) galten für immer als unvollständig.
    mated = chess.Board("6k1/5ppp/8/8/8/8/5PPP/3R2K1 w - - 0 1")
    mated.push_san("Rd8#")
    pa = ea.analyse_position(MultiPVEngine(), mated, LIM, multipv=3)
    assert pa.complete and pa.terminal == ea.CHECKMATE and pa.candidates == ()
    assert pa.terminal_eval.mate_for(chess.WHITE) == 0 and not pa.terminal_eval.is_lost_for(chess.WHITE)
    assert pa.terminal_eval.is_lost_for(chess.BLACK)
    stale = chess.Board("7k/5Q2/6K1/8/8/8/8/8 b - - 0 1")
    pa = ea.analyse_position(MultiPVEngine(), stale, LIM)
    assert pa.terminal == ea.STALEMATE and pa.terminal_eval.cp_for(chess.WHITE) == 0


def test_duplicate_multipv_candidates_mark_result_incomplete():
    class Dup(MultiPVEngine):
        def analyse(self, board, limit, multipv=None, **kw):
            m = chess.Move.from_uci("e2e4")
            info = {"score": chess.engine.PovScore(chess.engine.Cp(10), chess.WHITE), "pv": [m], "depth": 20}
            return [info, dict(info)]
    assert ea.analyse_position(Dup(), chess.Board(), LIM, multipv=2).complete is False


def test_fewer_legal_moves_than_multipv_is_still_complete():
    b = chess.Board("7k/8/8/8/8/8/6q1/7K w - - 0 1")          # nur Kxg2 legal
    pa = ea.analyse_position(MultiPVEngine(), b, LIM, multipv=3)
    assert pa.complete and len(pa.candidates) == 1


# --- Cache-Sicherheit bei unvollständigen MultiPV-Ergebnissen --------------

def test_cache_refuses_incomplete_multipv_analysis():
    pa = ea.analyse_position(MultiPVEngine(depth_reached=8), chess.Board(), LIM, multipv=2)
    cache = AnalysisCache()
    assert pa.complete is False
    assert cache.put_analysis("E", 20, "k", pa.to_dict()) is False
    assert cache.analysis("E", 20, "k") is None
    ok = ea.analyse_position(MultiPVEngine(), chess.Board(), LIM, multipv=2)
    assert cache.put_analysis("E", 20, "k", ok.to_dict()) is True
    assert ea.PositionAnalysis.from_dict(cache.analysis("E", 20, "k")) == ok


def test_incomplete_entries_in_a_file_are_dropped(tmp_path):
    import json
    f = tmp_path / "c.json"
    f.write_text(json.dumps({"version": 2, "entries": {"k": {"analysis": {"complete": False}}}}))
    assert AnalysisCache.load(f).entries == {}


def test_root_move_cache_only_complete():
    c = AnalysisCache()
    assert c.put_root_move("E", 20, "k", "a2a3", {"x": 1}, complete=False) is False
    assert c.root_move("E", 20, "k", "a2a3") is None


# --- SHA-256 der Engine-Datei und externer NNUE-Dateien --------------------

class _Eng:
    def __init__(self, evalfile="nn-default.nnue"):
        self.id = {"name": "Stockfish 18", "author": "a"}
        opt = type("O", (), {"default": "nn-default.nnue"})()
        self.options = {"EvalFile": opt}
        self.protocol = type("P", (), {"config": {"EvalFile": evalfile, "Threads": 1}})()


def test_fingerprint_uses_sha256_not_size_and_mtime(tmp_path):
    # Befund: früher Größe+Änderungszeit -> gleich große, gleich alte, andere Datei unerkannt.
    a, b = tmp_path / "a", tmp_path / "b"
    a.write_bytes(b"AAAA")
    b.write_bytes(b"BBBB")
    os.utime(a, (1_700_000_000, 1_700_000_000))
    os.utime(b, (1_700_000_000, 1_700_000_000))
    assert ea.file_sha256(a) != ea.file_sha256(b)
    assert ea.engine_fingerprint(_Eng(), str(a)) != ea.engine_fingerprint(_Eng(), str(b))


def test_external_nnue_file_is_hashed(tmp_path):
    exe = tmp_path / "stockfish"
    exe.write_bytes(b"bin")
    assert ea.network_files(_Eng(), str(exe)) == {"EvalFile": "embedded:nn-default.nnue"}
    net = tmp_path / "my.nnue"
    net.write_bytes(b"net-1")
    nets = ea.network_files(_Eng("my.nnue"), str(exe))
    assert nets["EvalFile"].startswith("sha256:")
    fp1 = ea.engine_fingerprint(_Eng("my.nnue"), str(exe))
    net.write_bytes(b"net-2")
    assert ea.engine_fingerprint(_Eng("my.nnue"), str(exe)) != fp1       # anderes Netz, gleicher Name
    assert ea.network_files(_Eng("gibtsnicht.nnue"), str(exe)) == {"EvalFile": "missing:gibtsnicht.nnue"}


# --- eindeutige Meldung eines Engine-Rückfalls ----------------------------

def test_fallback_to_other_engine_is_reported(tmp_path, monkeypatch):
    import qt_app.engine as qe
    monkeypatch.setattr(qe, "_custom_stockfish", None)
    assert qe.stockfish_resolution()["fallback"] is False
    qe.set_custom_stockfish(str(tmp_path / "fehlt"))
    r = qe.stockfish_resolution()
    assert r["fallback"] is True and r["requested"].endswith("fehlt") and r["source"] != "custom"
    own = tmp_path / "sf"
    own.write_text("")
    qe.set_custom_stockfish(str(own))
    assert qe.stockfish_resolution() == {"requested": str(own), "path": str(own),
                                         "source": "custom", "fallback": False}


def test_fallback_note_reaches_the_ui(tmp_path, monkeypatch):
    import qt_app.engine as qe
    from tests.test_analysis_cache import _win_with_line
    mw, win = _win_with_line(tmp_path, monkeypatch, '[Event "A"]\n\n1. e4 e5 *\n')
    monkeypatch.setattr(qe, "_custom_stockfish", tmp_path / "fehlt")
    assert "⚠" in win._engine_fallback_note() and "fehlt" in win._engine_fallback_note()
    monkeypatch.setattr(qe, "_custom_stockfish", None)
    assert win._engine_fallback_note() == ""


# --- stellungs- vs. historienbezogene Analyse -----------------------------

def _repetition_board():
    b = chess.Board()
    for u in ("g1f3", "g8f6", "f3g1", "f6g8", "g1f3"):
        b.push_uci(u)
    return b


def test_position_vs_history_mode():
    rep = _repetition_board()
    plain = chess.Board()
    plain.push_uci("g1f3")
    # gleiche Stellung (EPD) nach 1.Sf3 und nach 1.Sf3 Sf6 2.Sg1 Sg8 3.Sf3 — aber andere Zähler
    assert rep.epd() == plain.epd()
    assert ea.analysis_key(rep, history=True) != ea.analysis_key(plain, history=True)
    assert "hist:" in ea.analysis_key(rep, history=True)
    eng = MultiPVEngine()
    ea.analyse_position(eng, rep, LIM, history=True)
    ea.analyse_position(eng, rep, LIM, history=False)
    assert eng.stacks == [5, 0]                       # Verlauf nur im Historien-Modus
    assert ea.analyse_position(eng, rep, LIM, history=True).history is True


# --- Hash leeren vor jeder Stellung ---------------------------------------

def test_clear_hash_before_position():
    class Rec(MultiPVEngine):
        def __init__(self):
            super().__init__()
            self.options = {"Clear Hash": object()}
            self.configured = []

        def configure(self, opts):
            self.configured.append(opts)

    eng = Rec()
    pa = ea.analyse_position(eng, chess.Board(), LIM, clear_hash_first=True)
    assert eng.configured == [{"Clear Hash": None}] and pa.hash_cleared
    ea.analyse_position(eng, chess.Board(), LIM)
    assert len(eng.configured) == 1


def test_reference_profile_and_persistence(tmp_path):
    p = DEFAULT_PROFILES["referenz"]
    assert (p.depth, p.multipv, p.threads, p.hash_mb, p.time_limit_s, p.clear_hash) == (30, 3, 1, 512, None, True)
    s = EngineSettings()
    s.save(tmp_path / "e.json")
    assert EngineSettings.load(tmp_path / "e.json").profile("referenz").clear_hash is True


# --- Altcode ----------------------------------------------------------------

def test_legacy_judge_user_move_is_removed():
    import qt_app.engine as qe
    assert not hasattr(qe, "judge_user_move") and not hasattr(qe, "_MATE_CP")
