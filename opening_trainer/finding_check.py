"""Sicherheitsprüfung eines Befunds, bevor er als Vorschlag erscheint (Achim 2026-12-18).

Anlass: 6…c5 statt 6…c6 im Pirc — Stockfish zog bei Tiefe 16 einen Zug vor, den kaum ein Meister
spielt und der einen Bauern kostet. Die Regel nach dem Redteam vom 18.12.:

1. **Vorauswahl** (schnell): dein Zug, Stockfishs beste Züge, die erprobten Meisterzüge.
2. **Einzeln rechnen:** jeder Zug der engeren Wahl für sich, leerer Speicher, feste Zahl von Stellungen
   (``nodes``) — dieselbe Rechnung ergibt immer dasselbe. Gemeinsam gerechnete Züge beeinflussen sich
   gegenseitig (gemessen: bis 0,38). Abgelesen wird zweimal, nach der Hälfte und am Ende.
3. **Regel:** »erprobt« = mindestens ``min_games`` Meisterpartien.
   - ein erprobter Zug geht vor: ``strong`` besser, wenn dein Zug erprobt ist, sonst ``weak``
   - ohne erprobten Zug nur, wenn dein Zug ein Fehler ist (``blunder`` oder Matt), oder wenn auch dein Zug
     kaum erprobt ist: ``strong`` und ohne Materialverlust
   - beide Messungen müssen die Grenze erreichen, die zweite mit ``margin`` Abstand; sonst »knapp«
   - ohne Meisterdaten kein Vorschlag (außer bei einem Fehler)

Sonst: »nur zur Information« mit Grund. Bewertungen aus Sicht des Spielers (+ = gut für ihn), wie in
``proposal_analysis``. Reines Modul: Engine und Meisterdaten werden hereingereicht.
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path

import chess

from opening_trainer import proposals as pr
from opening_trainer.atomic_io import atomic_write_text
from opening_trainer.proposal_analysis import Stopped

FORMAT = 2
FILE_NAME = "befund_pruefung.json"
PASS, INFO = "vorschlag", "info"
# Art eines bestandenen Vorschlags
K_TESTED, K_ENGINE, K_BLUNDER = "erprobt", "nur_stockfish", "fehler"
# Grund für »nur zur Information«
R_SMALL, R_CLOSE, R_TOO_LITTLE, R_UNTESTED, R_MATERIAL, R_NODATA = \
    "gleich", "knapp", "zu_wenig", "nicht_erprobt", "material", "keine_daten"


@dataclass(frozen=True)
class Settings:
    pre_depth: int = 16
    nodes: int = 8_000_000          # je Zug; etwa 12–15 Sekunden
    min_games: int = 20
    max_tested: int = 5
    max_single: int = 4             # so viele Züge (samt deinem) werden einzeln gerechnet
    weak: int = 30
    strong: int = 60
    blunder: int = 100
    margin: int = 15
    same: int = 15                  # darunter gelten zwei Züge als gleich gut
    plies: int = 20                 # Material: so viele Halbzüge der berechneten Fortsetzung


def key(epd: str, old_uci: str) -> str:
    return f"{epd}|{old_uci}"


def decide(old: str, evals: dict, games: dict | None, s: Settings, losing=()) -> tuple[str, str | None, str]:
    """(Zustand, neuer Zug, Art bzw. Grund). ``evals`` = {zug: (Bewertung nach der Hälfte, am Ende)},
    ``losing`` = Züge, die Material kosten."""
    gain = {u: (e[0] - evals[old][0], e[1] - evals[old][1]) for u, e in evals.items() if u != old}
    if not gain:
        return INFO, None, R_SMALL

    def end(u):
        return gain[u][1]

    def clear(u, limit):
        return min(gain[u]) >= limit and end(u) >= limit + s.margin

    def near(u, limit):
        return max(gain[u]) >= limit - s.margin
    is_tested = {u for u in evals if games is not None and games.get(u, 0) >= s.min_games}
    tested = [u for u in gain if u in is_tested]
    best = max(gain, key=end)
    top = max(tested, key=end) if tested else None
    limit = s.strong if old in is_tested else s.weak
    if top is not None and clear(top, limit):
        return PASS, top, K_BLUNDER if clear(top, s.blunder) else K_TESTED
    if clear(best, s.blunder):
        return PASS, best, K_BLUNDER
    if games is None:                      # ohne Meisterpartien entscheidet Stockfish allein — mit der strengen Grenze
        if clear(best, s.strong):
            return (INFO, best, R_MATERIAL) if best in losing else (PASS, best, K_ENGINE)
        return INFO, best, R_SMALL if max(gain[best]) < s.same else R_NODATA
    free = old not in is_tested and best not in is_tested
    if free and clear(best, s.strong):
        return (INFO, best, R_MATERIAL) if best in losing else (PASS, best, K_ENGINE)
    if top is not None and near(top, limit):
        return INFO, top, R_CLOSE
    if free and best not in losing and near(best, s.strong):
        return INFO, best, R_CLOSE
    if top is not None and end(top) >= s.same:
        return INFO, top, R_TOO_LITTLE
    if end(best) < s.same:
        return INFO, top or best, R_SMALL
    return INFO, best, R_UNTESTED


def _material(board, color, pv, plies: int) -> int:
    b = board.copy(stack=False)
    vals = [pr.material(b, color)]
    for mv in pv[:plies]:
        b.push(mv)
        vals.append(pr.material(b, color))
    return pr.settled(vals)               # Stand auf dem Brett — Zurückschlagen ist kein Gewinn


def check(fen: str, old_uci: str, cands, engine, masters=None, settings: Settings | None = None,
          should_stop=None, progress=None) -> dict:
    """Ganze Prüfung. ``cands`` = Stockfishs Kandidaten (UCI) aus der Theorieanalyse."""
    s = settings or Settings()
    stop = should_stop or (lambda: False)
    total = [0]

    def tick(nodes=0):
        if stop():
            raise Stopped()
        if progress:
            progress((total[0] + nodes) // 100_000, "")       # gerechnete Stellungen in Hunderttausend
    board = chess.Board(fen)
    color = board.turn
    tick()
    r = masters(board) if masters else None
    games = {m.uci: m.total for m in r.moves} if r is not None and getattr(r, "status", "") in ("ok", "empty") else None
    tested = sorted((u for u, n in (games or {}).items() if n >= s.min_games), key=lambda u: -games[u])[:s.max_tested]
    own_ideas = [m.uci() for m, _cp in engine.multipv(board, 2, s.pre_depth)]
    ucis = [u for u in dict.fromkeys([old_uci, *cands, *own_ideas, *tested])
            if chess.Move.from_uci(u) in board.legal_moves]
    if old_uci not in ucis:
        raise ValueError("Dein Zug ist in dieser Stellung nicht möglich")
    tick()
    pre = {m.uci(): cp for m, cp in engine.multipv(board, len(ucis), s.pre_depth,
                                                   root_moves=[chess.Move.from_uci(u) for u in ucis])}
    by = sorted((u for u in pre if u != old_uci), key=lambda u: -pre[u])
    pick = [old_uci] + by[:1] + [u for u in by if u in tested][:2] + by[1:]
    pick = list(dict.fromkeys(pick))[:s.max_single]
    evals, mat, lines, depth = {}, {}, {}, 0
    for u in pick:
        tick()
        x = engine.single(board, chess.Move.from_uci(u), s.nodes, tick)
        total[0] += s.nodes
        evals[u] = (x["half"], x["full"])
        mat[u] = _material(board, color, x["pv"], s.plies)
        lines[u] = [m.uci() for m in x["pv"][:s.plies]]
        depth = x["depth"] if not depth else min(depth, x["depth"])
    losing = {u for u in mat if mat[u] < 0 and mat[u] < mat[old_uci]}
    state, new, why = decide(old_uci, evals, games, s, losing)
    return {"state": state, "new": new, "why": why, "old": old_uci, "evals": evals, "games": games,
            "material": mat, "lines": lines, "line_plies": s.plies, "depth": depth, "settings": asdict(s), "at": pr.now_iso()}


def _judge_again(x: dict) -> None:
    try:
        ev, mat, old = {u: tuple(e) for u, e in x["evals"].items()}, x.get("material") or {}, x["old"]
        losing = {u for u, m in mat.items() if m < 0 and m < mat.get(old, 0)}
        x["state"], x["new"], x["why"] = decide(old, ev, None, Settings(**x["settings"]), losing)
    except (KeyError, TypeError, ValueError):
        pass                                       # unlesbar: gespeichertes Urteil bleibt


class CheckStore:
    """Ergebnisse je Stellung + deinem Zug (``befund_pruefung.json``) — neu gerechnet wird nur, wenn sich
    die Regeln ändern oder damals Meisterdaten fehlten und der Tag ein anderer ist."""

    def __init__(self, items: dict | None = None) -> None:
        self.items = items or {}

    @classmethod
    def load(cls, path) -> "CheckStore":
        try:
            d = json.loads(Path(path).read_text(encoding="utf-8"))
            items = d.get("items") if isinstance(d, dict) and d.get("format") == FORMAT else None
            good = {k: x for k, x in (items if isinstance(items, dict) else {}).items()
                    if isinstance(x, dict) and {"state", "new", "why", "old", "evals", "settings"} <= set(x)}
            for x in good.values():
                if x.get("games") is None:         # Urteil ohne Meisterpartien nach der heutigen Regel
                    _judge_again(x)
            return cls(good)
        except (OSError, ValueError):
            return cls()                    # nur ein Zwischenspeicher: fehlt er, wird neu gerechnet

    def save(self, path) -> None:
        atomic_write_text(path, json.dumps({"format": FORMAT, "items": self.items}, ensure_ascii=False))

    def get(self, epd: str, old_uci: str, settings: Settings) -> dict | None:
        x = self.items.get(key(epd, old_uci))
        if x is None or x.get("settings") != asdict(settings):
            return None
        if x.get("games") is None and str(x.get("at"))[:10] != pr.now_iso()[:10]:
            return None
        return x

    def put(self, epd: str, old_uci: str, res: dict) -> None:
        self.items[key(epd, old_uci)] = res
