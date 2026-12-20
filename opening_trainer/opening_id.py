"""Erkennt die Eröffnung aus der Zugfolge (UCI) und ordnet sie einer **deutschen
Familie** zu — damit Bäume aus PGNs mit uneinheitlichen/nichtssagenden
Kapitelnamen trotzdem sauber und reload-stabil gruppiert werden.

Vorgehen (robust, near-vollständig):
1. Weiß-AUFBAU-Systeme nach 1.d4 (London = Lf4, Torre = Lg5) — am Läufer erkannt,
   zugordnungs-unabhängig (ECO würde sie in »Damengambit/Indisch« einschmelzen).
2. Längster passender Zug-Präfix in der gemeinfreien **ECO-Datenbank**
   (lichess-org/chess-openings, CC0; gebündelt als data/eco_openings.tsv) → ECO-Code
   → deutsche Familie über ein Bereichs-Mapping (B20–B99 → »Sizilianisch« usw.).
3. Rückfall: kleine kuratierte Tabelle (falls die Datenbank fehlt/nicht greift).

Keine Netz-/Laufzeitabhängigkeit; die Datendatei wird mitgeliefert.
"""
from __future__ import annotations

from collections import Counter

import functools
from pathlib import Path
import os
import re
import sys

# --- kuratierte Mini-Tabelle (Rückfall) ----------------------------------
_OPENINGS: list[tuple[list[str], str]] = [
    (["e2e4", "c7c6"], "Caro-Kann"),
    (["e2e4", "c7c5"], "Sizilianisch"),
    (["e2e4", "e7e6"], "Französisch"),
    (["e2e4", "d7d5"], "Skandinavisch"),
    (["e2e4", "d7d6"], "Pirc-Verteidigung"),
    (["e2e4", "g7g6"], "Moderne Verteidigung"),
    (["e2e4", "g8f6"], "Aljechin-Verteidigung"),
    (["e2e4", "e7e5"], "Offene Spiele"),
    (["d2d4", "d7d5"], "Damengambit"),
    (["d2d4", "f7f5"], "Holländisch"),
    (["d2d4", "g8f6"], "Indische Verteidigung"),
    (["c2c4"], "Englische Eröffnung"),
    (["g1f3"], "Réti-Eröffnung"),
    (["g2g3"], "Königsfianchetto"),
    (["b2b3"], "Larsen-Eröffnung"),
    (["f2f4"], "Bird-Eröffnung"),
]


def _eco_to_family(eco: str) -> str | None:
    """ECO-Code (z. B. »B90«) → deutsche Eröffnungs-Familie (Bereichs-Mapping)."""
    if not eco or len(eco) < 3:
        return None
    L = eco[0]
    try:
        n = int(eco[1:3])
    except ValueError:
        return None
    if L == "A":
        if 2 <= n <= 3: return "Bird-Eröffnung"
        if 4 <= n <= 9: return "Réti-Eröffnung"
        if 10 <= n <= 39: return "Englische Eröffnung"
        if 56 <= n <= 56: return "Benoni"
        if 57 <= n <= 59: return "Benko-Gambit"
        if 60 <= n <= 79: return "Benoni"
        if 80 <= n <= 99: return "Holländisch"
        if 40 <= n <= 55: return "Indische Verteidigung"
        return None
    if L == "B":
        if n == 1: return "Skandinavisch"
        if 2 <= n <= 5: return "Aljechin-Verteidigung"
        if n == 6: return "Moderne Verteidigung"
        if 7 <= n <= 9: return "Pirc-Verteidigung"
        if 10 <= n <= 19: return "Caro-Kann"
        if 20 <= n <= 99: return "Sizilianisch"
        return None
    if L == "C":
        if 0 <= n <= 19: return "Französisch"
        if 23 <= n <= 29: return "Wiener Partie"
        if 30 <= n <= 39: return "Königsgambit"
        if n == 41: return "Philidor-Verteidigung"
        if 42 <= n <= 43: return "Russische Verteidigung (Petrow)"
        if n == 45: return "Schottische Partie"
        if 46 <= n <= 49: return "Vier-Springer"
        if 50 <= n <= 59: return "Italienisch"
        if 60 <= n <= 99: return "Ruy López"
        return None
    if L == "D":
        if 10 <= n <= 19: return "Slawische Verteidigung"
        if 20 <= n <= 29: return "Damengambit Angenommen"
        if 43 <= n <= 49: return "Semi-Slawisch"
        if 70 <= n <= 99: return "Grünfeld-Verteidigung"
        if 30 <= n <= 69: return "Damengambit Abgelehnt"
        if 0 <= n <= 9: return "Damengambit"
        return None
    if L == "E":
        if 0 <= n <= 9: return "Katalanisch"
        if 10 <= n <= 19: return "Damenindisch"
        if 20 <= n <= 59: return "Nimzo-Indisch"
        if 60 <= n <= 99: return "Königsindisch"
        return None
    return None


