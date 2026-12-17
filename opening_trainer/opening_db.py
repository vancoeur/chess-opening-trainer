"""Lichess Opening Explorer: Meisterdatenbank (primär) und Lichess-Spielerdatenbank
(optional) — Abfrage, Statistik, persistenter Cache (Auftrag 5).

Grundlage ist ausschließlich die offizielle API-Beschreibung (lichess-org/api,
OpenAPI-Spezifikation v2.0.182, gelesen am 29.11.2026):

* Host ``https://explorer.lichess.org`` (nicht lichess.org).
* ``GET /masters``: fen, play, since, until (``YYYY`` oder ``YYYY-MM``), moves (Standard 12,
  kein Maximum dokumentiert), topGames (≤ 15).
* ``GET /lichess``: zusätzlich variant, speeds, ratings (Gruppen 0/1000/…/2500),
  topGames (≤ 4), recentGames (≤ 4), history.
* ``GET /masters/pgn/{id}``: vollständige Partie als PGN (404, wenn unbekannt).
* Sicherheit: OAuth2 (``Authorization: Bearer <token>``); User-Agent erforderlich.
* Rate Limit: nur EINE Anfrage gleichzeitig; 429 -> mindestens eine Minute warten.
* Referenzpartien enthalten: id, winner, white/black {name, title?, rating}, year,
  month (oder null). KEIN Turnier, KEIN Link — beides nicht dokumentiert. Das
  Turnier steht nur in der per ``/masters/pgn/{id}`` geladenen PGN.

Die beiden Datenquellen werden nie vermischt: Ergebnis, Cache-Schlüssel und Export
tragen immer die Quelle.
"""
from __future__ import annotations

import hashlib
import json
import re
import time
from dataclasses import asdict, dataclass, field, replace
from datetime import date, datetime, timezone

import chess

HOST = "https://explorer.lichess.org"
SOURCE_MASTERS = "masters"
SOURCE_LICHESS = "lichess"
SOURCES = (SOURCE_MASTERS, SOURCE_LICHESS)
API_DOC = "https://github.com/lichess-org/api (doc/specs/tags/openingexplorer, Spezifikation v2.0.182)"

SPEEDS = ("ultraBullet", "bullet", "blitz", "rapid", "classical", "correspondence")
RATINGS = (0, 1000, 1200, 1400, 1600, 1800, 2000, 2200, 2500)
MAX_TOP_GAMES = {SOURCE_MASTERS: 15, SOURCE_LICHESS: 4}
_PERIOD = re.compile(r"^\d{4}(-(0[1-9]|1[0-2]))?$")

# Abfragestatus — eine fehlgeschlagene Abfrage ist NIE »keine Meisterpraxis«
ST_OK = "ok"                    # Abfrage erfolgreich, Partien vorhanden
ST_EMPTY = "empty"              # Abfrage erfolgreich, 0 Partien
ST_FAILED = "failed"            # Netzwerk/HTTP/Rate Limit/unlesbar
ST_NOT_QUERIED = "not_queried"  # nicht abgefragt (abgebrochen, Lauf gestoppt)
ERR_NETWORK, ERR_TIMEOUT, ERR_HTTP, ERR_RATE, ERR_INVALID, ERR_AUTH = (
    "network", "timeout", "http", "rate_limited", "invalid_response", "auth")


def now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


