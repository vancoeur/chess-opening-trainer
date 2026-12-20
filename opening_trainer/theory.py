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
                                             CACHE_SPEED, engine_fingerprint, position_only, _candidate,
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
DEFAULT_MAX_PLIES = 20          # Standard-Halbzug-Grenze der Theorieanalyse (None = unbegrenzt)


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

    def to_dict(self) -> dict:
        return {"investigate": self.investigate, "high": self.high, "urgent": self.urgent}


@dataclass(frozen=True)
class AbsThresholds:
    """Absolute Stellungsqualität: NACHTEIL der Repertoirefarbe in Centibauern
    (Auftrag 4: <50 keine Warnung, 50–99 untersuchen, 100–149 hoch, ab 150 dringend,
    erzwungenes gegnerisches Matt gesondert). Nur zur Priorisierung — nie Ablehnung."""
    investigate: int = 50
    high: int = 100
    urgent: int = 150

    def disadvantage(self, ev: ee.Evaluation | None, color: chess.Color) -> int | None:
        """Nachteil der Farbe ``color`` in cp (positiv = schlechter, negativ = Vorteil);
        None ohne Bewertung oder bei Matt."""
        if ev is None or ev.is_mate:
            return None
        return -int(ev.cp_for(color))

    def priority(self, ev: ee.Evaluation | None, color: chess.Color) -> str:
        if ev is None:
            return PRIO_NONE
        if ev.is_mate:
            return PRIO_MATE if ev.is_lost_for(color) else PRIO_NONE
        d = self.disadvantage(ev, color)
        if d < self.investigate:
            return PRIO_NONE
        if d < self.high:
            return PRIO_CHECK
        if d < self.urgent:
            return PRIO_HIGH
        return PRIO_URGENT

    def to_dict(self) -> dict:
        return {"investigate": self.investigate, "high": self.high, "urgent": self.urgent}


@dataclass(frozen=True)
class ThresholdSettings:
    """Beide Schwellen-Sätze + Halbzug-Grenze, gespeichert in ``theory_settings.json``
    (Datenordner). ``max_plies`` = nur Stellungen mit weniger als so vielen Halbzügen
    davor prüfen; ``None`` = unbegrenzt."""
    relative: Thresholds = Thresholds()
    absolute: AbsThresholds = AbsThresholds()
    max_plies: int | None = DEFAULT_MAX_PLIES

    def to_dict(self) -> dict:
        return {"relative": self.relative.to_dict(), "absolute": self.absolute.to_dict(),
                "max_plies": self.max_plies}

    @classmethod
    def from_dict(cls, d) -> "ThresholdSettings":
        def mk(kind, raw, default):
            try:
                vals = (int(raw["investigate"]), int(raw["high"]), int(raw["urgent"]))
            except (KeyError, TypeError, ValueError):
                return default
            if not (0 <= vals[0] <= vals[1] <= vals[2] <= 100_000):
                return default                       # unsinnige Reihenfolge -> Standard
            # Schwellen ordnen, sie verstecken nichts: ab dem Standardwert ist alles ein Befund
            return kind(min(vals[0], default.investigate), *vals[1:])
        d = d if isinstance(d, dict) else {}
        mp = DEFAULT_MAX_PLIES                         # Altdatei / unsinniger Wert -> Standard
        if "max_plies" in d:
            raw = d["max_plies"]
            if raw is None:
                mp = None
            elif isinstance(raw, int) and not isinstance(raw, bool) and 1 <= raw <= 9999:
                mp = raw
        return cls(mk(Thresholds, d.get("relative"), Thresholds()),
                   mk(AbsThresholds, d.get("absolute"), AbsThresholds()), mp)

    @classmethod
    def load(cls, path) -> "ThresholdSettings":
        import json
        try:
            with open(path, encoding="utf-8") as fh:
                return cls.from_dict(json.load(fh))
        except (OSError, ValueError):
            return cls()

    def save(self, path) -> None:
        import json
        from opening_trainer.atomic_io import atomic_write_text
        atomic_write_text(path, json.dumps(self.to_dict(), indent=2))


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
    history_uci: tuple = ()       # Zugfolge von der Kapitel-Startstellung bis hierher (uci)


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
    max_plies: int | None = None  # Halbzug-Grenze (None = unbegrenzt)

    @property
    def total(self) -> int:
        return len(self.tasks)