# --- ECO-Datenbank: uci-Tuple -> (ECO-Code, Name) (lazy geladen, gecacht) ---
_ECO: dict[tuple, tuple[str, str]] | None = None

# Standardtiefe für die Namens-Erkennung: ein Kapitel wird über die ersten ~20
# Halbzüge seiner Hauptlinie identifiziert (tiefe Sub-Sub-Varianten zählen nicht).
ECO_NAME_MAXPLY = 20


def _data_file() -> str | None:
    base = getattr(sys, "_MEIPASS", None)
    cands = []
    if base:
        cands.append(os.path.join(base, "opening_trainer", "data", "eco_openings.tsv"))
    cands.append(os.path.join(os.path.dirname(__file__), "data", "eco_openings.tsv"))
    for p in cands:
        if os.path.exists(p):
            return p
    return None


def _eco_table() -> dict[tuple, tuple[str, str]]:
    global _ECO
    if _ECO is None:
        _ECO = {}
        path = _data_file()
        if path:
            try:
                with open(path, encoding="utf-8") as fh:
                    for ln in fh:
                        parts = ln.rstrip("\n").split("\t")
                        if len(parts) >= 3:                 # eco, name, uci
                            eco, name, uci = parts[0], parts[1], parts[2]
                        elif len(parts) == 2:               # alt: eco, uci (ohne Name)
                            eco, name, uci = parts[0], "", parts[1]
                        else:
                            continue
                        uci = uci.strip()
                        if uci:
                            _ECO[tuple(uci.split())] = (eco, name)
            except OSError:
                pass
    return _ECO


def identify_opening(moves_uci) -> str | None:
    """Deutsche Eröffnungs-Familie für eine Zugfolge, sonst ``None``."""
    if not moves_uci:
        return None
    moves = list(moves_uci)
    # 1) Weiß-Aufbausysteme nach 1.d4 ohne frühes c4 (am Läufer erkannt).
    if moves[:1] == ["d2d4"] and "c2c4" not in moves[:6]:
        head = moves[:6]
        if "c1f4" in head:
            return "London-System"
        if "c1g5" in head and "g1f3" in head:
            return "Torre-Angriff"
    # 2) ECO-Datenbank: längster passender Zug-Präfix -> Code -> Familie.
    table = _eco_table()
    if table:
        for k in range(len(moves), 0, -1):
            entry = table.get(tuple(moves[:k]))
            if entry:
                fam = _eco_to_family(entry[0])
                if fam:
                    # Bogo-Indisch (E11) und das Damenbauernspiel ohne c2c4 (D00-D05)
                    # sind eigene Familien, nicht »Damenindisch«/»Damengambit«.
                    if fam == "Damenindisch" and "bogo" in entry[1].lower():
                        return "Bogo-Indisch"
                    if fam == "Damengambit" and "c2c4" not in moves[:k]:
                        return "Damenbauernspiel"
                    return fam
                break
    # 3) Rückfall: kuratierte Mini-Tabelle.
    best_name, best_len = None, 0
    for seq, name in _OPENINGS:
        n = len(seq)
        if n > best_len and n <= len(moves) and moves[:n] == seq:
            best_name, best_len = name, n
    return best_name