# --- Profile -----------------------------------------------------------------------
@dataclass(frozen=True)
class DbProfile:
    key: str
    source: str
    since: str | None = None          # "YYYY" | "YYYY-MM" | None (API-Standard)
    until: str | None = None
    moves: int = 30                   # Länge der Kandidatenliste (API-Standard 12)
    top_games: int = 5
    speeds: tuple = ()                # nur Spielerdatenbank
    ratings: tuple = ()               # nur Spielerdatenbank

    def validate(self) -> list[str]:
        p = []
        if self.source not in SOURCES:
            p.append(f"unbekannte Quelle {self.source}")
        for name, v in (("since", self.since), ("until", self.until)):
            if v is not None and not _PERIOD.match(str(v)):
                p.append(f"{name} muss YYYY oder YYYY-MM sein")
        if not 1 <= int(self.moves) <= 100:
            p.append("moves außerhalb 1…100")
        if not 0 <= int(self.top_games) <= MAX_TOP_GAMES.get(self.source, 0):
            p.append(f"topGames höchstens {MAX_TOP_GAMES.get(self.source)}")
        if self.source == SOURCE_MASTERS and (self.speeds or self.ratings):
            p.append("Meisterdatenbank kennt keine Bedenkzeit-/Wertungsfilter")
        if any(s not in SPEEDS for s in self.speeds):
            p.append("unbekannte Bedenkzeit")
        if any(int(r) not in RATINGS for r in self.ratings):
            p.append("unbekannte Wertungsgruppe")
        return p

    def params(self, fen: str) -> dict:
        """Nur dokumentierte Parameter, deterministisch sortiert."""
        q = {"fen": fen, "moves": int(self.moves), "topGames": int(self.top_games)}
        if self.since:
            q["since"] = str(self.since)
        if self.until:
            q["until"] = str(self.until)
        if self.source == SOURCE_LICHESS:
            q["variant"] = "standard"
            q["recentGames"] = 0
            if self.speeds:
                q["speeds"] = ",".join(self.speeds)
            if self.ratings:
                q["ratings"] = ",".join(str(int(r)) for r in self.ratings)
        return dict(sorted(q.items()))

    def period_text(self) -> str:
        return f"{self.since or 'API-Standard (ab 1952-01)'} – {self.until or 'heute'}"


@dataclass(frozen=True)
class DbSettings:
    """Konfigurierbare Profile (Auftrag 5, Abschnitt 4) + Schwellen (Abschnitt 6)."""
    modern_since: int = 2015
    recent_years: int = 5             # letzte N Kalenderjahre inkl. laufendem
    practice_ratings: tuple = (2000, 2200, 2500)
    practice_speeds: tuple = ("blitz", "rapid", "classical")
    moves: int = 30
    top_games: int = 5
    freq_threshold_pct: float = 5.0
    min_games: int = 20
    stale_days: int = 90

    def profiles(self, today: date | None = None) -> dict[str, DbProfile]:
        y = (today or date.today()).year
        return {
            "historisch": DbProfile("historisch", SOURCE_MASTERS, None, None, self.moves, self.top_games),
            "modern": DbProfile("modern", SOURCE_MASTERS, str(self.modern_since), None, self.moves, self.top_games),
            "aktuell": DbProfile("aktuell", SOURCE_MASTERS, str(y - self.recent_years + 1), None,
                                 self.moves, self.top_games),
            "praxis": DbProfile("praxis", SOURCE_LICHESS, None, None, self.moves,
                                min(self.top_games, MAX_TOP_GAMES[SOURCE_LICHESS]),
                                tuple(self.practice_speeds), tuple(self.practice_ratings)),
        }

    def to_dict(self) -> dict:
        d = asdict(self)
        d["practice_ratings"] = list(self.practice_ratings)
        d["practice_speeds"] = list(self.practice_speeds)
        return d

    @classmethod
    def parse(cls, d) -> tuple["DbSettings | None", list]:
        """Werte prüfen. Rückgabe (Einstellungen, []) oder (None, Probleme)."""
        base = cls()
        if not isinstance(d, dict):
            return None, ["kein Objekt"]
        try:
            s = cls(int(d.get("modern_since", base.modern_since)), int(d.get("recent_years", base.recent_years)),
                    tuple(int(x) for x in d.get("practice_ratings", base.practice_ratings)),
                    tuple(str(x) for x in d.get("practice_speeds", base.practice_speeds)),
                    int(d.get("moves", base.moves)), int(d.get("top_games", base.top_games)),
                    float(d.get("freq_threshold_pct", base.freq_threshold_pct)),
                    int(d.get("min_games", base.min_games)), int(d.get("stale_days", base.stale_days)))
        except (TypeError, ValueError) as e:
            return None, [f"keine Zahl: {e}"]
        probs = []
        if not 1 <= s.recent_years <= 50:
            probs.append("Jahre 1…50")
        if not 0 <= s.freq_threshold_pct <= 100:
            probs.append("Häufigkeit 0…100 %")
        if s.min_games < 0 or s.stale_days < 1:
            probs.append("Mindestpartien ≥ 0, Alter ≥ 1 Tag")
        for prof in s.profiles().values():
            probs += [f"{prof.key}: {x}" for x in prof.validate()]
        return (None, probs) if probs else (s, [])

    @classmethod
    def from_dict(cls, d) -> "DbSettings":
        s, _probs = cls.parse(d)
        return s if s is not None else cls()

    @classmethod
    def load(cls, path) -> "DbSettings":
        try:
            with open(path, encoding="utf-8") as fh:
                return cls.from_dict(json.load(fh))
        except (OSError, ValueError):
            return cls()

    def save(self, path) -> None:
        from opening_trainer.atomic_io import atomic_write_text
        atomic_write_text(path, json.dumps(self.to_dict(), indent=2))


