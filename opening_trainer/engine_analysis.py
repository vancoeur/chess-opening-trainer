"""Analyse-Bausteine für den Theorie-Modus (ohne Qt).

- ``analyse_position``: MultiPV-Analyse einer Stellung mit vollständiger
  Hauptvariante je Kandidat und ehrlichem Vollständigkeits-Kennzeichen.
- ``analyse_move``: einen bestimmten Zug (z. B. den Repertoirezug) gezielt per
  ``root_moves`` bewerten — auch wenn er nicht unter den MultiPV-Kandidaten ist.
- ``evaluate_repertoire_move``: beides zusammen + Urteil (``engine_eval.judge``).
- ``engine_fingerprint``: Identität einer laufenden Engine für den
  Zwischenspeicher (Name, SHA-256 der Binärdatei, neuronale Netze inkl.
  externer NNUE-Dateien, ergebnisrelevante Optionen, MultiPV).

Zwei Analysearten:
- **stellungsbezogen** (Standard, ``history=False``): die Engine bekommt nur die
  FEN. Das Ergebnis hängt allein von der Stellung (inkl. 50-Züge-Zähler) ab und
  ist über Zugumstellungen hinweg wiederverwendbar.
- **historienbezogen** (``history=True``): die Engine bekommt den Zugverlauf
  (Wiederholungen zählen). Der Cache-Schlüssel enthält dann den Verlauf.

``clear_hash=True`` leert die Hash-Tabelle vor jeder Stellung: reproduzierbar,
unabhängig davon, was vorher gerechnet wurde (langsamer).
"""
from __future__ import annotations

import hashlib
import struct
import os
from dataclasses import dataclass
from pathlib import Path

import chess
import chess.engine

from opening_trainer.engine_eval import Evaluation, Verdict, judge

# Optionen ohne Einfluss auf das Suchergebnis (Protokoll, Zeitverwaltung, Anzeige).
_IRRELEVANT_OPTIONS = {"Debug Log File", "Ponder", "Move Overhead", "nodestime",
                       "UCI_ShowWDL", "NumaPolicy", "Clear Hash"}
_NETWORK_OPTIONS = ("EvalFile", "EvalFileSmall")

_sha_memo: dict = {}


_identity_memo: dict = {}


def file_sha256(path: str | Path) -> str | None:
    """SHA-256 einer Datei (Ergebnis je Pfad/Größe/Änderungszeit gemerkt, damit
    die ~100-MB-Engine nicht bei jedem Lauf neu gehasht wird). None, wenn nicht lesbar."""
    p = Path(path)
    try:
        st = p.stat()
    except OSError:
        return None
    memo_key = (str(p.resolve()), st.st_size, st.st_mtime_ns)
    if memo_key in _sha_memo:
        return _sha_memo[memo_key]
    h = hashlib.sha256()
    try:
        with open(p, "rb") as fh:
            for chunk in iter(lambda: fh.read(1 << 20), b""):
                h.update(chunk)
    except OSError:
        return None
    _sha_memo[memo_key] = h.hexdigest()
    return _sha_memo[memo_key]


def network_files(engine, engine_path: str | None) -> dict:
    """Je Netz-Option (EvalFile, EvalFileSmall): ``"embedded:<name>"``, wenn der
    eingebaute Standard verwendet wird, sonst ``"sha256:<hash>"`` der externen
    NNUE-Datei (gesucht wie Stockfish: absoluter Pfad, Arbeitsordner, Ordner der
    Engine) bzw. ``"missing:<name>"``."""
    out: dict = {}
    try:
        config = dict(engine.protocol.config)
    except AttributeError:
        config = {}
    for opt in _NETWORK_OPTIONS:
        spec = getattr(engine, "options", {}).get(opt) if hasattr(engine, "options") else None
        value = str(config.get(opt, spec.default if spec is not None else "") or "")
        default = str(spec.default) if spec is not None else None
        if not value or value == "<empty>":
            continue
        candidates = [Path(value)]
        if engine_path:
            candidates.append(Path(engine_path).parent / value)
        found = next((c for c in candidates if c.is_file()), None)
        if found is not None:
            out[opt] = f"sha256:{file_sha256(found)}"
        elif default is not None and value == default:
            out[opt] = f"embedded:{value}"            # im Binary eingebettet -> über Binary-Hash gedeckt
        else:
            out[opt] = f"missing:{value}"
    return out