# Familie (wie ``identify_opening`` sie liefert) -> englische Stichwörter, die im
# passenden ECO-Namen vorkommen MÜSSEN. Stimmt der tiefste ECO-Name mit der
# erkannten Familie nicht überein (Transposition in ein fremdes System, z. B. ein
# London-Aufbau, der über 1.d4 c5 in »Old Benoni« läuft), ist der ECO-Name NICHT
# eindeutig für diese Eröffnung -> Rückfall auf den PGN-Namen. Familien ohne klares
# Stichwort (z. B. »Offene Spiele«) fehlen bewusst -> dort wird ECO vertraut.
_FAMILY_ECO_KEYWORDS = {
    "Caro-Kann": ("caro-kann",),
    "Sizilianisch": ("sicilian",),
    "Französisch": ("french",),
    "Skandinavisch": ("scandinavian",),
    "Aljechin-Verteidigung": ("alekhine",),
    "Pirc-Verteidigung": ("pirc",),
    "Moderne Verteidigung": ("modern defense", "modern defence", "robatsch"),
    "Italienisch": ("italian",),
    "Ruy López": ("ruy lopez", "spanish"),
    "Russische Verteidigung (Petrow)": ("petrov", "petroff", "russian game"),
    "Schottische Partie": ("scotch",),
    "Wiener Partie": ("vienna",),
    "Vier-Springer": ("four knights",),
    "Königsgambit": ("king's gambit",),
    "Philidor-Verteidigung": ("philidor",),
    "London-System": ("london", "jobava"),
    "Torre-Angriff": ("torre",),
    "Damengambit": ("queen's gambit",),
    "Damenbauernspiel": ("queen's gambit",),      # wie Damengambit: Kapitelnamen bleiben gleich
    "Bogo-Indisch": ("queen's indian", "bogo"),   # wie Damenindisch
    "Damengambit Abgelehnt": ("queen's gambit declined", "qgd"),
    "Damengambit Angenommen": ("queen's gambit accepted", "qga"),
    "Slawische Verteidigung": ("slav",),
    "Semi-Slawisch": ("semi-slav",),
    "Grünfeld-Verteidigung": ("grünfeld", "grunfeld"),
    "Nimzo-Indisch": ("nimzo",),
    "Damenindisch": ("queen's indian", "bogo"),
    "Königsindisch": ("king's indian",),
    "Katalanisch": ("catalan",),
    "Englische Eröffnung": ("english",),
    "Holländisch": ("dutch",),
    "Benoni": ("benoni",),
    "Benko-Gambit": ("benko", "volga"),
    "Réti-Eröffnung": ("réti", "reti"),
    "Bird-Eröffnung": ("bird",),
}


def opening_name_for_grouping(moves_uci) -> tuple[str | None, bool]:
    """``(eco_name, eindeutig)`` für eine Zugfolge.

    ``eco_name`` ist der ECO-Eröffnungsname (oder ``None``). ``eindeutig`` ist
    ``False``, wenn der ECO-Name klar NICHT zur erkannten Familie passt — d. h.
    die Linie transponiert in ein fremdes System (z. B. ein London-Aufbau, den
    ECO als »Old Benoni« führt). Dann sollte die Anzeige auf den PGN-Namen
    zurückfallen. Familien ohne eindeutiges Stichwort gelten als vertrauenswürdig
    (``True``), damit spezifische ECO-Namen erhalten bleiben."""
    name = identify_opening_name(moves_uci)
    if not name:
        return None, False
    fam = identify_opening(moves_uci)
    kws = _FAMILY_ECO_KEYWORDS.get(fam or "")
    if not kws:
        return name, True
    if any(k in name.lower() for k in kws):
        return name, True
    if fam in _SETUP_FAMILIES:                 # London/Torre: passenden ECO-Namen suchen
        hit = identify_opening_eco(moves_uci, prefer=kws)
        if hit and any(k in hit[1].lower() for k in kws):
            return hit[1], True
    return name, False


