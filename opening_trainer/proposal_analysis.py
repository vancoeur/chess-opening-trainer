"""Vergleich über die Strecke für einen gespeicherten Vorschlag (Achim 2026-12-17).

Ein einzelner Stockfish-/Meisterzug sagt nicht, ob er auf Sicht besser ist. Deshalb:

1. **Hauptmaß:** beide Züge in EINER Stockfish-Rechnung an der Stellung (gleiche Tiefe,
   ``root_moves``) — fair, weil nichts anderes verglichen wird (Redteam B4).
2. **Meisterzahlen** am ersten Zug; zählen erst ab ``min_games`` Partien (Redteam B5).
3. **Über die Strecke:** beide Wege ``horizon`` Halbzüge weitergespielt.
   - »bisher« folgt Achims eigener Fortsetzung aus der Datei (alle Kapitel vereinigt, ohne
     Lehrmaterial); wo sie endet, nach derselben Regel wie der Vorschlag.
   - Gegnerzüge: Meisterzüge mit genug Partien und Anteil, in den ersten ``branch_opp``
     Gegnerzügen bis zu ``max_opp`` Antworten, danach nur die häufigste. Ohne Meisterdaten:
     Stockfishs beste Züge (bis ``tol`` Zentibauern schlechter als der beste).
   - Eigene Züge: der meistgespielte Meisterzug, wenn höchstens ``tol`` schlechter als
     Stockfishs bester, sonst Stockfishs bester.
   - Am Ende jedes Strangs bewertet Stockfish; berichtet werden Hauptlinie und ungünstigster Fall.

4. **Deine Abspiele** (``replies``, Achim 2026-12-18): JEDE Gegnerantwort, die in der Datei nach dem
   bisherigen Zug steht, wird nach BEIDEN Zügen bewertet, dazu jeweils Stockfishs stärkste Antwort.

Bewertungen immer aus Sicht des Repertoire-Spielers (+ = gut für ihn), in Zentibauern.
Reines Modul: Engine und Meisterdaten werden hereingereicht (testbar ohne Stockfish/Netz).
"""
from __future__ import annotations

from dataclasses import asdict, dataclass

import chess
import chess.engine

from opening_trainer import proposals as pr

MATE_CP = 10000


@dataclass(frozen=True)
class Settings:
    root_depth: int = 24
    move_depth: int = 16
    leaf_depth: int = 20
    reply_depth: int = 22           # Tabelle »Deine Abspiele«
    horizon: int = 20               # Halbzüge ab (einschließlich) dem fraglichen Zug = 10 Züge
    branch_opp: int = 2
    max_opp: int = 3
    min_games: int = 20
    min_share: float = 0.10
    tol: int = 30


class Stopped(Exception):
    """Abgebrochen (Programm beendet o. Ä.)."""


class EngineAdapter:
    """Stockfish über python-chess. ``color`` = Seite des Repertoire-Spielers."""

    def __init__(self, engine, color: chess.Color) -> None:
        self.engine = engine
        self.color = color

    def _cp(self, score) -> int:
        return score.pov(self.color).score(mate_score=MATE_CP)

    def multipv(self, board: chess.Board, n: int, depth: int, root_moves=None) -> list:
        infos = self.engine.analyse(board, chess.engine.Limit(depth=depth), multipv=n,
                                    root_moves=list(root_moves) if root_moves else None)
        if isinstance(infos, dict):
            infos = [infos]
        return [(i["pv"][0], self._cp(i["score"])) for i in infos if i.get("pv")]

    def single(self, board: chess.Board, move: chess.Move, nodes: int, tick=None) -> dict:
        """EIN Zug für sich: leerer Speicher, fester Rechenumfang — jede Wiederholung ergibt dasselbe.
        ``half``/``full`` = Bewertung nach der Hälfte und am Ende."""
        if not getattr(self, "_fixed", False):
            self.engine.configure({"Threads": 1, "Hash": 128})
            self._fixed = True
        half = full = None
        pv, depth = [move], 0
        with self.engine.analysis(board, chess.engine.Limit(nodes=nodes), root_moves=[move], game=object()) as an:
            for i in an:
                if tick is not None:
                    tick(i.get("nodes", 0))
                if "score" not in i or not i.get("pv") or i.get("lowerbound") or i.get("upperbound"):
                    continue
                full, pv, depth = self._cp(i["score"]), list(i["pv"]), i.get("depth", depth)
                if half is None or i.get("nodes", 0) <= nodes // 2:
                    half = full
        if full is None:
            raise RuntimeError("Stockfish hat keine Bewertung geliefert")
        return {"half": half, "full": full, "pv": pv, "depth": depth}

    def evaluate(self, board: chess.Board, depth: int) -> int:
        return self._cp(self.engine.analyse(board, chess.engine.Limit(depth=depth))["score"])