def position_only(board: chess.Board) -> chess.Board:
    """Dieselbe Stellung ohne Zugverlauf (Engine bekommt nur die FEN)."""
    return chess.Board(board.fen(), chess960=board.chess960)


def position_key(board: chess.Board) -> str:
    """Vollständiger ergebnisrelevanter Stellungszustand: EPD (Figuren, Zugrecht,
    Rochaderechte, en passant) + 50-Züge-Zähler. Die Zugnummer ist irrelevant."""
    return f"{board.epd()} hmc{board.halfmove_clock}"


def analysis_key(board: chess.Board, history: bool = False) -> str:
    """Cache-Schlüssel der Stellung. Historienbezogen: zusätzlich Startstellung +
    kompletter Zugverlauf (Wiederholungen beeinflussen das Ergebnis)."""
    if not history:
        return position_key(board)
    root = board.root()
    trail = root.fen() + "|" + " ".join(m.uci() for m in board.move_stack)
    return f"{position_key(board)} hist:{hashlib.sha256(trail.encode()).hexdigest()[:16]}"


# Stockfish 18 der App: dieselben Rechenbytes, je nach macOS-Version anders signiert. Unter dieser
# Kennung liegen die bisherigen Analysen (SHA-256 der bis Dezember 2026 ausgelieferten Datei).
_KNOWN_BUILDS = {
    "5676a276dc1da99da657c968e2c0a2b1d3e86e113cea3579b40595632b887987":
        "7701f2224a3d34711629d0398ade63fc50261a70c282bec90f3e909326ec757f",
}


def _macho_sections(fh, base: int):
    """(Name, Dateioffset, Länge) aller Abschnitte eines 64-Bit-Mach-O ab ``base``."""
    fh.seek(base)
    head = fh.read(32)
    if len(head) < 32 or head[:4] != b"\xcf\xfa\xed\xfe":
        raise ValueError("kein Mach-O")
    cputype, cpusubtype, _type, ncmds, sizeofcmds = struct.unpack_from("<5I", head, 4)
    cmds = fh.read(sizeofcmds)
    pos, sections = 0, []
    for _ in range(ncmds):
        cmd, size = struct.unpack_from("<II", cmds, pos)
        if cmd == 0x19:                                                   # LC_SEGMENT_64
            nsects = struct.unpack_from("<I", cmds, pos + 64)[0]
            for i in range(nsects):
                at = pos + 72 + 80 * i
                length, offset = struct.unpack_from("<QI", cmds, at + 40)
                name = f"{cputype}.{cpusubtype}." + cmds[at:at + 32].hex()
                sections.append((name, base + offset if offset else 0, length))
        if size < 8:
            raise ValueError("kaputtes Mach-O")
        pos += size
    if not sections:
        raise ValueError("Mach-O ohne Abschnitte")
    return sections


def _macho_code_sha256(path: Path) -> str | None:
    """SHA-256 nur über Code und Daten eines Mach-O — unabhängig von der Signatur, die sich
    beim Bauen der App ändern kann. None, wenn es kein lesbares Mach-O ist."""
    try:
        with open(path, "rb") as fh:
            head = fh.read(8)
            if head[:4] == b"\xca\xfe\xba\xbe":                            # mehrere Prozessoren
                count = struct.unpack(">I", head[4:8])[0]
                if not 0 < count <= 8:
                    return None
                table = fh.read(20 * count)
                bases = [struct.unpack_from(">I", table, 20 * i + 8)[0] for i in range(count)]
            else:
                bases = [0]
            h = hashlib.sha256()
            for base in bases:
                for name, offset, length in _macho_sections(fh, base):
                    h.update(f"{name}:{length};".encode())
                    if not offset:                                        # nur Platzhalter (bss)
                        continue
                    fh.seek(offset)
                    while length:
                        chunk = fh.read(min(length, 1 << 20))
                        if not chunk:
                            return None
                        h.update(chunk)
                        length -= len(chunk)
    except (OSError, ValueError, struct.error):
        return None
    return h.hexdigest()