def _label(board: chess.Board, move: chess.Move) -> str:
    dots = "." if board.turn == chess.WHITE else "…"
    return f"{board.fullmove_number}{dots}{board.san(move)}"


def build_plan(trees, color: chess.Color, history: bool = False,
               max_plies: int | None = None) -> TheoryPlan:
    """Sammelt alle Stellungen der Bäume (iterativ). ``color`` = Repertoirefarbe
    (wessen Züge die »eigenen« sind). Ungültige Startstellungen und illegale
    Baumzüge werden übersprungen (die strenge PGN-Freigabe verhindert sie vorher).
    ``max_plies``: nur Stellungen mit weniger als so vielen Halbzügen davor (ihre Züge
    liegen innerhalb der Grenze). Tiefere Stellungen werden weder geplant noch gemeldet;
    ein nur durch die Grenze endender Zweig zählt NICHT als »Linie endet«. Der
    Zwischenspeicher-Schlüssel bleibt unberührt."""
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
            if max_plies is not None and len(moves) >= max_plies:
                continue                                   # jenseits der Grenze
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
                                               board.fullmove_number, kind, mv_ucis, tuple(moves)))
            n_occ += 1
            for child, mv in reversed(kids):               # Hauptlinie zuerst abarbeiten
                nb = board.copy(stack=history)             # historienbezogen: Verlauf mitführen
                lbl = _label(board, mv)
                nb.push(mv)
                stack.append((child.id, nb, moves + (mv.uci(),), labels + (lbl,)))
    return TheoryPlan(color=color, history=history, tasks=[tasks[k] for k in order],
                      chapters=chapters, occurrences=n_occ, max_plies=max_plies)


@dataclass(frozen=True)
class PlanPreview:
    """Mengenvorschau ohne Engine: Stellungen mit und ohne Halbzug-Grenze."""
    total_unlimited: int
    total_limited: int
    cached_limited: int           # davon schon vollständig im Zwischenspeicher (bei gleicher Tiefe)
    max_plies: int | None


def content_key(trees, max_plies: int | None) -> tuple:
    """Was an den Kapiteln geprüft wird: Name und alle Züge bis zur Grenze, unabhängig von der Reihenfolge.
    Ändert sich das Repertoire nach der Analyse, ändert sich dieser Schlüssel."""
    out = []
    for tr in trees:
        seen, stack = set(), [(tr.root_id, 0, 0)]
        while stack:
            nid, path, n = stack.pop()
            if max_plies is not None and n >= max_plies:
                continue
            for c in tr.children_of(nid):
                p = hash((path, c.move_uci))
                seen.add(p)
                stack.append((c.id, p, n + 1))
        out.append((tr.name, tr.start_fen, hash(frozenset(seen))))
    return tuple(sorted(out, key=repr))


def plan_preview(trees, color: chess.Color, history: bool, max_plies: int | None,
                 cache=None, depth: int | None = None, multipv: int | None = None,
                 clear_hash: bool | None = None, engine_ids=None) -> PlanPreview:
    full = build_plan(trees, color, history)
    lim = full if max_plies is None else build_plan(trees, color, history, max_plies)
    cached = 0
    if cache is not None and depth is not None:
        from opening_trainer.analysis_cache import cached_position_keys
        have = cached_position_keys(cache, depth, multipv, clear_hash, engine_ids)
        cached = sum(1 for t in lim.tasks if t.key in have)
    return PlanPreview(full.total, lim.total, cached, max_plies)