PROFILE_ORDER = ("historisch", "modern", "aktuell", "praxis")
PROFILE_LABELS = {
    "historisch": ("Historische Meisterpraxis (gesamter Zeitraum)", "Historical master practice (all years)"),
    "modern": ("Moderne Meisterpraxis (ab {since})", "Modern master practice (since {since})"),
    "aktuell": ("Aktuelle Meisterpraxis (ab {since})", "Current master practice (since {since})"),
    "praxis": ("Praktische Spielbarkeit (Lichess-Spieler)", "Practical playability (Lichess players)"),
}


# --- Ergebnisobjekte ------------------------------------------------------------------
@dataclass(frozen=True)
class GamePlayer:
    name: str | None
    rating: int | None
    title: str | None = None


@dataclass(frozen=True)
class RefGame:
    """Referenzpartie genau so, wie die API sie liefert. Fehlendes bleibt None."""
    id: str
    source: str
    uci: str | None                 # Zug in der abgefragten Stellung, der in die Partie führt
    white: GamePlayer
    black: GamePlayer
    year: int | None
    month: str | None
    winner: str | None              # "white" | "black" | None (= Remis)

    @property
    def result(self) -> str:
        return {"white": "1-0", "black": "0-1"}.get(self.winner, "1/2-1/2")

    @property
    def pgn_url(self) -> str | None:
        """Dokumentiert nur für die Meisterdatenbank."""
        return f"{HOST}/masters/pgn/{self.id}" if self.source == SOURCE_MASTERS and self.id else None


@dataclass(frozen=True)
class DbMove:
    uci: str
    san: str
    white: int
    draws: int
    black: int
    average_rating: int | None = None

    @property
    def total(self) -> int:
        return self.white + self.draws + self.black


@dataclass(frozen=True)
class DbError:
    kind: str
    message: str
    http_status: int | None = None


@dataclass(frozen=True)
class DbResult:
    status: str
    source: str
    profile_key: str
    params: dict
    fetched_at: str | None = None
    white: int = 0
    draws: int = 0
    black: int = 0
    moves: tuple = ()               # DbMove
    top_games: tuple = ()           # RefGame
    opening: dict | None = None     # {eco, name} laut API
    error: DbError | None = None
    from_cache: bool = False

    @property
    def total(self) -> int:
        return self.white + self.draws + self.black

    @property
    def moves_total(self) -> int:
        """Summe der zurückgegebenen Fortsetzungen — kann kleiner als ``total`` sein
        (Kandidatenliste begrenzt, Partien endeten in der Stellung …)."""
        return sum(m.total for m in self.moves)

    @property
    def truncated(self) -> bool:
        """Kandidatenliste begrenzt: die API lieferte so viele Züge wie angefragt
        (``moves``) — weitere Fortsetzungen können fehlen."""
        return self.status == ST_OK and len(self.moves) >= int(self.params.get("moves", 0) or 0) > 0

    @property
    def coverage(self) -> float | None:
        """Anteil der Partien, die einer zurückgegebenen Fortsetzung zugeordnet sind (0…1)."""
        return None if self.status != ST_OK or self.total <= 0 else self.moves_total / self.total

    @property
    def uncovered_games(self) -> int:
        """Partien der Stellung ohne zurückgegebene Fortsetzung (Grund nennt die API nicht;
        z. B. begrenzte Liste oder Partie endete in der Stellung)."""
        return max(0, self.total - self.moves_total) if self.status == ST_OK else 0

    def move(self, uci: str) -> DbMove | None:
        return next((m for m in self.moves if m.uci == uci), None)

    def is_stale(self, max_age_days: int, now: datetime | None = None) -> bool:
        if not self.fetched_at:
            return False
        try:
            t = datetime.fromisoformat(self.fetched_at)
        except ValueError:
            return True
        now = now or datetime.now(t.tzinfo)
        return (now - t).total_seconds() > max_age_days * 86400