def binary_identity(path: str | Path) -> str | None:
    """Kennung der Engine-Datei für den Zwischenspeicher: beim Mac-Programm ohne Signatur,
    sonst die SHA-256 der ganzen Datei. None, wenn nicht lesbar."""
    p = Path(path)
    try:
        st = p.stat()
    except OSError:
        return None
    memo_key = (str(p.resolve()), st.st_size, st.st_mtime_ns)
    if memo_key not in _identity_memo:
        code = _macho_code_sha256(p)
        ident = _KNOWN_BUILDS.get(code, f"code:{code}") if code else file_sha256(p)
        if ident is None:
            return None
        _identity_memo[memo_key] = ident
    return _identity_memo[memo_key]


# Gespeicherte Theorieanalysen gelten unabhängig von Kernen und Speicher: gleiche Tiefe, gleicher Stockfish,
# die Werte schwanken höchstens so wie bei jedem erneuten Lauf mit mehreren Kernen (»Referenz« ausgenommen). Abgelegt wird unter diesen festen Werten (= Standardprofil, NICHT ändern:
# sonst findet die App die schon vorhandenen Rechnungen nicht mehr).
CACHE_SPEED = {"Threads": 4, "Hash": 256}


def engine_fingerprint(engine, path: str | None = None, multipv: int = 1,
                       clear_hash: bool = False, history: bool = False, speed: dict | None = None) -> str:
    """Kurzer, stabiler Schlüssel für »dieselbe Engine unter denselben Bedingungen«.

    Enthält: Name/Autor, Kennung der Binärdatei (``binary_identity``, falls Pfad bekannt), die
    verwendeten neuronalen Netze (eingebettet bzw. SHA-256 externer Dateien),
    alle ergebnisrelevanten UCI-Optionen, MultiPV, »Hash leeren« und die
    Analyseart (stellungs-/historienbezogen). ``speed`` ersetzt Kerne/Speicher (``CACHE_SPEED``)."""
    parts = [str(engine.id.get("name", "")), str(engine.id.get("author", ""))]
    if path:
        sha = binary_identity(path)
        parts.append(f"bin:{sha}" if sha else f"bin?:{path}")
    parts.append(repr(sorted(network_files(engine, path).items())))
    config = {}
    try:
        config = dict(engine.protocol.config)          # aktuelle, wirksame Werte
    except AttributeError:
        try:
            config = {k: o.default for k, o in engine.options.items()}
        except AttributeError:
            config = {}
    config.update({k: v for k, v in (speed or {}).items() if k in config})
    relevant = sorted((k, str(v)) for k, v in config.items()
                      if k not in _IRRELEVANT_OPTIONS and k != "MultiPV")
    parts.append(f"mpv:{int(multipv)}|clear:{int(bool(clear_hash))}|hist:{int(bool(history))}")
    digest = hashlib.sha256(repr((parts, relevant)).encode("utf-8")).hexdigest()[:16]
    name = str(engine.id.get("name", "engine"))
    return f"{name}#{digest}"