def seconds_per_position(p) -> float | None:
    """Gemessene Rechenzeit je NEU gerechneter Stellung aus einem früheren Lauf (sonst None)."""
    if p is None:
        return None
    fresh = int(p.done) - int(p.from_cache)
    if fresh <= 0 or float(p.elapsed_s) <= 0:
        return None
    return float(p.elapsed_s) / fresh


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
    compare_best_eval: ee.Evaluation | None = None   # Kontrollsuche: bester Zug (Weiß-Sicht)
    compare_move_eval: ee.Evaluation | None = None   # Kontrollsuche: Repertoirezug (Weiß-Sicht)
    position_key: str = ""                 # eindeutige Stellungskennung (Analyse-Schlüssel)
    mover: str = ""                        # ziehende Farbe "white"/"black"
    abs_disadvantage_cp: int | None = None # absolute Stellungsqualität NACH dem Repertoirezug:
                                           # Nachteil der Repertoirefarbe in cp (None bei Matt)
    abs_priority: str = PRIO_NONE          # Prüfpriorität der absoluten Stellungsqualität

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
    position_key: str = ""
    mover: str = ""
    abs_eval: ee.Evaluation | None = None  # Stellungswert bei bestem Gegenspiel (Weiß-Sicht)
    abs_disadvantage_cp: int | None = None
    abs_priority: str = PRIO_NONE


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
    position_key: str = ""
    mover: str = ""
    abs_disadvantage_cp: int | None = None
    abs_priority: str = PRIO_NONE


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
    # --- Metadaten (Auftrag 4: Export/Speicherung) ---
    analysis_id: str = ""
    started_at: str = ""          # ISO-8601 mit Zeitzone
    finished_at: str = ""
    profile: dict = field(default_factory=dict)          # vollständiges Analyseprofil
    engine_info: dict = field(default_factory=dict)      # Name, Version, Binary-SHA, NNUE, Optionen
    thresholds: dict = field(default_factory=dict)       # relativ + absolut
    compare_same_conditions: bool = True
    chapters: list = field(default_factory=list)         # ausgewählte Kapitel
    occurrences: int = 0                                 # Fundstellen vor dem Zusammenlegen
    max_plies: int | None = None                         # Halbzug-Grenze des Laufs (None = unbegrenzt)
    positions: list = field(default_factory=list)        # je eindeutige Stellung: Fundstellen + Status
    sources: list = field(default_factory=list)          # PGN-Quellen [{file, path, sha256}] (von der Oberfläche)
    pgn_validation: dict = field(default_factory=dict)   # Freigabe-Status zum Startzeitpunkt
    reference: list = field(default_factory=list)        # ReferenceResult (gezielte Nachanalysen)
    database: object = None                              # theory_db.DbAnalysis (Auftrag 5) oder None
    db_runs: list = field(default_factory=list)          # weitere Datenbankläufe (Zeiträume, Nachabfragen)
    revision: object = None                              # revision.RevisionState (Auftrag 6) oder None

    @property
    def is_complete(self) -> bool:
        return self.state == STATE_DONE


# --- Lauf -----------------------------------------------------------------------
class _Cancelled(Exception):
    """Abbruch während einer Stellung (die Stellung zählt dann nicht)."""

def _side(color: chess.Color) -> str:
    return "white" if color == chess.WHITE else "black"


def _now_iso() -> str:
    from datetime import datetime
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _score_for(ev: ee.Evaluation | None, color: chess.Color):
    return None if ev is None else ev.for_side(color)


def _rollback(report: "TheoryReport", marks: tuple) -> None:
    del report.own[marks[0]:]
    del report.opponent[marks[1]:]
    del report.endpoints[marks[2]:]


def history_hash(root_fen: str, history_uci) -> str:
    """SHA-256 über Startstellung + Zugfolge — dieselbe Grundlage wie der Schlüssel
    historienbezogener Analysen (``analysis_key`` nutzt die ersten 16 Zeichen)."""
    import hashlib
    return hashlib.sha256((root_fen + "|" + " ".join(history_uci)).encode()).hexdigest()


