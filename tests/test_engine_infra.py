"""Entwicklungsauftrag 2, Phase B: Engine-Konfiguration, Profile, Bewertungslogik,
MultiPV/root_moves und Cache-Härtung — Unit-/Regressionstests ohne echte Engine."""
import json
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import chess  # noqa: E402
import chess.engine  # noqa: E402
import pytest  # noqa: E402

from opening_trainer import engine_eval as ee  # noqa: E402
from opening_trainer.analysis_cache import AnalysisCache  # noqa: E402
from opening_trainer.engine_analysis import (analyse_position, engine_fingerprint,  # noqa: E402
                                             evaluate_repertoire_move, position_key)
from opening_trainer.engine_config import (DEFAULT_PROFILES, AnalysisProfile,  # noqa: E402
                                           EngineCapabilities, EngineSettings, OptionSpec,
                                           clamp_profile, validate_profile)
from qt_app.engine import review_line  # noqa: E402
from tests.test_analysis_cache import FakeEngine, _epd  # noqa: E402

W, B = chess.WHITE, chess.BLACK


# --- Bewertungslogik -----------------------------------------------------

def test_evaluation_is_stored_from_white_view():
    black_pov = chess.engine.PovScore(chess.engine.Cp(120), B)      # +1.2 für Schwarz
    ev = ee.Evaluation.from_pov(black_pov)
    assert ev.white == chess.engine.Cp(-120) and ev.to_dict() == {"cp": -120}
    assert ev.cp_for(B) == 120 and ev.cp_for(W) == -120


def test_mate_is_its_own_type_and_round_trips():
    for ev in (ee.Evaluation.mate_in(3), ee.Evaluation.mate_in(-2),
               ee.Evaluation(chess.engine.MateGiven), ee.Evaluation(-chess.engine.MateGiven)):
        assert ev.is_mate and ev.cp_for(W) is None
        assert ee.Evaluation.from_dict(ev.to_dict()) == ev
    assert ee.Evaluation.mate_in(3).mate_for(B) == -3


def test_cp_loss_from_mover_view_and_never_from_mate():
    best, played = ee.Evaluation.cp(-50), ee.Evaluation.cp(-250)     # Weiß-Sicht
    assert ee.cp_loss(best, played, B) == -200                       # für Schwarz BESSER
    assert ee.cp_loss(best, played, W) == 200
    assert ee.cp_loss(ee.Evaluation.mate_in(2), ee.Evaluation.cp(300), W) is None
    assert ee.cp_loss(ee.Evaluation.cp(300), ee.Evaluation.mate_in(-1), W) is None


@pytest.mark.parametrize("best,played,mover,kind", [
    (ee.Evaluation.mate_in(1), ee.Evaluation.cp(600), W, ee.MISSED_MATE),
    (ee.Evaluation.mate_in(-2), ee.Evaluation.cp(-600), B, ee.MISSED_MATE),   # Schwarz setzt matt
    (ee.Evaluation.cp(20), ee.Evaluation.mate_in(-1), W, ee.INTO_MATE),
    (ee.Evaluation.mate_in(2), ee.Evaluation.mate_in(4), W, ee.OK),           # langsameres Matt
    (ee.Evaluation.mate_in(-3), ee.Evaluation.mate_in(-1), W, ee.OK),         # ohnehin verloren
    (ee.Evaluation.cp(30), ee.Evaluation.cp(-400), W, ee.BLUNDER),
    (ee.Evaluation.cp(30), ee.Evaluation.cp(-150), W, ee.INACCURACY),
    (ee.Evaluation.cp(30), ee.Evaluation.cp(0), W, ee.OK),
])
def test_judge(best, played, mover, kind):
    v = ee.judge(best, played, mover)
    assert v.kind == kind
    if best.is_mate or played.is_mate:
        assert v.loss_cp is None                                     # kein künstlicher Verlust


def test_review_line_has_no_artificial_loss_for_mate_cases():
    fen = "6k1/5ppp/8/8/8/8/5PPP/3R2K1 w - - 0 1"
    b = chess.Board(fen)
    mate_epd = (lambda x: (x.push_uci("d1d8"), x.epd())[1])(b.copy())
    played_epd = (lambda x: (x.push_uci("d1d7"), x.epd())[1])(b.copy())
    eng = FakeEngine({mate_epd: (0, 1), played_epd: (500, None)})
    it = review_line(eng, ["d1d7"], W, chess.engine.Limit(depth=12), start_fen=fen)[0]
    assert it.missed_mate and it.loss_cp is None and it.eval_after_cp == 500