def engine_info(engine, path: str | None = None) -> dict:
    """Engine-Identifikation für Berichte/Export: Name, Autor, Version, Pfad,
    SHA-256 der Binärdatei, neuronale Netze und die wirksamen UCI-Optionen."""
    import re
    name = str(engine.id.get("name", ""))
    m = re.search(r"Stockfish\s+(\S+)", name)
    try:
        config = {k: v for k, v in dict(engine.protocol.config).items()}
    except AttributeError:
        config = {}
    options = {k: (v if isinstance(v, (int, float, str, bool)) or v is None else str(v))
               for k, v in sorted(config.items())
               if k not in _IRRELEVANT_OPTIONS and k != "MultiPV"}   # MultiPV: je Suche, steht im Profil
    return {"name": name, "author": str(engine.id.get("author", "")),
            "version": m.group(1) if m else "", "path": str(path or ""),
            "binary_sha256": file_sha256(path) if path else None,
            "networks": network_files(engine, path), "options": options}


def clear_hash(engine) -> None:
    """Hash-Tabelle der Engine leeren (UCI-Knopf »Clear Hash«), falls vorhanden."""
    try:
        if "Clear Hash" in engine.options:
            engine.configure({"Clear Hash": None})
    except (AttributeError, TypeError):
        pass


@dataclass(frozen=True)
class Candidate:
    rank: int                     # 1 = bester Zug (0 = per root_moves gerechneter Einzelzug)
    move_uci: str
    san: str
    eval: Evaluation              # Weiß-Sicht, nach diesem Zug (Suche ab der Stellung)
    pv_uci: tuple                 # vollständige Hauptvariante (UCI)
    pv_san: tuple                 # dieselbe in SAN
    depth: int
    seldepth: int | None = None

    def to_dict(self) -> dict:
        return {"rank": self.rank, "move": self.move_uci, "san": self.san,
                "eval": self.eval.to_dict(), "pv": list(self.pv_uci), "pv_san": list(self.pv_san),
                "depth": self.depth, "seldepth": self.seldepth}

    @classmethod
    def from_dict(cls, d: dict) -> "Candidate":
        return cls(rank=int(d["rank"]), move_uci=str(d["move"]), san=str(d["san"]),
                   eval=Evaluation.from_dict(d["eval"]), pv_uci=tuple(d["pv"]),
                   pv_san=tuple(d["pv_san"]), depth=int(d["depth"]),
                   seldepth=int(d["seldepth"]) if d.get("seldepth") is not None else None)


# Endstellung ohne legale Züge
CHECKMATE = "checkmate"
STALEMATE = "stalemate"


@dataclass(frozen=True)
class PositionAnalysis:
    fen: str
    engine_id: str
    depth_requested: int | None
    multipv_requested: int
    candidates: tuple             # Candidate, nach Rang
    complete: bool                # alle angeforderten Linien in voller Tiefe?
    terminal: str | None = None   # CHECKMATE / STALEMATE: Stellung ohne legale Züge
    history: bool = False         # historienbezogen analysiert?
    hash_cleared: bool = False    # Hash vor der Stellung geleert?

    @property
    def best(self) -> Candidate | None:
        return self.candidates[0] if self.candidates else None

    def candidate_for(self, move_uci: str) -> Candidate | None:
        return next((c for c in self.candidates if c.move_uci == move_uci), None)

    @property
    def terminal_eval(self) -> Evaluation | None:
        """Bewertung einer Endstellung (Weiß-Sicht): Matt bzw. Patt = 0."""
        if self.terminal == STALEMATE:
            return Evaluation.cp(0)
        if self.terminal == CHECKMATE:
            mated_white = chess.Board(self.fen).turn == chess.WHITE
            return Evaluation(-chess.engine.MateGiven if mated_white else chess.engine.MateGiven)
        return None

    @property
    def reached_depth(self) -> int | None:
        """Kleinste tatsächlich erreichte Tiefe über alle Kandidaten."""
        return min((c.depth for c in self.candidates), default=None)

    def to_dict(self) -> dict:
        return {"fen": self.fen, "engine_id": self.engine_id, "depth": self.depth_requested,
                "multipv": self.multipv_requested, "complete": self.complete,
                "terminal": self.terminal, "history": self.history, "hash_cleared": self.hash_cleared,
                "candidates": [c.to_dict() for c in self.candidates]}

    @classmethod
    def from_dict(cls, d: dict) -> "PositionAnalysis":
        return cls(fen=str(d["fen"]), engine_id=str(d["engine_id"]),
                   depth_requested=d.get("depth"), multipv_requested=int(d["multipv"]),
                   candidates=tuple(Candidate.from_dict(c) for c in d["candidates"]),
                   complete=bool(d["complete"]), terminal=d.get("terminal"),
                   history=bool(d.get("history", False)), hash_cleared=bool(d.get("hash_cleared", False)))


