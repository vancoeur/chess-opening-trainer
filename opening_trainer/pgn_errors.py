"""PGN-Fehlerprotokoll: was beim Einlesen NICHT (vollständig) übernommen wurde.

python-chess liest eine PGN fehlertolerant: an einem illegalen oder unlesbaren Zug
bricht es die betroffene Variante still ab und merkt sich nur eine Fehlerliste
ohne Ort. Dieses Modul sorgt dafür, dass jeder solche Fall mit Datei, Kapitel,
Variantenpfad, Zugnummer, fehlerhaftem Zug und Ursache festgehalten wird — damit
nichts unbemerkt verkürzt, leer oder gar nicht ins Repertoire gelangt.

Rein (kein Qt); die Oberfläche formatiert ``PgnIssue`` nur noch für die Anzeige.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from io import StringIO

import chess
import chess.pgn

# Art des Problems (stabile Schlüssel; die Oberfläche übersetzt sie).
ILLEGAL_MOVE = "illegal_move"          # Zug in dieser Stellung nicht erlaubt
AMBIGUOUS_MOVE = "ambiguous_move"      # Zug passt auf mehrere Figuren
INVALID_MOVE = "invalid_move"          # Zeichenfolge ist kein lesbarer Zug
BAD_START = "bad_start_position"       # FEN-Kopf ungültig -> Kapitel nicht übernommen
EMPTY_CHAPTER = "empty_chapter"        # Kapitel ohne einen einzigen Zug -> nicht übernommen
UNREADABLE_FILE = "unreadable_file"    # Datei nicht lesbar -> komplett nicht übernommen
MISSING_SOURCE = "missing_source"      # geladene Quelle existiert nicht mehr
OTHER = "other"

# Kapitel, die wegen des Problems GAR NICHT übernommen werden.
SKIPPED_KINDS = {BAD_START, EMPTY_CHAPTER, UNREADABLE_FILE, MISSING_SOURCE}

_RESULT_TOKENS = {"*", "1-0", "0-1", "1/2-1/2"}
_SAN_RE = re.compile(r"san: '([^']*)'")


@dataclass(frozen=True)
class PgnIssue:
    file: str                    # Dateiname (ohne Ordner)
    chapter: str                 # Kapitelname ("" = betrifft die ganze Datei)
    kind: str                    # siehe Konstanten oben
    detail: str = ""             # technische Ursache (Original-Meldung, gekürzt)
    path: str = ""               # Zugfolge bis zur Fehlerstelle, z. B. »1.e4 1…c5«
    move_number: int | None = None
    bad_move: str = ""           # der beanstandete Zug, wie er in der PGN steht
    variation_depth: int = 0     # 0 = Hauptlinie, 1 = Nebenvariante, 2 = Variante in Variante …

    @property
    def skipped(self) -> bool:
        """True = Kapitel/Datei wurde gar nicht übernommen; sonst nur ab der
        Fehlerstelle abgeschnitten (der gültige Teil davor ist im Repertoire)."""
        return self.kind in SKIPPED_KINDS


def kind_of_error(error: Exception) -> str:
    if isinstance(error, chess.AmbiguousMoveError):
        return AMBIGUOUS_MOVE
    if isinstance(error, chess.IllegalMoveError):
        return ILLEGAL_MOVE
    if isinstance(error, chess.InvalidMoveError):
        return INVALID_MOVE
    if isinstance(error, ValueError) and "fen" in str(error).lower():
        return BAD_START
    return OTHER


def _bad_move_of(error: Exception) -> str:
    m = _SAN_RE.search(str(error))
    return m.group(1) if m else ""


def path_text(node: chess.pgn.GameNode) -> str:
    """Zugfolge von der Startstellung bis einschließlich ``node`` (»1.e4 1…c5 2.Nf3«).
    Jeder Zug trägt seine Nummer, damit der Pfad auch mitten in einer
    Nebenvariante eindeutig lesbar bleibt."""
    chain = []
    n = node
    while n.parent is not None:
        chain.append(n)
        n = n.parent
    parts = []
    for n in reversed(chain):
        b = n.parent.board()
        num = b.fullmove_number
        dots = "." if b.turn == chess.WHITE else "…"
        parts.append(f"{num}{dots}{b.san(n.move)}")
    return " ".join(parts)


class _TracingBuilder(chess.pgn.GameBuilder):
    """Wie der Standard-Leser, merkt sich aber zu jedem Fehler den Ort — und
    überspringt eine fehlerhafte Variante SELBST.

    Grund: python-chess (1.11) vergisst nach einem illegalen Zug in einer
    Nebenvariante beim Schließen der Klammer, seine interne Stellung
    zurückzusetzen. Danach werden GÜLTIGE Züge der Hauptlinie als illegal
    abgelehnt und die Linie fälschlich abgeschnitten. Wir prüfen jeden Zug deshalb
    vorab (``begin_parse_san``) und überspringen ab einem Fehler nur den Rest
    DIESER Variante per ``SKIP`` — so bleibt python-chess' Stellung immer korrekt."""

    def begin_game(self) -> None:
        super().begin_game()
        self.traced: list = []
        self._depth = 0                 # aktuelle Variantentiefe (0 = Hauptlinie)
        self._skip_level: int | None = None   # Tiefe, ab der wir den Rest überspringen
        self._skipped_nested = 0        # wegen des Überspringens ausgelassene Unter-Varianten

    def _skipping(self) -> bool:
        return self._skip_level is not None

    def begin_variation(self):
        if self._skipping():
            self._skipped_nested += 1
            return chess.pgn.SKIP       # python-chess überspringt sie samt Klammer
        super().begin_variation()
        self._depth += 1
        return None

    def end_variation(self) -> None:
        if self._skipped_nested:
            self._skipped_nested -= 1   # Ende einer übersprungenen Unter-Variante
            return
        if self._skipping() and self._skip_level == self._depth:
            self._skip_level = None     # die fehlerhafte Variante ist zu Ende
        super().end_variation()
        self._depth = max(0, self._depth - 1)

    def begin_parse_san(self, board: chess.Board, san: str):
        if self._skipping():
            return chess.pgn.SKIP
        try:
            board.parse_san(san)
        except ValueError as error:
            stack = getattr(self, "variation_stack", None)
            node = stack[-1] if stack else None
            self.traced.append((error, node, self._depth))
            self.game.errors.append(error)
            self._skip_level = self._depth
            return chess.pgn.SKIP
        return None

    def visit_comment(self, comment: str) -> None:
        if not self._skipping():
            super().visit_comment(comment)

    def visit_nag(self, nag: int) -> None:
        if not self._skipping():
            super().visit_nag(nag)

    def handle_error(self, error: Exception) -> None:
        stack = getattr(self, "variation_stack", None)
        node = stack[-1] if stack else None
        self.traced.append((error, node, getattr(self, "_depth", 0)))
        super().handle_error(error)              # Game.errors bleibt wie gewohnt gefüllt

    def result(self):
        game = super().result()
        game.traced_errors = list(getattr(self, "traced", []))
        return game