def merged_continuation(trees, epd: str, move_uci: str) -> list:
    """Achims Fortsetzung nach ``move_uci`` in der Stellung ``epd`` — aus ALLEN übergebenen
    Bäumen vereinigt, als verschachtelte Liste [{"uci", "children"}] (erstes Kind = Hauptzug)."""
    root: list = []

    def merge(dst: list, tree, node):
        for cid in node.children_ids:
            child = tree.nodes[cid]
            d = next((x for x in dst if x["uci"] == child.move_uci), None)
            if d is None:
                d = {"uci": child.move_uci, "children": []}
                dst.append(d)
            merge(d["children"], tree, child)

    for tr in trees:
        board = chess.Board(tr.start_fen) if tr.start_fen else chess.Board()
        stack = [(tr.root, board)]
        seen = set()
        while stack:
            node, b = stack.pop()
            if b.epd() == epd:
                for cid in node.children_ids:
                    child = tr.nodes[cid]
                    if child.move_uci == move_uci and child.id not in seen:
                        seen.add(child.id)
                        entry = next((x for x in root if x["uci"] == move_uci), None)
                        if entry is None:
                            entry = {"uci": move_uci, "children": []}
                            root.append(entry)
                        merge(entry["children"], tr, child)
                continue
            for cid in node.children_ids:
                child = tr.nodes[cid]
                try:
                    mv = chess.Move.from_uci(child.move_uci)
                except (ValueError, TypeError):
                    continue
                if mv in b.legal_moves:
                    nb = b.copy()
                    nb.push(mv)
                    stack.append((child, nb))
    return root[0]["children"] if root else []


def _cp_text(cp: int) -> str:
    return pr._fmt(cp)