# --- Statistik ---------------------------------------------------------------------------
def score(white: int, draws: int, black: int, color: chess.Color) -> float | None:
    """Erfolgsquote = (Siege + ½ Remis) / Partien aus Sicht von ``color``; None ohne Partien."""
    n = white + draws + black
    if n <= 0:
        return None
    wins = white if color == chess.WHITE else black
    return (wins + draws / 2) / n


def frequency(part: int, whole: int) -> float | None:
    return None if whole <= 0 else part / whole


def score_stats(white: int, draws: int, black: int, color: chess.Color) -> dict | None:
    """Erfolgsquote mit statistischer Unsicherheit (Auftrag 6, Abschnitt 2).

    Jede Partie ist ein Ergebniswert x ∈ {1 (Sieg), 0,5 (Remis), 0 (Niederlage)} aus Sicht von
    ``color``. Mit n Partien, w Siegen, d Remis:
      Erfolgsquote  s = (w + d/2) / n
      Varianz       σ² = E[x²] − s² = (w + d/4)/n − s²        (Remis zählen 0,25 in E[x²])
      Standardfehler SE = √(σ² / n);  95-%-Intervall s ± 1,96·SE (auf [0, 1] begrenzt)
    Voraussetzungen: unabhängige Partien gleicher Grundgesamtheit, n groß genug für die
    Normalnäherung (bei n < 20 nur grob). Die Formel misst NUR den Zufallsfehler — nicht
    Stichprobenauswahl, Spielstärkeunterschiede oder Zeitraum (Selektionsverzerrung)."""
    import math
    n = white + draws + black
    if n <= 0:
        return None
    w = white if color == chess.WHITE else black
    s = (w + draws / 2) / n
    var = max(0.0, (w + draws / 4) / n - s * s)
    se = math.sqrt(var / n)
    return {"score": s, "games": n, "variance": var, "se": se,
            "ci95": (max(0.0, s - 1.96 * se), min(1.0, s + 1.96 * se))}


def diff_se(a: dict, b: dict) -> float:
    """Standardfehler der Differenz zweier unabhängiger Erfolgsquoten: √(σ²₁/n₁ + σ²₂/n₂)."""
    import math
    return math.sqrt(a["variance"] / max(1, a["games"]) + b["variance"] / max(1, b["games"]))


# --- (De-)Serialisierung -------------------------------------------------------------------
def result_to_dict(r: DbResult) -> dict:
    return {
        "status": r.status, "source": r.source, "profile_key": r.profile_key, "params": dict(r.params),
        "fetched_at": r.fetched_at, "white": r.white, "draws": r.draws, "black": r.black,
        "moves": [asdict(m) for m in r.moves],
        "top_games": [{"id": g.id, "source": g.source, "uci": g.uci, "white": asdict(g.white),
                       "black": asdict(g.black), "year": g.year, "month": g.month, "winner": g.winner}
                      for g in r.top_games],
        "opening": r.opening, "error": asdict(r.error) if r.error else None, "from_cache": r.from_cache,
    }


# Die Meisterdatenbank schreibt die Rochade als »König zieht auf den Turm« (e1h1, e8a8 …),
# das Programm (python-chess) als »König zieht zwei Felder« (e1g1, e8c8 …). Ohne Umschreiben
# passt keine Rochade zum Repertoire (Befund 2026-12-17: 5…O-O galt als »0 Meisterpartien«).
_CASTLE_UCI = {"e1h1": "e1g1", "e1a1": "e1c1", "e8h8": "e8g8", "e8a8": "e8c8"}


def normalize_castling(uci: str, san: str) -> str:
    """Rochade der Datenbank in die Schreibweise des Programms (nur bei SAN »O-O«/»O-O-O«)."""
    if uci in _CASTLE_UCI and str(san).startswith("O-O"):
        return _CASTLE_UCI[uci]
    return uci


def _norm_move(m: DbMove) -> DbMove:
    u = normalize_castling(m.uci, m.san)
    return m if u == m.uci else replace(m, uci=u)


def result_from_dict(d: dict) -> DbResult:
    err = d.get("error")
    return DbResult(
        d["status"], d["source"], d["profile_key"], dict(d["params"]), d.get("fetched_at"),
        int(d.get("white", 0)), int(d.get("draws", 0)), int(d.get("black", 0)),
        tuple(_norm_move(DbMove(**m)) for m in d.get("moves", [])),
        tuple(RefGame(g["id"], g["source"], g.get("uci"), GamePlayer(**g["white"]), GamePlayer(**g["black"]),
                      g.get("year"), g.get("month"), g.get("winner")) for g in d.get("top_games", [])),
        d.get("opening"), DbError(**err) if err else None, bool(d.get("from_cache", False)))