def identify_opening_name(moves_uci, maxply: int = ECO_NAME_MAXPLY) -> str | None:
    """Voller **ECO-Eröffnungsname** für eine Zugfolge (z. B. »Caro-Kann Defense:
    Advance Variation«), sonst ``None``.

    Genommen wird der TIEFSTE benannte ECO-Eintrag innerhalb der ersten
    ``maxply`` Halbzüge — bevorzugt einer mit echtem Varianten-Namen
    (Doppelpunkt), damit eine Linie ihren spezifischen Namen bekommt und nicht
    nur die nackte Familie. Reine Funktion (Datenbank wird gecacht)."""
    if not moves_uci:
        return None
    moves = list(moves_uci)[:maxply]
    table = _eco_table()
    if not table:
        return None
    fallback = None
    for k in range(len(moves), 0, -1):
        entry = table.get(tuple(moves[:k]))
        if not entry:
            continue
        name = entry[1].strip()
        if not name:
            continue
        if ":" in name:                 # echter Varianten-Name -> sofort nehmen
            return name
        if fallback is None:            # nackte Familie -> nur als Rückfall merken
            fallback = name
    return fallback


_ECO_EPD: dict | None = None


def _eco_epd_table() -> dict:
    """ECO-Datenbank nach STELLUNG (EPD) statt nach Zugfolge — so findet auch eine
    Zugumstellung (1.e4 c6 2.Nf3 d5 3.Nc3 = Zweispringer-Angriff) ihren Namen.
    Bei mehreren Einträgen für dieselbe Stellung gewinnt der mit Varianten-Namen."""
    global _ECO_EPD
    if _ECO_EPD is None:
        import chess
        from opening_trainer import disk_cache
        import hashlib
        stamp = hashlib.blake2b(repr(sorted(_eco_table().items())).encode("utf-8"), digest_size=16).hexdigest()
        stored = disk_cache.load("cache_eco.json", stamp)
        if stored is not None:
            _ECO_EPD = {k: tuple(v) for k, v in stored.items()}
            return _ECO_EPD
        _ECO_EPD = {}
        for seq, (eco, name) in _eco_table().items():
            if not name.strip():
                continue
            board = chess.Board()
            try:
                for u in seq:
                    board.push_uci(u)
            except ValueError:
                continue
            key = board.epd()
            old = _ECO_EPD.get(key)
            if old is None or (":" in name and ":" not in old[1]):
                _ECO_EPD[key] = (eco.strip(), name.strip())
        disk_cache.save("cache_eco.json", stamp, _ECO_EPD)
    return _ECO_EPD


def identify_opening_eco(moves_uci, maxply: int = ECO_NAME_MAXPLY,
                         prefer: tuple = ()) -> tuple[str, str] | None:
    """``(ECO-Code, ECO-Name)`` der tiefsten benannten Stellung innerhalb der ersten
    ``maxply`` Halbzüge — nach STELLUNG gesucht (Zugumstellungen zählen), Varianten-Name
    (mit Doppelpunkt) bevorzugt, sonst die nackte Familie; ``None``, wenn nichts greift."""
    if not moves_uci:
        return None
    import chess
    table = _eco_epd_table()
    board = chess.Board()
    keys = []
    try:
        for u in list(moves_uci)[:maxply]:
            board.push_uci(u)
            keys.append(board.epd())
    except ValueError:
        pass
    if prefer:
        # Erst der tiefste Eintrag, dessen Name das Stichwort trägt (»A48 London System«
        # hat keinen Doppelpunkt und würde sonst von »A46 Indian Defense: …« verdrängt).
        for key in reversed(keys):
            entry = table.get(key)
            if entry and any(k in entry[1].lower() for k in prefer):
                return entry[0], entry[1]
    fallback = None
    for key in reversed(keys):
        entry = table.get(key)
        if not entry:
            continue
        eco, name = entry[0], entry[1]
        if ":" in name:
            return eco, name
        if fallback is None:
            fallback = (eco, name)
    return fallback