class _Run:
    def __init__(self, engine: EngineAdapter, masters, s: Settings, should_stop, progress):
        self.eng, self.masters, self.s = engine, masters, s
        self.should_stop = should_stop or (lambda: False)
        self.progress = progress or (lambda done, msg: None)
        self.steps = 0
        self.stats = {"meister": 0, "ohne_meister": 0, "engine": 0}

    def tick(self, msg: str) -> None:
        if self.should_stop():
            raise Stopped()
        self.steps += 1
        self.progress(self.steps, msg)

    def master(self, board):
        r = self.masters(board) if self.masters else None
        if r is not None and getattr(r, "status", None) == "ok" and r.moves:
            self.stats["meister"] += 1
            return r
        self.stats["ohne_meister"] += 1
        return None

    def own_choice(self, board):
        self.tick("eigener Zug")
        self.stats["engine"] += 1
        cands = self.eng.multipv(board, 3, self.s.move_depth)
        best_mv, best_cp = cands[0]
        r = self.master(board)
        if r is not None:
            top = max(r.moves, key=lambda m: m.total)
            if top.total >= self.s.min_games:
                cp = next((c for m, c in cands if m.uci() == top.uci), None)
                if cp is None:
                    self.stats["engine"] += 1
                    cp = self.eng.multipv(board, 1, self.s.move_depth,
                                          root_moves=[chess.Move.from_uci(top.uci)])[0][1]
                if best_cp - cp <= self.s.tol:
                    return chess.Move.from_uci(top.uci), f"Meister {top.total}"
        return best_mv, "Stockfish"

    def opp_choices(self, board, branch: bool):
        self.tick("Gegnerzug")
        n = self.s.max_opp if branch else 1
        r = self.master(board)
        if r is not None:
            total = sum(m.total for m in r.moves)
            good = sorted((m for m in r.moves if m.total >= self.s.min_games
                           and total and m.total / total >= self.s.min_share), key=lambda m: -m.total)
            if good:
                return [(chess.Move.from_uci(m.uci), f"Meister {m.total}") for m in good[:n]]
        self.stats["engine"] += 1
        cands = self.eng.multipv(board, self.s.max_opp, self.s.move_depth)
        worst = min(cp for _m, cp in cands)                 # bester Gegnerzug = schlechtestes für uns
        return [(m, "Stockfish") for m, cp in cands if cp - worst <= self.s.tol][:n]

    def build(self, board, his, plies, branches_left, user_color):
        """Liefert (Knotenliste, Blatt-Bewertungen); erstes Blatt = Ende der Hauptlinie."""
        if plies <= 0 or board.is_game_over():
            self.tick("Bewertung")
            self.stats["engine"] += 1
            return None, [self.eng.evaluate(board, self.s.leaf_depth)]
        mine = board.turn == user_color
        if his:
            prepared = [(chess.Move.from_uci(x["uci"]), "deine Datei") for x in his]
            moves = prepared[:1] if mine or branches_left <= 0 else prepared[: self.s.max_opp]
        elif mine:
            moves = [self.own_choice(board)]
        else:
            moves = self.opp_choices(board, branches_left > 0)
        nodes, leaves = [], []
        for mv, why in moves:
            nb = board.copy()
            nb.push(mv)
            nh = next((x["children"] for x in (his or ()) if x["uci"] == mv.uci()), None)
            kids, lv = self.build(nb, nh, plies - 1, branches_left - (0 if mine else 1), user_color)
            node = {"uci": mv.uci(), "comment": why, "children": kids or []}
            if kids is None:
                node["comment"] = f"{why} · Ende {_cp_text(lv[0])}"
                node["end_cp"] = lv[0]
            nodes.append(node)
            leaves.extend(lv)
        return nodes, leaves


def strand(run: _Run, board: chess.Board, first_uci: str, his_children, user_color) -> dict:
    mv = chess.Move.from_uci(first_uci)
    nb = board.copy()
    nb.push(mv)
    kids, leaves = run.build(nb, his_children or None, run.s.horizon - 1, run.s.branch_opp, user_color)
    if kids is None:
        kids = []
    return {"tree": [{"uci": first_uci, "comment": "", "children": kids}],
            "main_cp": leaves[0], "worst_cp": min(leaves), "ends": len(leaves)}