def _pv_san(board: chess.Board, pv) -> tuple:
    b = board.copy(stack=False)
    out = []
    for mv in pv:
        if mv not in b.legal_moves:
            break
        out.append(b.san(mv))
        b.push(mv)
    return tuple(out)


def _info_complete(info: dict, depth_requested: int | None) -> bool:
    """Vollständig = Bewertung + Zugfolge vorhanden und die verlangte Tiefe
    tatsächlich erreicht — AUCH bei Mattbewertungen (Red-Team: ein früh
    abgebrochenes Matt-Ergebnis ist nicht vollständig; Stockfish rechnet
    Mattlinien regulär bis zur verlangten Tiefe)."""
    if "score" not in info or not info.get("pv"):
        return False
    if depth_requested is None:
        return True
    return int(info.get("depth", 0)) >= depth_requested


def _candidate(board: chess.Board, info: dict, rank: int) -> Candidate:
    pv = list(info["pv"])
    return Candidate(rank=rank, move_uci=pv[0].uci(), san=board.san(pv[0]),
                     eval=Evaluation.from_pov(info["score"]),
                     pv_uci=tuple(m.uci() for m in pv), pv_san=_pv_san(board, pv),
                     depth=int(info.get("depth", 0)), seldepth=info.get("seldepth"))


def run_search(engine, board: chess.Board, limit: chess.engine.Limit, multipv: int | None = None,
               root_moves=None, should_stop=None):
    """Eine Engine-Suche, die sich auf Wunsch SOFORT abbrechen lässt.

    Ohne ``should_stop`` wie ``engine.analyse``. Mit ``should_stop`` läuft die Suche
    über ``engine.analysis`` und wird bei jeder Engine-Meldung gefragt; ein True
    stoppt die Engine (UCI ``stop``) — das Teilergebnis erreicht die verlangte
    Tiefe nicht und gilt damit als unvollständig (wird nie zwischengespeichert)."""
    kw = {}
    if multipv:
        kw["multipv"] = multipv
    if root_moves:
        kw["root_moves"] = root_moves
    if should_stop is None or not hasattr(engine, "analysis"):
        return engine.analyse(board, limit, **kw)
    with engine.analysis(board, limit, **kw) as an:
        for _info in an:
            if should_stop():
                an.stop()
                break
        infos = [dict(i) for i in an.multipv]
    if multipv:
        return infos
    return infos[0] if infos else {}


def _search_board(board: chess.Board, history: bool) -> chess.Board:
    return board.copy() if history else position_only(board)