def eco_title(moves_uci) -> str | None:
    """Listen-Titel einer Eröffnung aus ihren Zügen: »B13 · Caro-Kann Defense: Exchange
    Variation«. Ist die Linie ein London-/Torre-Aufbau, den ECO unter fremdem Namen führt
    (z. B. »Old Benoni«), wird die deutsche Familie genommen (»London-System«), damit der
    Titel nicht in die Irre führt. ``None``, wenn
    weder ECO noch Familie greifen."""
    moves = tuple(moves_uci or ())
    from opening_trainer import disk_cache
    if disk_cache.directory() is None:
        return _eco_title_cached(moves)
    titles = _disk_titles(disk_cache.directory())
    key = " ".join(moves)
    if key not in titles["entries"]:
        titles["entries"][key] = _eco_title_cached(moves)
        titles["dirty"] = True
    return titles["entries"][key]


# Titel über den Neustart merken (die Startseite bildet für jedes Kapitel einen).
_TITLES: dict = {"dir": None, "key": "", "entries": {}, "dirty": False}


def _title_key() -> str:
    """Ändert sich die ECO-Liste oder diese Datei (Regeln), gelten die gemerkten Titel nicht mehr."""
    stamps = []
    for path in (Path(__file__), Path(__file__).parent / "data" / "eco_openings.tsv"):
        try:
            st = path.stat()
            stamps.append(f"{st.st_size}:{st.st_mtime_ns}")
        except OSError:
            stamps.append(str(len(_eco_table())))
    return "|".join(stamps)


def _disk_titles(where) -> dict:
    if _TITLES["dir"] != where:
        from opening_trainer import disk_cache
        key = _title_key()
        _TITLES.update(dir=where, key=key, entries=disk_cache.load("cache_titles.json", key) or {}, dirty=False)
    return _TITLES


def save_title_cache() -> None:
    from opening_trainer import disk_cache
    if _TITLES["dirty"] and _TITLES["dir"] == disk_cache.directory():
        disk_cache.save("cache_titles.json", _TITLES["key"], _TITLES["entries"])
        _TITLES["dirty"] = False


@functools.lru_cache(maxsize=20000)
def _eco_title_cached(moves_uci: tuple) -> str | None:
    """Gemerkt je Zugfolge (reine Funktion der Züge): »Alle Eröffnungen« rechnete den
    Titel sonst bei jedem Öffnen für jedes Kapitel neu aus (Messung 2026-12-09)."""
    moves_uci = list(moves_uci)
    fam = identify_opening(moves_uci) if moves_uci else None
    prefer = _FAMILY_ECO_KEYWORDS.get(fam or "", ()) if fam in _SETUP_FAMILIES else ()
    hit = identify_opening_eco(moves_uci, prefer=prefer)
    if hit:
        eco, name = hit
        # Nur die am Läufer erkannten Weiß-Aufbauten (London/Torre) schlagen den ECO-Namen:
        # ECO führt sie oft unter fremden Namen. Sonst ist die STELLUNGS-Suche genauer als
        # die zugfolge-basierte Familie (1.c4 Nf6 2.d4 g6 … ist Königsindisch, nicht Englisch).
        kws = _FAMILY_ECO_KEYWORDS.get(fam or "") if fam in _SETUP_FAMILIES else None
        if not kws or any(k in name.lower() for k in kws):
            return f"{eco} · {name}"
    return fam


_SETUP_FAMILIES = ("London-System", "Torre-Angriff")


_NAME_CODE: dict | None = None


def eco_code_for_name(name: str) -> str | None:
    """ECO-Code eines exakten ECO-Namens (»Sicilian Defense: Najdorf Variation« → »B90«).
    Bei mehreren Codes desselben Namens der kleinste. ``None``, wenn unbekannt."""
    global _NAME_CODE
    if _NAME_CODE is None:
        _NAME_CODE = {}
        for eco, nm in _eco_table().values():
            if nm and (nm not in _NAME_CODE or eco < _NAME_CODE[nm]):
                _NAME_CODE[nm] = eco
    return _NAME_CODE.get(name)