def _int(v) -> int | None:
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def _player(p) -> GamePlayer:
    p = p if isinstance(p, dict) else {}
    return GamePlayer(p.get("name"), _int(p.get("rating")), p.get("title"))


def parse_response(data, source: str, profile_key: str, params: dict, fetched_at: str) -> DbResult:
    """JSON der API -> DbResult. Pflichtfelder laut Spezifikation werden geprüft;
    eine kaputte Antwort ist ein FEHLER, keine »leere Stellung«."""
    if not isinstance(data, dict) or not all(k in data for k in ("white", "draws", "black", "moves")):
        raise ValueError("Pflichtfelder fehlen")
    w, d_, b = (_int(data.get(k)) for k in ("white", "draws", "black"))
    if None in (w, d_, b) or min(w, d_, b) < 0:
        raise ValueError("ungültige Ergebniszahlen")
    moves = []
    for m in data.get("moves") or []:
        mw, md, mb = (_int(m.get(k)) for k in ("white", "draws", "black"))
        if not m.get("uci") or None in (mw, md, mb):
            raise ValueError("ungültiger Zug-Eintrag")
        san = str(m.get("san") or m["uci"])
        moves.append(DbMove(normalize_castling(str(m["uci"]), san), san, mw, md, mb, _int(m.get("averageRating"))))
    games = []
    for g in data.get("topGames") or []:
        if not g.get("id"):
            continue
        winner = g.get("winner") if g.get("winner") in ("white", "black") else None
        games.append(RefGame(str(g["id"]), source, g.get("uci"), _player(g.get("white")), _player(g.get("black")),
                             _int(g.get("year")), g.get("month") if isinstance(g.get("month"), str) else None, winner))
    op = data.get("opening")
    opening = {"eco": op.get("eco"), "name": op.get("name")} if isinstance(op, dict) else None
    status = ST_OK if (w + d_ + b) > 0 else ST_EMPTY
    return DbResult(status, source, profile_key, params, fetched_at, w, d_, b, tuple(moves), tuple(games), opening)


# --- Netz ---------------------------------------------------------------------------------
def _urllib_transport(url: str, headers: dict, timeout: float):
    """Standard-Transport (urllib, Zertifikate aus certifi falls vorhanden)."""
    import ssl
    import urllib.error
    import urllib.request
    try:
        import certifi
        ctx = ssl.create_default_context(cafile=certifi.where())
    except ImportError:  # pragma: no cover
        ctx = ssl.create_default_context()
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=ctx) as r:
            return r.status, r.headers.get("Content-Type", ""), r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.headers.get("Content-Type", "") if e.headers else "", e.read() or b""