# --- Profile & Engine-Fähigkeiten ----------------------------------------

def _caps(**over):
    opts = {"Threads": OptionSpec("spin", 1, 1, 1024), "Hash": OptionSpec("spin", 16, 1, 33554432),
            "MultiPV": OptionSpec("spin", 1, 1, 256),
            "EvalFile": OptionSpec("string", "nn-big.nnue"), "EvalFileSmall": OptionSpec("string", "nn-small.nnue")}
    opts.update(over)
    return EngineCapabilities(name="Stockfish 18", author="x", path="/sf", options=opts)


def test_default_profiles_match_the_order():
    rows = {k: (p.depth, p.multipv, p.threads, p.hash_mb, p.time_limit_s) for k, p in DEFAULT_PROFILES.items()}
    assert rows == {"schnell": (16, 1, 2, 128, None), "theorie": (22, 3, 4, 256, None),
                    "tiefe": (30, 5, 4, 512, None), "referenz": (30, 3, 1, 512, None)}
    assert [k for k, p in DEFAULT_PROFILES.items() if p.clear_hash] == ["referenz"]
    p = DEFAULT_PROFILES["theorie"]
    assert p.limit() == chess.engine.Limit(depth=22) and p.engine_options() == {"Threads": 4, "Hash": 256}
    assert AnalysisProfile("x", 10, 1, 1, 16, 2.5).limit() == chess.engine.Limit(depth=10, time=2.5)


def test_capabilities_identity_and_bounds():
    c = _caps()
    assert (c.version, c.network) == ("18", "nn-big.nnue + nn-small.nnue")
    assert c.bounds()["multipv"] == (1, 256) and c.bounds()["threads"] == (1, 1024)


def test_bounds_follow_the_engine_not_a_fixed_table():
    weak = _caps(MultiPV=OptionSpec("spin", 1, 1, 4), Threads=OptionSpec("spin", 1, 1, 2))
    probs = validate_profile(DEFAULT_PROFILES["tiefe"], weak, cpu_count=8)
    assert {(p.field, p.hard) for p in probs} == {("multipv", True), ("threads", True)}
    clamped = clamp_profile(DEFAULT_PROFILES["tiefe"], weak)
    assert (clamped.multipv, clamped.threads) == (4, 2) and validate_profile(clamped, weak, 8) == []
    no_mpv = EngineCapabilities("Other", "", "", {})
    assert no_mpv.bounds()["multipv"] == (1, 1)                         # Option fehlt -> nur 1


def test_defaults_valid_and_hardware_hints_are_soft():
    for p in DEFAULT_PROFILES.values():
        assert [x for x in validate_profile(p, _caps(), cpu_count=8, ram_mb=16384) if x.hard] == []
    hint = validate_profile(DEFAULT_PROFILES["theorie"], _caps(), cpu_count=2, ram_mb=256)
    assert {(p.field, p.hard) for p in hint} == {("threads", False), ("hash_mb", False)}
    bad = AnalysisProfile("x", 0, 1, 1, 16, time_limit_s=-1.0)
    assert {p.field for p in validate_profile(bad, _caps(), 8)} == {"depth", "time_limit_s"}


def test_engine_settings_round_trip_and_damage(tmp_path):
    f = tmp_path / "engine_settings.json"
    s = EngineSettings(stockfish_path="/opt/sf")
    s.profiles["theorie"] = AnalysisProfile("theorie", 24, 4, 6, 1024, 5.0)
    s.save(f)
    back = EngineSettings.load(f)
    assert back.stockfish_path == "/opt/sf" and back.profile("theorie") == s.profiles["theorie"]
    assert back.profile("tiefe") == DEFAULT_PROFILES["tiefe"]
    for content in ("", "[]", '{"profiles": {"tiefe": {"depth": "x"}}}'):
        f.write_text(content)
        assert EngineSettings.load(f).profiles == DEFAULT_PROFILES


# --- MultiPV & root_moves (Ersatz-Engine) --------------------------------