def _position_entry(task: PositionTask, st) -> dict:
    """Eine eindeutige Stellung mit ALLEN Variantenfundstellen und ihrem Status."""
    b = task.board()
    analysed = st is not None
    root_fen = b.root().fen()
    return {"position_key": task.key, "fen": b.fen(), "to_move": _side(b.turn),
            "root_fen": root_fen, "history_uci": list(task.moves_uci),
            "history_hash": history_hash(root_fen, task.moves_uci),
            "kinds": sorted(task.kinds),
            "status": ("complete" if st[0] else "incomplete") if analysed else "unchecked",
            "from_cache": bool(st[1]) if analysed else False,
            "reached_depth": st[2] if analysed else None,
            "occurrences": [{"chapter": o.chapter, "path": o.path, "move_number": o.move_number,
                             "kind": o.kind, "moves": list(o.moves), "history_uci": list(o.history_uci)}
                            for o in task.occurrences]}


class TheoryRunner:
    """Führt einen Plan aus. ``engine`` = laufende UCI-Engine (python-chess),
    ``cache`` = ``AnalysisCache`` (optional), ``should_cancel`` wird vor jeder
    Stellung gefragt, ``on_progress(Progress)`` nach jeder Stellung,
    ``on_save()`` periodisch (Zwischenstand sichern)."""

    SAVE_EVERY_S = 3.0

    def __init__(self, plan: TheoryPlan, engine, profile, engine_path: str | None = None,
                 cache=None, thresholds: Thresholds | None = None,
                 on_progress=None, should_cancel=None, on_save=None,
                 compare_same_conditions: bool = True,
                 abs_thresholds: AbsThresholds | None = None) -> None:
        self.plan = plan
        self.engine = engine
        self.profile = profile
        self.engine_path = engine_path
        self.cache = cache
        self.thresholds = thresholds or Thresholds()
        self.abs_thresholds = abs_thresholds or AbsThresholds()
        self.on_progress = on_progress or (lambda p: None)
        self.should_cancel = should_cancel or (lambda: False)
        self.on_save = on_save or (lambda: None)
        self.compare = compare_same_conditions
        self.limit = profile.limit()
        self.engine_id = ""
        self.cache_id = ""              # Ablage im Zwischenspeicher: ohne Kerne/Speicher
        self._task_depth: int | None = None

    # -- Cache-Helfer --
    def _depth(self) -> int:
        """Suchtiefe der laufenden Stellung: die des Profils — oder die größere einer gespeicherten
        Analyse. Zusatzsuchen rechnen gleich tief, sonst wären ihre Werte nicht vergleichbar."""
        return int(self._task_depth or self.profile.depth)

    def _use_depth(self, depth: int | None) -> None:
        from dataclasses import replace as _replace
        self._task_depth = depth
        self.limit = (self.profile if depth is None else _replace(self.profile, depth=int(depth))).limit()

    def _cached(self, find):
        """Im Zwischenspeicher suchen: unabhängig von Kernen/Speicher, sonst unter der genauen Kennung (Altbestand)."""
        if self.cache is None:
            return None
        hit = find(self._key_id())
        return hit if hit is not None or self._key_id() == self.engine_id else find(self.engine_id)

    def _key_id(self) -> str:
        return self.cache_id or self.engine_id

    def _analysis(self, task: PositionTask) -> tuple[PositionAnalysis, bool]:
        board = task.board()
        self._use_depth(None)
        hit = self._cached(lambda eid: self.cache.analysis(eid, self._depth(), task.key))
        if hit is not None:
            try:
                pa = PositionAnalysis.from_dict(hit)
                self._use_depth(max(int(pa.depth_requested or 0), self._depth()))
                return pa, True
            except (KeyError, TypeError, ValueError):
                pass
        pa = analyse_position(self.engine, board, self.limit, self.profile.multipv,
                              self.engine_id, history=self.plan.history,
                              clear_hash_first=self.profile.clear_hash,
                              should_stop=self.should_cancel)
        if self.cache is not None:
            self.cache.put_analysis(self._key_id(), self._depth(), task.key, pa.to_dict())
        return pa, False

    def _root(self, task: PositionTask, board: chess.Board, move: chess.Move) -> tuple[Candidate, bool]:
        hit = self._cached(lambda eid: self.cache.root_move(eid, self._depth(), task.key, move.uci()))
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
            self.cache.put_root_move(self._key_id(), self._depth(), task.key, move.uci(),
                                     cand.to_dict(), complete)
        return cand, complete

    def _compare(self, task: PositionTask, board: chess.Board, best: chess.Move,
                 rep: chess.Move):
        """Bester Zug und Repertoirezug in EINER Suche (root_moves=[beide], MultiPV 2)
        -> Vergleich unter gleichen Suchbedingungen."""
        key = f"cmp:{best.uci()},{rep.uci()}"
        data = self._cached(lambda eid: self.cache.root_move(eid, self._depth(), task.key, key))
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
                self.cache.put_root_move(self._key_id(), self._depth(), task.key, key, data, complete)
        b_ev = Candidate.from_dict(data[best.uci()]).eval
        r_ev = Candidate.from_dict(data[rep.uci()]).eval
        return self.thresholds.verdict(ee.judge(b_ev, r_ev, board.turn)), b_ev, r_ev

    # -- Hauptschleife --
    def run(self) -> TheoryReport:
        prog = Progress(total=self.plan.total, state=STATE_RUNNING)
        import uuid
        from dataclasses import asdict
        report = TheoryReport(state=STATE_RUNNING, progress=prog, profile_key=self.profile.key,
                              color=self.plan.color, history=self.plan.history,
                              analysis_id=uuid.uuid4().hex, started_at=_now_iso(),
                              profile=asdict(self.profile),
                              thresholds={"relative": self.thresholds.to_dict(),
                                          "absolute": self.abs_thresholds.to_dict()},
                              compare_same_conditions=self.compare,
                              chapters=list(self.plan.chapters), occurrences=self.plan.occurrences,
                              max_plies=self.plan.max_plies)
        status: dict = {}                     # Stellungsschlüssel -> (vollständig, aus Cache, Tiefe)
        t0 = time.monotonic()
        last_save = t0
        try:
            try:
                self.engine.configure(self.profile.engine_options())
            except Exception:  # noqa: BLE001 — Engine ohne diese Optionen: Werkseinstellung
                pass
            self.engine_id = engine_fingerprint(self.engine, self.engine_path, self.profile.multipv,
                                                self.profile.clear_hash, self.plan.history)
            # »Referenz« (Hash leeren) verspricht wiederholbare Ergebnisse: dort zählen auch Kerne und Speicher
            self.cache_id = self.engine_id if self.profile.clear_hash else engine_fingerprint(
                self.engine, self.engine_path, self.profile.multipv, False, self.plan.history, CACHE_SPEED)
            report.engine_id = self.engine_id
            try:
                from opening_trainer.engine_analysis import engine_info
                report.engine_info = engine_info(self.engine, self.engine_path)
            except Exception:  # noqa: BLE001 — Ersatz-Engines in Tests
                report.engine_info = {"name": str(getattr(self.engine, "id", {}).get("name", ""))}
            for task in self.plan.tasks:
                if self.should_cancel():
                    prog.state = STATE_CANCELLED
                    break
                prog.current_chapter, prog.current_path = task.chapter, task.path
                marks = (len(report.own), len(report.opponent), len(report.endpoints))
                try:
                    pa, cached = self._analysis(task)
                    if self.should_cancel():
                        raise _Cancelled()            # mitten in der Stellung abgebrochen: nicht werten
                    self._collect(task, pa, report)
                    if self.should_cancel():
                        raise _Cancelled()            # Abbruch während einer Zusatzsuche: Stellung nicht werten
                except _Cancelled:
                    _rollback(report, marks)          # keine halben Ergebnisse einer ungeprüften Stellung
                    prog.state = STATE_CANCELLED
                    break
                except Exception as exc:  # noqa: BLE001
                    _rollback(report, marks)
                    if self.should_cancel():       # Abbruch-Folge (z. B. leere Teilantwort)
                        prog.state = STATE_CANCELLED
                        break
                    raise exc
                # Stellung nur dann »vollständig«, wenn die MultiPV-Suche UND alle Zusatzsuchen
                # (root_moves für Repertoirezüge/Antworten) die verlangte Tiefe erreicht haben.
                rows = report.own[marks[0]:] + report.opponent[marks[1]:] + report.endpoints[marks[2]:]
                task_complete = pa.complete and all(r.complete for r in rows)
                status[task.key] = (task_complete, cached and task_complete, pa.reached_depth)
                if task_complete:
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
        report.finished_at = _now_iso()
        report.positions = [_position_entry(t, status.get(t.key)) for t in self.plan.tasks]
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
                    depth, pa.complete, task.key, _side(board.turn),
                    self.abs_thresholds.disadvantage(ev, self.plan.color),
                    self.abs_thresholds.priority(ev, self.plan.color)))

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
        cmp_loss = cmp_kind = cmp_b = cmp_r = None
        if (self.compare and not same and best is not None
                # feste Grenze dazu: eine hochgestellte Schwelle darf die Kontrollsuche nicht ausschalten
                and (PRIO_RANK[prio] >= PRIO_RANK[PRIO_HIGH] or (verdict.loss_cp or 0) >= Thresholds().high)):
            res = self._compare(task, board, chess.Move.from_uci(best.move_uci), move)
            if res is not None:
                v2, cmp_b, cmp_r = res
                cmp_loss, cmp_kind = v2.loss_cp, v2.kind
        rep_color = self.plan.color
        return OwnMoveResult(
            occ.chapter, occ.path, occ.move_number, board.fen(), move.uci(), board.san(move),
            best.move_uci if best else None, best.san if best else None, pa.candidates,
            cand.eval, best.eval if best else None, verdict.loss_cp, verdict.kind,
            min(x for x in (pa.reached_depth, cand.depth) if x is not None) if pa.reached_depth is not None else cand.depth,
            complete, same, prio, cmp_loss, cmp_kind, cmp_b, cmp_r,
            task.key, _side(board.turn),
            self.abs_thresholds.disadvantage(cand.eval, rep_color),
            self.abs_thresholds.priority(cand.eval, rep_color))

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
        abs_ev = pa.best.eval if pa.best else pa.terminal_eval
        rep_color = self.plan.color
        return OpponentResult(occ.chapter, occ.path, occ.move_number, board.fen(), pa.candidates,
                              tuple(existing), tuple(missing), pa.reached_depth, complete, top, also_in,
                              task.key, _side(opp), abs_ev,
                              self.abs_thresholds.disadvantage(abs_ev, rep_color),
                              self.abs_thresholds.priority(abs_ev, rep_color))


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


