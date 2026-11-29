"""Theorieanalyse eines Eröffnungsrepertoires (Kern, ohne Qt).

Ablauf:
1. ``build_plan``: alle Stellungen der gewählten Bäume (Haupt- und Nebenvarianten,
   iterativ statt rekursiv -> keine Tiefengrenze) einsammeln. Identische
   Stellungen (gleicher Analyse-Schlüssel) werden zu EINER Aufgabe mit mehreren
   Fundstellen zusammengelegt. Arten: eigene Stellung (Repertoirezug folgt),
   gegnerische Stellung (Gegnerzug folgt), Variantenende.
2. ``TheoryRunner.run``: jede Aufgabe einmal analysieren (MultiPV), Ergebnisse aus
   dem Cache wiederverwenden, Abbruch jederzeit, Fortschritt melden.
3. Ergebnisse je Fundstelle: ``OwnMoveResult``, ``OpponentResult``,
   ``EndpointResult`` mit Prüfpriorität.

Die Prioritäten dienen der REIHENFOLGE der Durchsicht, nicht der Ablehnung eines
Zuges. Fehlende gegnerische Züge sind Untersuchungskandidaten, keine
festgestellten Lücken. Am Repertoire wird nichts verändert.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field, replace

import chess
import chess.engine

from opening_trainer import engine_eval as ee
from opening_trainer.engine_analysis import (Candidate, PositionAnalysis, analyse_move,
                                             analyse_position, analysis_key,
                                             engine_fingerprint, position_only, _candidate,
                                             _info_complete)

# --- Prüfprioritäten ----------------------------------------------------------
PRIO_NONE = "keine"            # < 30 cp
PRIO_CHECK = "untersuchen"     # 30–59 cp
PRIO_HIGH = "hoch"             # 60–99 cp
PRIO_URGENT = "dringend"       # ab 100 cp
PRIO_MATE = "matt"             # Matt zugelassen oder verpasst (gesondert)
PRIO_RANK = {PRIO_NONE: 0, PRIO_CHECK: 1, PRIO_HIGH: 2, PRIO_URGENT: 3, PRIO_MATE: 4}

# Analysezustände (nie »abgeschlossen«, wenn abgebrochen oder fehlgeschlagen)
STATE_IDLE = "bereit"
STATE_RUNNING = "läuft"
STATE_DONE = "abgeschlossen"
STATE_DONE_PARTIAL = "abgeschlossen_unvollständig"   # durchgelaufen, aber Stellungen unvollständig
STATE_CANCELLED = "abgebrochen"
STATE_FAILED = "fehlgeschlagen"

KIND_OWN = "own"
KIND_OPP = "opp"
KIND_END = "end"


@dataclass(frozen=True)
class Thresholds:
    investigate: int = 30
    high: int = 60
    urgent: int = 100

    def priority(self, loss_cp: int | None, mate_flag: bool = False) -> str:
        if mate_flag:
            return PRIO_MATE
        if loss_cp is None or loss_cp < self.investigate:
            return PRIO_NONE
        if loss_cp < self.high:
            return PRIO_CHECK
        if loss_cp < self.urgent:
            return PRIO_HIGH
        return PRIO_URGENT

    def verdict(self, v: ee.Verdict) -> ee.Verdict:
        """Urteil für die THEORIEANALYSE nach demselben Maßstab wie die Priorität
        (reiner Verlust gegenüber dem besten Zug). Das Trainings-/Partien-Urteil
        (``engine_eval.judge``) lässt Züge durchgehen, nach denen die Stellung noch
        »gesund« ist — in der Theorieprüfung widerspräche das der Priorität
        (z. B. »in Ordnung« bei 468 cp Verlust). Matt-Urteile bleiben unverändert."""
        if v.kind in (ee.MISSED_MATE, ee.INTO_MATE) or v.loss_cp is None:
            return v
        kind = (ee.OK if v.loss_cp < self.investigate
                else ee.INACCURACY if v.loss_cp < self.urgent else ee.BLUNDER)
        return replace(v, kind=kind)


# --- Plan ---------------------------------------------------------------------
@dataclass(frozen=True)
class Occurrence:
    chapter: str
    tree_id: str
    node_id: str
    path: str                     # Zugfolge bis zur Stellung, z. B. »1.e4 1…c5 2.Nf3«
    move_number: int              # Zugnummer in der Stellung
    kind: str                     # KIND_OWN / KIND_OPP / KIND_END
    moves: tuple = ()             # vorgesehene Züge an DIESER Fundstelle (uci)


@dataclass
class PositionTask:
    key: str
    start_fen: str | None
    moves_uci: tuple              # Weg von der Startstellung (für historienbezogene Analyse)
    kinds: set = field(default_factory=set)
    occurrences: list = field(default_factory=list)
    repertoire_moves: dict = field(default_factory=dict)   # uci -> san (Vereinigung aller Fundstellen)

    def board(self) -> chess.Board:
        b = chess.Board(self.start_fen) if self.start_fen else chess.Board()
        for u in self.moves_uci:
            b.push_uci(u)
        return b

    @property
    def chapter(self) -> str:
        return self.occurrences[0].chapter if self.occurrences else ""

    @property
    def path(self) -> str:
        return self.occurrences[0].path if self.occurrences else ""


@dataclass
class TheoryPlan:
    color: chess.Color
    history: bool
    tasks: list                   # PositionTask in Durchlauf-Reihenfolge
    chapters: list                # Kapitelnamen
    occurrences: int = 0          # Stellungen inkl. Wiederholungen (vor dem Zusammenlegen)

    @property
    def total(self) -> int:
        return len(self.tasks)


def _label(board: chess.Board, move: chess.Move) -> str:
    dots = "." if board.turn == chess.WHITE else "…"
    return f"{board.fullmove_number}{dots}{board.san(move)}"


def build_plan(trees, color: chess.Color, history: bool = False) -> TheoryPlan:
    """Sammelt alle Stellungen der Bäume (iterativ). ``color`` = Repertoirefarbe
    (wessen Züge die »eigenen« sind). Ungültige Startstellungen und illegale
    Baumzüge werden übersprungen (die strenge PGN-Freigabe verhindert sie vorher)."""
    tasks: dict[str, PositionTask] = {}
    order: list[str] = []
    chapters: list[str] = []
    n_occ = 0
    for tree in trees:
        try:
            root_board = chess.Board(tree.start_fen) if tree.start_fen else chess.Board()
        except ValueError:
            continue
        if not tree.children_of(tree.root_id):
            continue                                       # leeres Kapitel
        chapters.append(tree.name)
        # (Knoten, Brett, Zugfolge uci, Pfad-Labels) — das Brett wird je Kind kopiert,
        # statt jede Stellung neu von der Wurzel aufzubauen (lange Linien bleiben schnell).
        stack = [(tree.root_id, root_board.copy(stack=history), (), ())]
        while stack:
            node_id, board, moves, labels = stack.pop()
            kids = []
            for child in tree.children_of(node_id):
                try:
                    mv = chess.Move.from_uci(child.move_uci) if child.move_uci else None
                except ValueError:
                    mv = None
                if mv is not None and mv in board.legal_moves:
                    kids.append((child, mv))
            if not kids and node_id == tree.root_id:
                continue
            if kids:
                kind = KIND_OWN if board.turn == color else KIND_OPP
            else:
                kind = KIND_END
            key = analysis_key(board, history)
            task = tasks.get(key)
            if task is None:
                task = PositionTask(key=key, start_fen=tree.start_fen, moves_uci=tuple(moves))
                tasks[key] = task
                order.append(key)
            task.kinds.add(kind)
            mv_ucis = tuple(m.uci() for _c, m in kids)
            for _c, m in kids:
                task.repertoire_moves.setdefault(m.uci(), board.san(m))
            task.occurrences.append(Occurrence(tree.name, tree.id, node_id, " ".join(labels),
                                               board.fullmove_number, kind, mv_ucis))
            n_occ += 1
            for child, mv in reversed(kids):               # Hauptlinie zuerst abarbeiten
                nb = board.copy(stack=history)             # historienbezogen: Verlauf mitführen
                lbl = _label(board, mv)
                nb.push(mv)
                stack.append((child.id, nb, moves + (mv.uci(),), labels + (lbl,)))
    return TheoryPlan(color=color, history=history, tasks=[tasks[k] for k in order],
                      chapters=chapters, occurrences=n_occ)


# --- Ergebnisse -----------------------------------------------------------------
@dataclass(frozen=True)
class OwnMoveResult:
    chapter: str
    path: str
    move_number: int
    fen: str                      # Stellung VOR dem Repertoirezug
    move_uci: str
    move_san: str
    best_uci: str | None
    best_san: str | None
    candidates: tuple             # MultiPV-Kandidaten (Candidate) mit vollständigen Fortsetzungen
    move_eval: ee.Evaluation | None
    best_eval: ee.Evaluation | None
    loss_cp: int | None           # aus Sicht der ziehenden Partei; None bei Matt
    verdict: str                  # engine_eval-Urteil (ok/ungenau/patzer/matt_verpasst/ins_matt)
    reached_depth: int | None
    complete: bool
    same_search: bool             # Repertoirezug in DERSELBEN Suche wie der beste Zug bewertet?
    priority: str
    compare_loss_cp: int | None = None     # Vergleich unter gleichen Suchbedingungen (falls gerechnet)
    compare_verdict: str | None = None

    @property
    def mate_flag(self) -> bool:
        return self.verdict in (ee.MISSED_MATE, ee.INTO_MATE)


@dataclass(frozen=True)
class MissingReply:
    move_uci: str
    san: str
    eval: ee.Evaluation
    pv_san: tuple
    diff_cp: int | None           # um so viel besser für den GEGNER als seine beste vorhandene Antwort
    mate_flag: bool               # fehlende Antwort erzwingt Matt (gegen uns), vorhandene nicht
    priority: str


@dataclass(frozen=True)
class OpponentResult:
    chapter: str
    path: str
    move_number: int
    fen: str
    strongest: tuple              # MultiPV-Kandidaten (Candidate) des Gegners
    existing: tuple               # (san, Evaluation|None) — bereits im Repertoire enthaltene Antworten
    missing: tuple                # MissingReply — Untersuchungskandidaten
    reached_depth: int | None
    complete: bool
    priority: str                 # höchste Priorität unter den fehlenden Antworten
    also_in: tuple = ()           # weitere Fundstellen derselben Stellung (Kapitel · Pfad)


@dataclass(frozen=True)
class EndpointResult:
    chapter: str
    path: str
    move_number: int
    fen: str
    eval: ee.Evaluation | None
    best_san: str | None
    pv_san: tuple
    terminal: str | None
    reached_depth: int | None
    complete: bool


@dataclass
class Progress:
    total: int
    done: int = 0                 # vollständig analysierte Stellungen (inkl. aus dem Cache)
    from_cache: int = 0
    incomplete: int = 0           # analysiert, aber Suche nicht vollständig (z. B. Zeitlimit)
    current_chapter: str = ""
    current_path: str = ""
    elapsed_s: float = 0.0
    state: str = STATE_IDLE

    @property
    def remaining(self) -> int:
        return max(0, self.total - self.done - self.incomplete)


@dataclass
class TheoryReport:
    state: str
    progress: Progress
    own: list = field(default_factory=list)
    opponent: list = field(default_factory=list)
    endpoints: list = field(default_factory=list)
    message: str = ""
    engine_id: str = ""
    profile_key: str = ""
    color: chess.Color = chess.WHITE
    history: bool = False

    @property
    def is_complete(self) -> bool:
        return self.state == STATE_DONE


# --- Lauf -----------------------------------------------------------------------
class _Cancelled(Exception):
    """Abbruch während einer Stellung (die Stellung zählt dann nicht)."""

def _score_for(ev: ee.Evaluation | None, color: chess.Color):
    return None if ev is None else ev.for_side(color)


class TheoryRunner:
    """Führt einen Plan aus. ``engine`` = laufende UCI-Engine (python-chess),
    ``cache`` = ``AnalysisCache`` (optional), ``should_cancel`` wird vor jeder
    Stellung gefragt, ``on_progress(Progress)`` nach jeder Stellung,
    ``on_save()`` periodisch (Zwischenstand sichern)."""

    SAVE_EVERY_S = 3.0

    def __init__(self, plan: TheoryPlan, engine, profile, engine_path: str | None = None,
                 cache=None, thresholds: Thresholds | None = None,
                 on_progress=None, should_cancel=None, on_save=None,
                 compare_same_conditions: bool = True) -> None:
        self.plan = plan
        self.engine = engine
        self.profile = profile
        self.engine_path = engine_path
        self.cache = cache
        self.thresholds = thresholds or Thresholds()
        self.on_progress = on_progress or (lambda p: None)
        self.should_cancel = should_cancel or (lambda: False)
        self.on_save = on_save or (lambda: None)
        self.compare = compare_same_conditions
        self.limit = profile.limit()
        self.engine_id = ""

    # -- Cache-Helfer --
    def _depth(self) -> int:
        return int(self.profile.depth)

    def _analysis(self, task: PositionTask) -> tuple[PositionAnalysis, bool]:
        board = task.board()
        if self.cache is not None:
            hit = self.cache.analysis(self.engine_id, self._depth(), task.key)
            if hit is not None:
                try:
                    return PositionAnalysis.from_dict(hit), True
                except (KeyError, TypeError, ValueError):
                    pass
        pa = analyse_position(self.engine, board, self.limit, self.profile.multipv,
                              self.engine_id, history=self.plan.history,
                              clear_hash_first=self.profile.clear_hash,
                              should_stop=self.should_cancel)
        if self.cache is not None:
            self.cache.put_analysis(self.engine_id, self._depth(), task.key, pa.to_dict())
        return pa, False

    def _root(self, task: PositionTask, board: chess.Board, move: chess.Move) -> tuple[Candidate, bool]:
        if self.cache is not None:
            hit = self.cache.root_move(self.engine_id, self._depth(), task.key, move.uci())
            if hit is not None:
                try:
                    return Candidate.from_dict(hit), True
                except (KeyError, TypeError, ValueError):
                    pass
        if self.profile.clear_hash:
            from opening_trainer.engine_analysis import clear_hash
            clear_hash(self.engine)
        cand, complete = analyse_move(self.engine, board, move, self.limit, self.plan.history,
                                      should_stop=self.should_cancel)
        if self.cache is not None:
            self.cache.put_root_move(self.engine_id, self._depth(), task.key, move.uci(),
                                     cand.to_dict(), complete)
        return cand, complete

    def _compare(self, task: PositionTask, board: chess.Board, best: chess.Move,
                 rep: chess.Move) -> tuple[ee.Verdict | None]:
        """Bester Zug und Repertoirezug in EINER Suche (root_moves=[beide], MultiPV 2)
        -> Vergleich unter gleichen Suchbedingungen."""
        key = f"cmp:{best.uci()},{rep.uci()}"
        data = self.cache.root_move(self.engine_id, self._depth(), task.key, key) if self.cache else None
        if data is None:
            b = position_only(board) if not self.plan.history else board.copy()
            if self.profile.clear_hash:
                from opening_trainer.engine_analysis import clear_hash
                clear_hash(self.engine)
            from opening_trainer.engine_analysis import run_search
            infos = run_search(self.engine, b, self.limit, multipv=2, root_moves=[best, rep],
                               should_stop=self.should_cancel)
            if isinstance(infos, dict):
                infos = [infos]
            got = {}
            complete = True
            for info in infos:
                if not info.get("pv"):
                    complete = False
                    continue
                complete = complete and _info_complete(info, self.limit.depth)
                got[info["pv"][0].uci()] = _candidate(b, info, 0).to_dict()
            if best.uci() not in got or rep.uci() not in got:
                return None
            data = got
            if self.cache is not None:
                self.cache.put_root_move(self.engine_id, self._depth(), task.key, key, data, complete)
        b_ev = Candidate.from_dict(data[best.uci()]).eval
        r_ev = Candidate.from_dict(data[rep.uci()]).eval
        return self.thresholds.verdict(ee.judge(b_ev, r_ev, board.turn))

    # -- Hauptschleife --
    def run(self) -> TheoryReport:
        prog = Progress(total=self.plan.total, state=STATE_RUNNING)
        report = TheoryReport(state=STATE_RUNNING, progress=prog, profile_key=self.profile.key,
                              color=self.plan.color, history=self.plan.history)
        t0 = time.monotonic()
        last_save = t0
        try:
            try:
                self.engine.configure(self.profile.engine_options())
            except Exception:  # noqa: BLE001 — Engine ohne diese Optionen: Werkseinstellung
                pass
            self.engine_id = engine_fingerprint(self.engine, self.engine_path, self.profile.multipv,
                                                self.profile.clear_hash, self.plan.history)
            report.engine_id = self.engine_id
            for task in self.plan.tasks:
                if self.should_cancel():
                    prog.state = STATE_CANCELLED
                    break
                prog.current_chapter, prog.current_path = task.chapter, task.path
                try:
                    pa, cached = self._analysis(task)
                    if self.should_cancel():
                        raise _Cancelled()            # mitten in der Stellung abgebrochen: nicht werten
                    self._collect(task, pa, report)
                except _Cancelled:
                    prog.state = STATE_CANCELLED
                    break
                except Exception as exc:  # noqa: BLE001
                    if self.should_cancel():       # Abbruch-Folge (z. B. leere Teilantwort)
                        prog.state = STATE_CANCELLED
                        break
                    raise exc
                if pa.complete:
                    prog.done += 1
                    prog.from_cache += 1 if cached else 0
                else:
                    prog.incomplete += 1
                prog.elapsed_s = time.monotonic() - t0
                self.on_progress(prog)
                if time.monotonic() - last_save > self.SAVE_EVERY_S:
                    self.on_save()
                    last_save = time.monotonic()
            else:
                prog.state = STATE_DONE if prog.incomplete == 0 else STATE_DONE_PARTIAL
        except Exception as exc:  # noqa: BLE001 — Engine-Absturz o. Ä.: NIE als fertig ausgeben
            prog.state = STATE_FAILED
            report.message = f"{type(exc).__name__}: {exc}"
        finally:
            prog.elapsed_s = time.monotonic() - t0
            self.on_save()
        report.state = prog.state
        return report

    # -- Auswertung einer Stellung (je Fundstelle) --
    def _collect(self, task: PositionTask, pa: PositionAnalysis, report: TheoryReport) -> None:
        board = task.board()
        best = pa.best
        depth = pa.reached_depth
        opp_occ = [o for o in task.occurrences if o.kind == KIND_OPP]
        if opp_occ:
            # Gegnerstellung EINMAL je Stellung: vorhandene Antworten = alle Antworten
            # aus der GESAMTEN Auswahl (sonst gälte eine im Nachbarkapitel vorbereitete
            # Antwort fälschlich als »fehlend«).
            union = tuple(dict.fromkeys(u for o in opp_occ for u in o.moves))
            report.opponent.append(self._opp(task, board, pa, opp_occ[0], union,
                                             tuple(f"{o.chapter} · {o.path}" for o in opp_occ[1:])))
        for occ in task.occurrences:
            if occ.kind == KIND_OWN:
                for uci in occ.moves:
                    report.own.append(self._own(task, board, pa, chess.Move.from_uci(uci), occ))
            elif occ.kind == KIND_OPP:
                continue
            else:
                ev = pa.terminal_eval if pa.terminal else (best.eval if best else None)
                report.endpoints.append(EndpointResult(
                    occ.chapter, occ.path, occ.move_number, board.fen(), ev,
                    best.san if best else None, best.pv_san if best else (), pa.terminal,
                    depth, pa.complete))

    def _own(self, task, board, pa, move, occ) -> OwnMoveResult:
        best = pa.best
        cand = pa.candidate_for(move.uci())
        same = cand is not None
        complete = pa.complete
        if cand is None:
            cand, c_ok = self._root(task, board, move)
            complete = complete and c_ok
        verdict = ee.judge(best.eval, cand.eval, board.turn,
                           same_move=(best.move_uci == cand.move_uci)) if best else ee.Verdict(ee.OK, None)
        verdict = self.thresholds.verdict(verdict)
        mate = verdict.kind in (ee.MISSED_MATE, ee.INTO_MATE)
        prio = self.thresholds.priority(verdict.loss_cp, mate)
        cmp_loss = cmp_kind = None
        if (self.compare and not same and best is not None
                and PRIO_RANK[prio] >= PRIO_RANK[PRIO_HIGH]):
            v2 = self._compare(task, board, chess.Move.from_uci(best.move_uci), move)
            if v2 is not None:
                cmp_loss, cmp_kind = v2.loss_cp, v2.kind
        return OwnMoveResult(
            occ.chapter, occ.path, occ.move_number, board.fen(), move.uci(), board.san(move),
            best.move_uci if best else None, best.san if best else None, pa.candidates,
            cand.eval, best.eval if best else None, verdict.loss_cp, verdict.kind,
            min(x for x in (pa.reached_depth, cand.depth) if x is not None) if pa.reached_depth is not None else cand.depth,
            complete, same, prio, cmp_loss, cmp_kind)

    def _opp(self, task, board, pa, occ, replies, also_in=()) -> OpponentResult:
        opp = board.turn
        existing = []
        existing_evals = []
        complete = pa.complete
        for uci in replies:
            mv = chess.Move.from_uci(uci)
            cand = pa.candidate_for(uci)
            if cand is None:
                cand, ok = self._root(task, board, mv)
                complete = complete and ok
            existing.append((board.san(mv), cand.eval))
            existing_evals.append(cand.eval)
        best_existing = max(existing_evals, key=lambda e: e.for_side(opp)) if existing_evals else None
        missing = []
        for c in pa.candidates:
            if c.move_uci in replies:
                continue
            diff = None
            mate_flag = False
            if best_existing is not None:
                if c.eval.is_mate or best_existing.is_mate:
                    m_new = c.eval.mate_for(opp)
                    m_old = best_existing.mate_for(opp)
                    mate_flag = (m_new is not None and m_new > 0) and not (m_old is not None and m_old > 0)
                else:
                    diff = c.eval.cp_for(opp) - best_existing.cp_for(opp)
            prio = self.thresholds.priority(diff, mate_flag)
            missing.append(MissingReply(c.move_uci, c.san, c.eval, c.pv_san, diff, mate_flag, prio))
        top = max((m.priority for m in missing), key=lambda p: PRIO_RANK[p], default=PRIO_NONE)
        return OpponentResult(occ.chapter, occ.path, occ.move_number, board.fen(), pa.candidates,
                              tuple(existing), tuple(missing), pa.reached_depth, complete, top, also_in)


# --- Export-fähige Datenstruktur (der eigentliche Export folgt später) -----------
def _plain(obj):
    """Ergebnisobjekte rekursiv in JSON-taugliche Grunddaten umwandeln
    (Bewertungen in Weiß-Sicht, Kandidaten mit vollständiger Zugfolge)."""
    from dataclasses import fields, is_dataclass
    if isinstance(obj, ee.Evaluation):
        return obj.to_dict()
    if isinstance(obj, Candidate):
        return obj.to_dict()
    if is_dataclass(obj):
        return {f.name: _plain(getattr(obj, f.name)) for f in fields(obj)}
    if isinstance(obj, (list, tuple)):
        return [_plain(x) for x in obj]
    if isinstance(obj, set):
        return sorted(_plain(x) for x in obj)
    if isinstance(obj, dict):
        return {str(k): _plain(v) for k, v in obj.items()}
    if isinstance(obj, bool) or obj is None or isinstance(obj, (int, float, str)):
        return obj
    return str(obj)


def report_to_dict(report: TheoryReport) -> dict:
    """Vollständiger Bericht als verschachteltes dict (JSON-serialisierbar):
    Zustand, Fortschritt, Engine-Fingerabdruck, Profil, Farbe, Analyseart und
    alle Ergebniszeilen mit FEN, Pfad, Kandidaten, Bewertungen, Tiefe, Priorität."""
    d = _plain(report)
    d["color"] = "white" if report.color == chess.WHITE else "black"
    d["format"] = "opening-trainer-theory/1"
    return d