def read_games_traced(pgn_text: str) -> list[chess.pgn.Game]:
    """Alle Spiele/Kapitel eines PGN-Texts, jedes mit ``traced_errors``."""
    stream = StringIO(pgn_text)
    games = []
    while True:
        game = chess.pgn.read_game(stream, Visitor=_TracingBuilder)
        if game is None:
            break
        games.append(game)
    return games


def issues_for_game(game: chess.pgn.Game, file: str, chapter: str) -> list[PgnIssue]:
    """Zug-Fehler EINES Kapitels als ``PgnIssue`` (ohne Leer-/FEN-Prüfung)."""
    out: list[PgnIssue] = []
    for error, node, depth in getattr(game, "traced_errors", []):
        bad = _bad_move_of(error)
        kind = kind_of_error(error)
        if kind == BAD_START:
            continue                             # wird vom Aufrufer als Kapitel-Fehler gemeldet
        if kind == INVALID_MOVE and bad in _RESULT_TOKENS:
            continue                             # Folgefehler: Ergebnis-Zeichen nach Abbruch
        path, move_number = "", None
        if node is not None:
            try:
                path = path_text(node)
                b = node.board()
                move_number = b.fullmove_number
            except (ValueError, AssertionError):
                pass
        out.append(PgnIssue(file=file, chapter=chapter, kind=kind,
                            detail=str(error)[:160], path=path, move_number=move_number,
                            bad_move=bad, variation_depth=depth))
    return out