class ExplorerClient:
    """Eine Anfrage nach der anderen, Mindestabstand zwischen Anfragen, saubere Fehler.

    ``transport(url, headers, timeout) -> (status, content_type, body)``; wirft bei
    Netzwerkfehlern (socket.timeout/TimeoutError -> Zeitüberschreitung, OSError -> Netz)."""

    USER_AGENT = "OpeningTrainer (personal opening repertoire tool)"

    def __init__(self, token: str = "", transport=None, min_interval_s: float = 1.0,
                 timeout_s: float = 20.0, sleep=time.sleep, clock=time.monotonic) -> None:
        self.token = token or ""
        self.transport = transport or _urllib_transport
        self.min_interval_s = min_interval_s
        self.timeout_s = timeout_s
        self.sleep, self.clock = sleep, clock
        self._last = None
        self.requests = 0

    def _headers(self) -> dict:
        h = {"User-Agent": self.USER_AGENT, "Accept": "application/json"}
        if self.token:
            h["Authorization"] = "Bearer " + self.token
        return h

    def _pace(self) -> None:
        if self._last is not None:
            wait = self.min_interval_s - (self.clock() - self._last)
            if wait > 0:
                self.sleep(wait)
        self._last = self.clock()

    def _get(self, url: str):
        self._pace()
        self.requests += 1
        try:
            return self.transport(url, self._headers(), self.timeout_s), None
        except TimeoutError as e:
            return None, DbError(ERR_TIMEOUT, f"Zeitüberschreitung: {e}")
        except OSError as e:
            msg = str(e)
            kind = ERR_TIMEOUT if "timed out" in msg.lower() else ERR_NETWORK
            return None, DbError(kind, f"Netzwerkfehler: {msg}")

    def query(self, profile: DbProfile, fen: str) -> DbResult:
        import urllib.parse
        params = profile.params(fen)
        base = DbResult(ST_FAILED, profile.source, profile.key, params)
        probs = profile.validate()
        if probs:
            return replace(base, error=DbError(ERR_INVALID, "; ".join(probs)))
        url = f"{HOST}/{profile.source}?{urllib.parse.urlencode(params)}"
        resp, err = self._get(url)
        if err:
            return replace(base, error=err)
        status, _ctype, body = resp
        if status == 429:
            return replace(base, error=DbError(ERR_RATE, "Rate Limit (HTTP 429) — mindestens 1 Minute warten", 429))
        if status in (401, 403):
            return replace(base, error=DbError(ERR_AUTH, f"Zugriff verweigert (HTTP {status}) — Lichess-Token prüfen",
                                               status))
        if status != 200:
            text = body[:200].decode("utf-8", "replace") if body else ""
            return replace(base, error=DbError(ERR_HTTP, f"HTTP {status}: {text}".strip(), status))
        try:
            return parse_response(json.loads(body.decode("utf-8")), profile.source, profile.key, params, now_iso())
        except (ValueError, UnicodeDecodeError) as e:
            return replace(base, error=DbError(ERR_INVALID, f"Antwort unlesbar: {e}", status))

    def pgn(self, game_id: str) -> tuple[str | None, DbError | None]:
        """Vollständige Meisterpartie (dokumentiert: /masters/pgn/{id})."""
        if not re.match(r"^[A-Za-z0-9]{1,16}$", game_id or ""):
            return None, DbError(ERR_INVALID, "ungültige Partie-ID")
        resp, err = self._get(f"{HOST}/masters/pgn/{game_id}")
        if err:
            return None, err
        status, _ct, body = resp
        if status == 200:
            return body.decode("utf-8", "replace"), None
        if status == 404:
            return None, DbError(ERR_HTTP, "Partie nicht gefunden (HTTP 404)", 404)
        if status == 429:
            return None, DbError(ERR_RATE, "Rate Limit (HTTP 429)", 429)
        return None, DbError(ERR_HTTP, f"HTTP {status}", status)


# --- Persistenter Cache -------------------------------------------------------------------
def cache_key(source: str, params: dict) -> str:
    """Alle ergebnisrelevanten Parameter: Quelle + vollständige Abfrage (fen, Zeitraum,
    Filter, Kandidaten-/Partienbegrenzung …), sortiert. FEN ohne Zugzähler."""
    p = dict(params)
    if "fen" in p:
        parts = str(p["fen"]).split()
        p["fen"] = " ".join(parts[:4])            # Halbzug-/Zugzähler beeinflussen den Explorer nicht
    raw = json.dumps({"source": source, "params": p, "api": HOST}, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode()).hexdigest()


class DbCache:
    FORMAT = 1

    def __init__(self) -> None:
        self.entries: dict = {}

    @classmethod
    def load(cls, path) -> "DbCache":
        c = cls()
        try:
            with open(path, encoding="utf-8") as fh:
                data = json.load(fh)
            if isinstance(data, dict) and data.get("format") == cls.FORMAT:
                c.entries = dict(data.get("entries", {}))
        except (OSError, ValueError):
            from opening_trainer.atomic_io import keep_damaged_copy
            try:
                keep_damaged_copy(path)
            except OSError:
                pass
        return c

    def save(self, path) -> None:
        from opening_trainer.atomic_io import atomic_write_text
        atomic_write_text(path, json.dumps({"format": self.FORMAT, "entries": self.entries}, ensure_ascii=False))

    def get(self, source: str, params: dict) -> DbResult | None:
        e = self.entries.get(cache_key(source, params))
        if not e:
            return None
        try:
            return replace(result_from_dict(e), from_cache=True)
        except (KeyError, TypeError, ValueError):
            return None

    def put(self, r: DbResult) -> bool:
        """Nur erfolgreiche Abfragen (ok/leer) — Fehler werden NIE gespeichert."""
        if r.status not in (ST_OK, ST_EMPTY):
            return False
        self.entries[cache_key(r.source, r.params)] = result_to_dict(replace(r, from_cache=False))
        return True