def analyse_position(engine, board: chess.Board, limit: chess.engine.Limit,
                     multipv: int = 1, engine_id: str = "", history: bool = False,
                     clear_hash_first: bool = False, should_stop=None) -> PositionAnalysis:
    """MultiPV-Analyse der Stellung. ``complete`` ist nur True, wenn so viele
    Linien wie möglich (min(multipv, legale Züge)) mit Zugfolge vorliegen, jede
    die verlangte Tiefe erreicht hat und die Kandidaten verschiedene Züge sind.
    Endstellungen (Matt/Patt) sind vollständig, ohne Kandidaten."""
    b = _search_board(board, history)
    n_legal = b.legal_moves.count()
    if n_legal == 0:
        return PositionAnalysis(fen=b.fen(), engine_id=engine_id, depth_requested=limit.depth,
                                multipv_requested=int(multipv), candidates=(), complete=True,
                                terminal=CHECKMATE if b.is_check() else STALEMATE,
                                history=history, hash_cleared=clear_hash_first)
    if clear_hash_first:
        clear_hash(engine)
    want = max(1, min(int(multipv), n_legal))
    infos = run_search(engine, b, limit, multipv=max(1, int(multipv)), should_stop=should_stop)
    if isinstance(infos, dict):
        infos = [infos]
    cands = []
    complete = len(infos) >= want
    for rank, info in enumerate(infos, 1):
        if not info.get("pv"):
            complete = False
            continue
        if not _info_complete(info, limit.depth):
            complete = False
        cands.append(_candidate(b, info, rank))
    if len({c.move_uci for c in cands}) != len(cands):
        complete = False                      # doppelte Kandidaten = unvollständige MultiPV-Antwort
    return PositionAnalysis(fen=b.fen(), engine_id=engine_id, depth_requested=limit.depth,
                            multipv_requested=int(multipv), candidates=tuple(cands),
                            complete=complete and len(cands) >= want,
                            history=history, hash_cleared=clear_hash_first)


def analyse_move(engine, board: chess.Board, move: chess.Move,
                 limit: chess.engine.Limit, history: bool = False,
                 should_stop=None) -> tuple[Candidate, bool]:
    """Bewertet GENAU diesen Zug (``root_moves``) — unabhängig davon, ob er unter
    den MultiPV-Kandidaten ist. Rückgabe: (Kandidat, vollständig?)."""
    b = _search_board(board, history)
    if move not in b.legal_moves:
        raise ValueError(f"illegaler Zug {move.uci()} in {b.fen()}")
    info = run_search(engine, b, limit, root_moves=[move], should_stop=should_stop)
    if "score" not in info:
        raise _Interrupted()
    if not info.get("pv"):
        info = {**info, "pv": [move]}
    cand = _candidate(b, info, rank=0)
    return cand, _info_complete(info, limit.depth)


class _Interrupted(Exception):
    """Suche wurde abgebrochen, bevor die Engine überhaupt eine Bewertung lieferte."""


@dataclass(frozen=True)
class MoveEvaluation:
    analysis: PositionAnalysis
    played: Candidate
    played_complete: bool
    verdict: Verdict
    from_multipv: bool            # True: Zug war unter den MultiPV-Kandidaten (gleiche Suche)

    @property
    def complete(self) -> bool:
        return self.analysis.complete and self.played_complete

    @property
    def same_search(self) -> bool:
        """Wurden bester Zug und Repertoirezug in DERSELBEN Suche bewertet?
        Nein (separater root_moves-Lauf) = abweichende Suchbedingungen."""
        return self.from_multipv


def evaluate_repertoire_move(engine, board: chess.Board, move: chess.Move,
                             limit: chess.engine.Limit, multipv: int = 1,
                             engine_id: str = "", history: bool = False,
                             clear_hash_first: bool = False,
                             analysis: PositionAnalysis | None = None) -> MoveEvaluation:
    """Stellung per MultiPV analysieren (oder eine schon vorhandene ``analysis``
    nutzen) und den Repertoirezug beurteilen. Ist der Zug kein Kandidat, wird er
    separat per ``root_moves`` gerechnet (``same_search=False``)."""
    pa = analysis or analyse_position(engine, board, limit, multipv, engine_id, history,
                                      clear_hash_first)
    mover = board.turn
    played = pa.candidate_for(move.uci())
    from_mpv = played is not None
    played_complete = pa.complete
    if played is None:
        played, played_complete = analyse_move(engine, board, move, limit, history)
    best = pa.best
    if best is None:
        verdict = Verdict("ok", None)
    else:
        verdict = judge(best.eval, played.eval, mover, same_move=(best.move_uci == played.move_uci))
    return MoveEvaluation(pa, played, played_complete, verdict, from_mpv)