def replies(item: dict, engine: EngineAdapter, his_children=None, settings: Settings | None = None,
            should_stop=None, progress=None) -> dict:
    """Jede vorbereitete Gegnerantwort nach dem neuen UND dem bisherigen Zug.

    ``rows``: [{"uci", "new_cp", "old_cp", "new_answer"}] — ``new_*`` ist ``None``, wenn die Antwort
    nach dem neuen Zug nicht möglich ist; das für den neuen Zug ungünstigste Abspiel steht oben.
    ``best_new``/``best_old``: {"uci", "cp"} der stärksten Gegnerantwort überhaupt."""
    s = settings or Settings()
    run = _Run(engine, None, s, should_stop, progress)
    board = pr.board_after(item["path_uci"])

    def after(uci):
        b = board.copy()
        b.push(chess.Move.from_uci(uci))
        return b

    def rate(b, reply):
        if reply not in b.legal_moves:
            return None, None
        run.tick("Abspiel")
        nb = b.copy()
        nb.push(reply)
        if nb.is_game_over():
            return engine.evaluate(nb, s.reply_depth), None
        mv, cp = engine.multipv(nb, 1, s.reply_depth)[0]
        return cp, mv.uci()

    def strongest(b, key):
        """Stockfishs Kandidat wird genauso bewertet wie die Zeilen (nach dem Zug, gleiche Tiefe); es
        gilt die für dich ungünstigste Zahl — so widerspricht die letzte Zeile nie den Abspielen."""
        if b.is_game_over():
            return None
        run.tick("stärkste Antwort")
        top = engine.multipv(b, 1, s.reply_depth)[0][0]
        rated = [(r[key], r["uci"]) for r in rows if r[key] is not None]
        if top.uci() not in {u for _c, u in rated}:
            rated.append((rate(b, top)[0], top.uci()))
        cp, uci = min(rated)
        return {"uci": uci, "cp": cp}

    new, old = after(item["new_uci"]), after(item["old_uci"])
    rows = []
    for c in his_children or ():
        mv = chess.Move.from_uci(c["uci"])
        ncp, ans = rate(new, mv)
        ocp, _a = rate(old, mv)
        rows.append({"uci": c["uci"], "new_cp": ncp, "old_cp": ocp, "new_answer": ans})
    rows.sort(key=lambda r: (r["new_cp"] is None, r["new_cp"] if r["new_cp"] is not None else 0))
    return {"depth": s.reply_depth, "rows": rows, "best_new": strongest(new, "new_cp"),
            "best_old": strongest(old, "old_cp")}


def unanswered(item: dict, known: dict, line=()) -> list[dict]:
    """Abspiele, auf die es nach dem neuen Zug noch keine eigene Antwort gibt. ``known`` =
    {epd: {eigene Züge}}; ``line`` = Züge, die beim Aufnehmen dazukommen (ab dem neuen Zug)."""
    b = pr.board_after(list(item["path_uci"]) + [item["new_uci"]])
    covered = line[1] if len(line) > 2 else None
    out = []
    for r in ((item.get("analysis") or {}).get("replies") or {}).get("rows", ()):
        if r["new_cp"] is None or r["uci"] == covered:
            continue
        nb = b.copy()
        nb.push(chess.Move.from_uci(r["uci"]))
        if not known.get(nb.epd()) and not nb.is_game_over():
            out.append(r)
    return out


def analyse(item: dict, engine: EngineAdapter, masters=None, his_children=None, settings: Settings | None = None,
            should_stop=None, progress=None) -> dict:
    """Vergleich für einen Vorschlag. ``masters(board)`` -> DbResult|None. ``his_children`` =
    Achims Fortsetzung nach seinem alten Zug (``merged_continuation``)."""
    s = settings or Settings()
    run = _Run(engine, masters, s, should_stop, progress)
    board = pr.board_after(item["path_uci"])
    user_color = chess.WHITE if item["color"] == "white" else chess.BLACK
    old, new = chess.Move.from_uci(item["old_uci"]), chess.Move.from_uci(item["new_uci"])
    run.tick("Stellung")
    res = engine.multipv(board, 2, s.root_depth, root_moves=[old, new])
    ev = {m.uci(): cp for m, cp in res}
    root = {"new_cp": ev.get(new.uci()), "old_cp": ev.get(old.uci()), "depth": s.root_depth}
    r = run.master(board)
    mm = {"new_games": 0, "old_games": 0, "total": 0, "enough": False}
    if r is not None:
        a, b = r.move(new.uci()), r.move(old.uci())
        mm = {"new_games": a.total if a else 0, "old_games": b.total if b else 0,
              "total": sum(m.total for m in r.moves)}
        mm["enough"] = max(mm["new_games"], mm["old_games"]) >= s.min_games
    strands = {"new": strand(run, board, new.uci(), None, user_color),
               "old": strand(run, board, old.uci(), his_children, user_color)}
    return {"state": pr.AN_DONE, "root": root, "masters": mm, "strands": strands,
            "replies": replies(item, engine, his_children, s, should_stop, progress),
            "horizon_moves": s.horizon // 2, "settings": asdict(s), "stats": run.stats, "at": pr.now_iso()}