class MultiPVEngine(FakeEngine):
    """Liefert für multipv>1 eine Liste wie python-chess; merkt sich Zugverläufe."""

    def __init__(self, *a, depth_reached=None, **k):
        super().__init__(*a, **k)
        self.stacks = []
        self.depth_reached = depth_reached

    def analyse(self, board, limit, root_moves=None, multipv=None, **kw):
        self.stacks.append(len(board.move_stack))
        self.calls.append((board.epd(), tuple(m.uci() for m in (root_moves or []))))
        side = board.turn
        moves = list(root_moves or board.legal_moves)
        ranked = sorted(moves, key=lambda m: (-self._after(board, m).pov(side).score(mate_score=10000), m.uci()))
        d = self.depth_reached if self.depth_reached is not None else (limit.depth or 0)
        def pv(m):
            nb = board.copy()
            nb.push(m)
            follow = next(iter(nb.legal_moves), None)       # nach Matt gibt es keinen Folgezug
            return [m] + ([follow] if follow else [])
        infos = [{"score": self._after(board, m), "pv": pv(m), "depth": d, "multipv": i + 1}
                 for i, m in enumerate(ranked[: (multipv or 1)])]
        return infos if multipv and multipv > 1 else infos[0]


def test_multipv_candidates_with_full_pv_and_white_view():
    after_e4, after_d4 = _epd("e2e4"), _epd("d2d4")
    eng = MultiPVEngine({after_e4: (40, None), after_d4: (30, None)})
    pa = analyse_position(eng, chess.Board(), chess.engine.Limit(depth=12), multipv=3)
    assert pa.complete and len(pa.candidates) == 3
    assert [c.move_uci for c in pa.candidates[:2]] == ["e2e4", "d2d4"]
    assert pa.candidates[0].pv_san[0] == "e4" and len(pa.candidates[0].pv_uci) == 2
    assert pa.candidates[0].eval.to_dict() == {"cp": 40}


def test_incomplete_search_is_flagged():
    eng = MultiPVEngine(depth_reached=8)
    pa = analyse_position(eng, chess.Board(), chess.engine.Limit(depth=20, time=0.1), multipv=2)
    assert pa.complete is False


def test_repertoire_move_outside_multipv_is_analysed_with_root_moves():
    eng = MultiPVEngine({_epd("e2e4"): (40, None), _epd("d2d4"): (35, None), _epd("a2a3"): (-10, None)})
    me = evaluate_repertoire_move(eng, chess.Board(), chess.Move.from_uci("a2a3"),
                                  chess.engine.Limit(depth=12), multipv=2)
    assert me.from_multipv is False and me.played.move_uci == "a2a3"
    assert ("rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq -", ("a2a3",)) in eng.calls
    assert me.verdict.loss_cp == 50 and me.complete


def test_repertoire_move_inside_multipv_needs_no_extra_search():
    eng = MultiPVEngine({_epd("e2e4"): (40, None), _epd("d2d4"): (35, None)})
    me = evaluate_repertoire_move(eng, chess.Board(), chess.Move.from_uci("d2d4"),
                                  chess.engine.Limit(depth=12), multipv=3)
    assert me.from_multipv and len(eng.calls) == 1 and me.verdict.loss_cp == 5


def test_analysis_never_sends_move_history():
    eng = MultiPVEngine()
    b = chess.Board()
    for u in ("e2e4", "e7e5", "g1f3"):
        b.push_uci(u)
    analyse_position(eng, b, chess.engine.Limit(depth=5))
    review_line(eng, ["e2e4", "e7e5", "g1f3"], W, chess.engine.Limit(depth=5))
    assert set(eng.stacks) == {0}


# --- Cache-Härtung (Red-Team-Funde) --------------------------------------

def test_incomplete_results_are_not_cached():
    cache = AnalysisCache()
    review_line(MultiPVEngine(depth_reached=6), ["e2e4", "e7e5", "g1f3"], W,
                chess.engine.Limit(depth=12), cache=cache)
    assert cache.entries == {}


def test_fingerprint_covers_identity_network_options_multipv_binary(tmp_path):
    class E:
        def __init__(self, name="Stockfish 18", **cfg):
            self.id = {"name": name, "author": "a"}
            base = {"Threads": 1, "Hash": 16, "EvalFile": "nn-a.nnue", "Skill Level": 20,
                    "Move Overhead": 10, "Debug Log File": ""}
            base.update(cfg)
            self.protocol = type("P", (), {"config": base})()
    base = engine_fingerprint(E())
    assert engine_fingerprint(E()) == base
    assert engine_fingerprint(E(name="Stockfish 19")) != base
    assert engine_fingerprint(E(EvalFile="nn-b.nnue")) != base                # anderes Netz
    assert engine_fingerprint(E(Threads=4)) != base
    assert engine_fingerprint(E(**{"Skill Level": 5})) != base
    assert engine_fingerprint(E(), multipv=3) != base
    assert engine_fingerprint(E(**{"Move Overhead": 50})) == base             # ergebnisneutral
    exe = tmp_path / "sf"
    exe.write_bytes(b"x")
    one = engine_fingerprint(E(), str(exe))
    exe.write_bytes(b"xy")
    assert engine_fingerprint(E(), str(exe)) != one                          # andere Binärdatei