_HEADER_ECO = re.compile(r"^\s*([A-E]\d\d)(?!\d)")
_CODE_NAME: dict | None = None


def _name_for_code(code: str) -> str | None:
    """Grundname eines ECO-Codes: die Familie, die unter diesem Code am häufigsten vorkommt
    (E00 führt auch »Indian Defense«, gemeint ist vor allem Katalanisch), darin der Eintrag
    mit der kürzesten Zugfolge."""
    global _CODE_NAME
    if _CODE_NAME is None:
        by_code: dict = {}
        for key, (eco, nm) in _eco_table().items():
            if nm:
                by_code.setdefault(eco, []).append((len(key), len(nm), nm))
        _CODE_NAME = {}
        for eco, rows in by_code.items():
            families = Counter(r[2].split(":")[0] for r in rows)
            family = families.most_common(1)[0][0]
            _CODE_NAME[eco] = min(r for r in rows if r[2].split(":")[0] == family)[2]
    return _CODE_NAME.get(code)


def title_for(headers, moves_uci) -> str | None:
    """``eco_title``; bei NAMENLOSEN Kapiteln (»?«, typisch ChessBase) hat der ECO-Code IN der
    Datei Vorrang vor dem Raten aus den Zügen. Der Variantenname kommt aus den Zügen, wenn er
    zu diesem Code passt, sonst nur die Eröffnungsfamilie. Benannte (gepflegte) Kapitel bleiben
    wie bisher: dort passen die Kopf-Codes oft nur ungefähr (Red-Team 2026-12-12)."""
    h = headers or {}
    unnamed = str(h.get("Event", "?")).strip() in ("", "?") and not str(h.get("ChapterName", "")).strip()
    m = _HEADER_ECO.match(str(h.get("ECO", "")))
    if not m or not unnamed:
        return eco_title(moves_uci)
    code = m.group(1)
    moves = list(moves_uci or ())
    for n in range(min(len(moves), ECO_NAME_MAXPLY), 0, -1):
        title = eco_title(moves[:n])
        if title and title.startswith(code + " "):
            return title
    name = _name_for_code(code)
    return f"{code} · {name.split(':')[0]}" if name else eco_title(moves_uci)


def eco_group_title(moves_uci, strip_family: bool = False, headers=None) -> str | None:
    """Gruppen-Überschrift für die Baum-Übersicht, passend zu ``eco_title``: Code + Name,
    aber auf die Hauptvariante gekürzt (bis zum ersten Komma), damit Untervarianten
    zusammenlaufen: »B12 · Caro-Kann Defense: Advance Variation«. Der Code gehört zur
    gekürzten Variante (sonst der des Kapitels). ``strip_family`` lässt »Caro-Kann
    Defense:« weg. ``None``, wenn ``eco_title`` keinen ECO-Namen liefert (nur Familie)."""
    title = title_for(headers, moves_uci)
    if not title or " · " not in title:
        return None
    code, name = title.split(" · ", 1)
    short = name.split(",", 1)[0].strip()
    code = eco_code_for_name(short) or code
    if strip_family and ":" in short:
        short = short.split(":", 1)[1].strip()
    return f"{code} · {short}"


_ECO_TITLE = re.compile(r"^([A-E])(\d\d)\b")


def eco_sort_key(title: str) -> tuple:
    """Sortierschlüssel für Kapitel-Auswahllisten: zuerst alle Titel mit ECO-Code
    aufsteigend (A00 … E99), bei gleichem Code nach Name; Titel ohne Code danach,
    alphabetisch (Achim 2026-12-09)."""
    text = (title or "").strip()
    m = _ECO_TITLE.match(text)
    if m:
        return (0, m.group(1), int(m.group(2)), text.casefold())
    return (1, "", 0, text.casefold())