def format_issue(issue: PgnIssue, en: bool = False) -> str:
    """Eine lesbare Protokollzeile (deutsch oder englisch)."""
    def tr(de: str, english: str) -> str:
        return english if en else de

    where = issue.file or tr("(unbekannte Datei)", "(unknown file)")
    if issue.chapter:
        where += tr(f" · Kapitel »{issue.chapter}«", f" · chapter »{issue.chapter}«")
    rest = tr("Rest dieser Variante nicht übernommen", "rest of this variation not imported")
    cause = {
        ILLEGAL_MOVE: tr("illegaler Zug", "illegal move") + " — " + rest,
        AMBIGUOUS_MOVE: tr("mehrdeutiger Zug", "ambiguous move") + " — " + rest,
        INVALID_MOVE: tr("unlesbarer Zug", "unreadable move") + " — " + rest,
        BAD_START: tr("ungültige Startstellung (FEN) — Kapitel NICHT übernommen",
                      "invalid start position (FEN) — chapter NOT imported"),
        EMPTY_CHAPTER: tr("Kapitel ohne Züge — NICHT übernommen", "chapter without moves — NOT imported"),
        UNREADABLE_FILE: tr("Datei nicht lesbar — NICHT übernommen", "file not readable — NOT imported"),
        MISSING_SOURCE: tr("Quelle nicht gefunden — NICHT übernommen", "source not found — NOT imported"),
    }.get(issue.kind, tr("Lesefehler", "read error"))
    parts = [where, cause]
    if issue.bad_move:
        parts.append(tr("Zug", "move") + (f" {issue.move_number}" if issue.move_number else "")
                     + f": »{issue.bad_move}«")
    if issue.path:
        var = (tr("Hauptlinie", "main line") if issue.variation_depth == 0
               else tr(f"Nebenvariante Ebene {issue.variation_depth}",
                       f"side variation level {issue.variation_depth}"))
        parts.append(var + tr(", nach ", ", after ") + issue.path)
    elif issue.kind in (ILLEGAL_MOVE, AMBIGUOUS_MOVE, INVALID_MOVE):
        parts.append(tr("gleich am Anfang", "right at the start"))
    if issue.detail:
        parts.append(f"({issue.detail})")
    return " · ".join(parts)


def format_issue_de(issue: PgnIssue) -> str:
    return format_issue(issue, en=False)


def protocol_text(issues: list[PgnIssue], stamp: str = "", en: bool = False) -> str:
    """Inhalt der Protokolldatei (eine Zeile je Problem)."""
    head = ("PGN error log of Opening Trainer" if en else "PGN-Fehlerprotokoll des Opening Trainers")
    head += f" — {stamp}" if stamp else ""
    if not issues:
        return head + ("\n\nNo problems: all loaded PGN files were imported completely.\n" if en else
                       "\n\nKeine Probleme: alle geladenen PGN-Dateien wurden vollständig übernommen.\n")
    lines = [head, "", (f"{len(issues)} problem(s):" if en else f"{len(issues)} Problem(e):"), ""]
    lines += [f"- {format_issue(i, en)}" for i in issues]
    return "\n".join(lines) + "\n"


def summary_counts(issues: list[PgnIssue]) -> tuple[int, int]:
    """(nicht übernommene Kapitel/Dateien, abgeschnittene Varianten)."""
    skipped = sum(1 for i in issues if i.skipped)
    return skipped, len(issues) - skipped


# --- Strenger Validierungsmodus: Freigabe zur Theorieanalyse -----------------
# Eine Theorieanalyse (späterer Modus) darf nur auf Dateien laufen, die
# nachweislich VOLLSTÄNDIG eingelesen wurden — sonst würde sie ein verkürztes
# Repertoire als »geprüft« ausweisen.
FILE_LEVEL_KINDS = {UNREADABLE_FILE, MISSING_SOURCE}


@dataclass(frozen=True)
class TheoryRelease:
    file: str
    released: bool
    issues: tuple = ()          # die PgnIssues, die eine Freigabe verhindern


def theory_release(issues: list[PgnIssue], files, strict: bool = True) -> list[TheoryRelease]:
    """Freigabe-Status je Datei.

    ``strict=True`` (Standard): JEDES Protokoll-Problem einer Datei sperrt sie —
    abgeschnittene Varianten, ausgelassene leere/ungültige Kapitel, Lesefehler.
    ``strict=False``: nur Probleme der ganzen Datei (nicht lesbar, nicht gefunden)
    sperren; verkürzte oder ausgelassene Kapitel werden toleriert.
    Dateien aus ``issues``, die in ``files`` fehlen (z. B. verschwundene
    Quellen), werden mitbewertet."""
    names = [str(f) for f in files]
    for i in issues:
        if i.file and i.file not in names:
            names.append(i.file)
    out = []
    for name in names:
        mine = [i for i in issues if i.file == name]
        blocking = tuple(i for i in mine if strict or i.kind in FILE_LEVEL_KINDS)
        out.append(TheoryRelease(file=name, released=not blocking, issues=blocking))
    # Probleme ohne Dateizuordnung (z. B. Abgleich ganz fehlgeschlagen) sperren immer.
    orphan = tuple(i for i in issues if not i.file)
    if orphan:
        out.append(TheoryRelease(file="", released=False, issues=orphan))
    return out


def theory_analysis_allowed(issues: list[PgnIssue], files, strict: bool = True) -> bool:
    """True nur, wenn es mindestens eine Datei gibt und ALLE freigegeben sind."""
    status = theory_release(issues, files, strict)
    return bool(status) and all(s.released for s in status)
