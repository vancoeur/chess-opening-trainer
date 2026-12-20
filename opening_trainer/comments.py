"""Kommentar-Aufbereitung für die Anzeige.

PGN-Kommentare aus Lichess-Studien enthalten oft **Zeichen-Anweisungen** wie
``[%csl Ga5,Gc4]`` (farbige Felder) oder ``[%cal Gc6a5,Ga5c4]`` (farbige Pfeile)
sowie Uhr-/Eval-Marken (``[%clk ...]``, ``[%eval ...]``). Für die »Idee«-Zeile im
Training sollen diese rohen Codes NICHT als Text erscheinen — nur der lesbare
Resttext. Die Rohdaten bleiben im Baum erhalten (für späteres Pfeil-Zeichnen);
hier wird ausschließlich der Anzeige-Text gesäubert.
"""
import re

_MARKUP = re.compile(r"\[%[^\]]*\]")


def pgn_safe_comment(text: str) -> str:
    """Kommentar für die PGN-Datei: PGN begrenzt Kommentare mit geschweiften Klammern,
    python-chess entfernt ein ``}`` beim Schreiben -> Klammern werden rund."""
    return (text or "").strip().replace("{", "(").replace("}", ")")


def clean_comment_text(comment: str) -> str:
    """Entfernt ``[%...]``-Anweisungen aus einem Kommentar und liefert den
    lesbaren Resttext (Mehrfach-Leerzeichen zusammengezogen, getrimmt)."""
    if not comment:
        return ""
    without = _MARKUP.sub("", comment)
    return re.sub(r"\s+", " ", without).strip()


# Arbeitsnotizen aus der Repertoire-Pflege — gehören nie in die »Idee« beim Üben.
_WORK_NOTE = re.compile(r"(?:Lücke geschlossen|Korrektur) \d{4}-\d{2}-\d{2}(?:\s*\([^)]*\))?\.?", re.IGNORECASE)


def idea_text(comment: str) -> str:
    """Lesbarer Kommentar für die »💡 Idee« beim Üben: ohne ``[%…]``-Codes und
    ohne Arbeitsnotizen wie »Lücke geschlossen 2026-12-04 (…)«."""
    text = _WORK_NOTE.sub("", clean_comment_text(comment))
    return re.sub(r"\s+", " ", text).strip(" ·;,-–")


# Studien-Lärm vor dem eigentlichen Variantennamen (Lichess-Kapitel).
_CHAPTER_PREFIX = re.compile(
    r"^\s*(chapter\s*#?\d+|quickstarter guide|quickstarter|introduction)[\s\-–:]*",
    re.IGNORECASE,
)
# Vorangestellter ECO-Code (»B18 · …«, »C65 - …«).
_ECO_PREFIX = re.compile(r"^\s*[A-E]\d{2}\s*[·\-–:]\s*")
# Angehängtes Zugfragment am Ende (»… - e4 c6 2. d4 …«). Nur ECHTE Zugfolgen bis
# zum Ende — ein Zug braucht ein Zielfeld (Datei+Reihe). So bleibt beschreibender
# Text wie »- d4 setup« oder »- a6 line« erhalten (früher fälschlich abgeschnitten).
_MOVE = r"(?:O-O(?:-O)?|[KQRBN]?[a-h]?x?[a-h][1-8](?:=[QRBN])?)[+#]?"
_MOVE_TAIL = re.compile(rf"\s*[-–]\s*(?:\d+\.+\s*)?{_MOVE}(?:\s+(?:\d+\.+\s*)?{_MOVE})*\s*$")


# Schlagwörter, die ein Kapitel als LEHRMATERIAL ausweisen (kein Eröffnungs-Ast):
# Studien-typische Einführungen, Musterpartien, Mittelspiel-Pläne usw.
_INSTRUCTIONAL = (
    "instructive game", "model game", "annotated game", "thematic game",
    "do's and don'ts", "dos and don'ts", "do´s and don´ts",
    "introduction", "middlegame plan", "acknowledg", "summary",
    "conclusion", "quiz", "puzzle",
)


def is_instructional(name: str) -> bool:
    """True, wenn der Kapitelname auf Lehrmaterial (Einführung, Musterpartie,
    Mittelspiel-Plan …) statt auf einen Eröffnungs-Ast hindeutet."""
    s = (name or "").lower()
    return any(k in s for k in _INSTRUCTIONAL)


def clean_chapter_name(name: str) -> str:
    """Macht aus einem rohen Studien-Kapitelnamen einen lesbaren Variantennamen:
    entfernt »Chapter #N:«, »Quickstarter Guide«, »Introduction«, angehängte
    Zugfragmente und PGN-Markup. Z. B. »Chapter #10: - Classical Variation -
    Karpov - e4 c6 …« → »Classical Variation - Karpov«."""
    s = clean_comment_text(name or "")
    s = _ECO_PREFIX.sub("", s)
    s = _CHAPTER_PREFIX.sub("", s)
    s = _MOVE_TAIL.sub("", s)
    s = re.sub(r"\s*\([^)]*\)\s*$", "", s)            # angehängter Klammer-Zusatz »(Bd3, c3)«
    s = re.sub(r"(\s*[-–]\s*){2,}", " - ", s)        # »Kasparov - - Ivanchuk« -> » - «
    s = re.sub(r"\s*[-–]\s*$", "", s).strip()
    return s