def test_position_key_includes_fifty_move_counter():
    a = chess.Board("4k3/8/8/8/8/8/8/4K2R w K - 0 1")
    b = chess.Board("4k3/8/8/8/8/8/8/4K2R w K - 37 60")
    assert a.epd() == b.epd() and position_key(a) != position_key(b)


def test_old_format_cache_file_is_not_reused(tmp_path):
    f = tmp_path / "analysis_cache.json"
    f.write_text(json.dumps({"version": 1, "entries": {
        "Stockfish 18|12|" + chess.Board().epd(): {"best": "e2e4", "cp": 30, "mate": None}}}))
    assert AnalysisCache.load(f).entries == {}


# --- Oberfläche: Engine-Einstellungen -------------------------------------

def _window(tmp_path, monkeypatch):
    from tests.test_analysis_cache import _win_with_line
    import qt_app.engine as qe
    monkeypatch.setattr(qe, "_custom_stockfish", None)
    return _win_with_line(tmp_path, monkeypatch, '[Event "A"]\n\n1. e4 e5 *\n')


def test_settings_dialog_uses_engine_bounds_and_saves(tmp_path, monkeypatch):
    mw, win = _window(tmp_path, monkeypatch)
    weak = _caps(MultiPV=OptionSpec("spin", 1, 1, 4))
    monkeypatch.setattr(win, "_engine_probe", lambda _p: (weak, None))
    win._show_engine_settings()
    mpv = win._eng_fields[("tiefe", "multipv")]
    assert mpv.maximum() == 4 and mpv.value() == 4                     # Engine-Grenze greift
    win._eng_fields[("theorie", "depth")].setValue(25)
    win._eng_fields[("schnell", "time_limit_s")].setValue(3.0)
    win._eng_save()
    saved = json.loads(win.engine_settings_path.read_text())
    assert saved["profiles"]["theorie"]["depth"] == 25
    assert saved["profiles"]["schnell"]["time_limit_s"] == 3.0
    assert saved["profiles"]["tiefe"]["multipv"] == 4
    assert saved["stockfish_path"] is None


def test_settings_dialog_refuses_unusable_engine(tmp_path, monkeypatch):
    mw, win = _window(tmp_path, monkeypatch)
    monkeypatch.setattr(win, "_engine_probe", lambda _p: (None, "kaputt"))
    win._show_engine_settings()
    win._eng_save()
    assert not win.engine_settings_path.exists()
    assert "✗" in win._eng_info.text() and "✗" in win._eng_warn.text()
    win._eng_dialog.close()


def test_custom_path_is_used_by_find_stockfish(tmp_path, monkeypatch):
    import qt_app.engine as qe
    monkeypatch.setattr(qe, "_custom_stockfish", None)
    default = qe.find_stockfish()
    exe = tmp_path / "my-stockfish"
    exe.write_text("")
    qe.set_custom_stockfish(str(exe))
    assert qe.find_stockfish() == exe
    qe.set_custom_stockfish(str(tmp_path / "fehlt"))
    assert qe.find_stockfish() == default                             # ungültig -> Standard
    qe.set_custom_stockfish(None)
    assert qe.find_stockfish() == default


def test_training_and_sparring_do_not_use_profiles(tmp_path, monkeypatch):
    # Sicherheitsanforderung: Profile ändern weder Sparring noch Repertoire-Prüfung.
    import inspect
    mw, win = _window(tmp_path, monkeypatch)
    win.engine_settings.profiles["schnell"] = AnalysisProfile("schnell", 40, 9, 8, 4096)
    src = inspect.getsource(mw._SparringWorker) + inspect.getsource(mw._TuvWorker)
    assert "engine_settings" not in src and "profile" not in src.lower()
    assert "Limit(depth=10)" in inspect.getsource(mw._SparringWorker)
    assert "Limit(depth=12)" in inspect.getsource(mw._TuvWorker)