# --- Referenzanalyse kritischer Stellungen (Auftrag 4, Abschnitt 8) ---------------
@dataclass(frozen=True)
class ReferenceResult:
    """Gezielte Nachanalyse EINER Stellung mit dem Referenzprofil. Das frühere
    Ergebnis steht unverändert in ``previous`` (und im Bericht) — nichts wird
    stillschweigend überschrieben; jede Nachanalyse wird zusätzlich angehängt."""
    position_key: str
    fen: str
    chapter: str
    path: str
    move_uci: str | None          # Repertoirezug (nur bei eigenen Zügen)
    move_san: str | None
    analysed_at: str
    profile: dict
    engine_id: str
    candidates: tuple             # uneingeschränkte Kandidatensuche (MultiPV)
    cmp_best_eval: ee.Evaluation | None = None   # gezielter Vergleich bester Zug ⇔ Repertoirezug
    cmp_move_eval: ee.Evaluation | None = None
    cmp_loss_cp: int | None = None
    cmp_verdict: str | None = None
    previous: dict = field(default_factory=dict)
    complete: bool = False
    history: bool = False                 # mit Zugverlauf (Wiederholungen) gerechnet?
    root_fen: str = ""
    history_uci: tuple = ()


def board_for(position: dict | None, fen: str) -> chess.Board:
    """Stellung mit Zugverlauf aus einem Positions-Eintrag (root_fen + history_uci)
    wiederherstellen; ohne Eintrag nur die FEN."""
    if position and position.get("root_fen"):
        b = chess.Board(position["root_fen"])
        for u in position.get("history_uci", []):
            b.push_uci(u)
        if b.fen() == fen:
            return b
    return chess.Board(fen)


def previous_snapshot(obj) -> dict:
    """Das bisherige Ergebnis einer Tabellenzeile als unveränderliche Momentaufnahme."""
    from opening_trainer.theory_export import eval_json
    if isinstance(obj, OwnMoveResult):
        return {"kind": "own_move", "best_san": obj.best_san, "best_eval": eval_json(obj.best_eval),
                "move_eval": eval_json(obj.move_eval), "loss_cp": obj.loss_cp, "verdict": obj.verdict,
                "priority": obj.priority, "abs_priority": obj.abs_priority,
                "reached_depth": obj.reached_depth, "control_loss_cp": obj.compare_loss_cp}
    if isinstance(obj, OpponentResult):
        best = obj.strongest[0] if obj.strongest else None
        return {"kind": "opponent", "best_san": best.san if best else None,
                "best_eval": eval_json(best.eval) if best else None, "priority": obj.priority,
                "abs_priority": obj.abs_priority, "reached_depth": obj.reached_depth}
    return {"kind": "endpoint", "best_san": obj.best_san, "eval": eval_json(obj.eval),
            "abs_priority": obj.abs_priority, "reached_depth": obj.reached_depth}


def reference_analysis(engine, obj, profile, engine_path: str | None = None,
                       history: bool = False, thresholds: Thresholds | None = None,
                       should_stop=None, board: chess.Board | None = None) -> ReferenceResult:
    """Nachanalyse der Stellung einer Ergebniszeile (``obj``) mit ``profile``
    (in der Regel »Referenz«: 1 Thread, Hash leeren, große Tiefe):
    1. uneingeschränkte Kandidatensuche (MultiPV des Profils),
    2. bei eigenen Zügen zusätzlich bester Kandidat ⇔ Repertoirezug in EINER Suche."""
    from dataclasses import asdict
    from opening_trainer.engine_analysis import run_search
    thresholds = thresholds or Thresholds()
    should_stop = should_stop or (lambda: False)
    try:
        engine.configure(profile.engine_options())
    except Exception:  # noqa: BLE001
        pass
    board = board if board is not None else chess.Board(obj.fen)
    history = bool(history and board.move_stack)
    eid = engine_fingerprint(engine, engine_path, profile.multipv, profile.clear_hash, history)
    pa = analyse_position(engine, board, profile.limit(), profile.multipv, history=history,
                          clear_hash_first=profile.clear_hash, should_stop=should_stop)
    complete = pa.complete
    move_uci = getattr(obj, "move_uci", None) if isinstance(obj, OwnMoveResult) else None
    move_san = obj.move_san if move_uci else None
    cb = cm = None
    loss = verdict = None
    if move_uci and pa.best is not None and not should_stop():
        best_mv = chess.Move.from_uci(pa.best.move_uci)
        rep_mv = chess.Move.from_uci(move_uci)
        if best_mv == rep_mv:
            cb = cm = pa.best.eval
            loss, verdict = 0, ee.OK
        else:
            if profile.clear_hash:
                from opening_trainer.engine_analysis import clear_hash
                clear_hash(engine)
            infos = run_search(engine, board.copy() if history else position_only(board), profile.limit(),
                               multipv=2, root_moves=[best_mv, rep_mv], should_stop=should_stop)
            if isinstance(infos, dict):
                infos = [infos]
            got = {}
            for info in infos:
                if info.get("pv"):
                    complete = complete and _info_complete(info, profile.depth)
                    got[info["pv"][0].uci()] = _candidate(board, info, 0)
                else:
                    complete = False
            if best_mv.uci() in got and rep_mv.uci() in got:
                cb, cm = got[best_mv.uci()].eval, got[rep_mv.uci()].eval
                v = thresholds.verdict(ee.judge(cb, cm, board.turn))
                loss, verdict = v.loss_cp, v.kind
            else:
                complete = False
    return ReferenceResult(
        getattr(obj, "position_key", "") or analysis_key(board, False), obj.fen, obj.chapter,
        obj.path, move_uci, move_san, _now_iso(), asdict(profile), eid, pa.candidates,
        cb, cm, loss, verdict, previous_snapshot(obj), bool(complete and not should_stop()),
        history, board.root().fen(), tuple(m.uci() for m in board.move_stack))
