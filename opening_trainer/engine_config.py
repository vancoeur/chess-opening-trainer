"""Engine-Konfiguration: Pfad, Identifikation, Analyseprofile (ohne Qt).

Grenzen werden NICHT fest verdrahtet, sondern aus den UCI-Optionen der
tatsächlich verwendeten Engine gelesen (``EngineCapabilities``). Die Profile
gelten nur für Analysen (künftiger Theorie-Modus); Training und Sparring
benutzen sie NICHT und bleiben unverändert.
"""
from __future__ import annotations

import json
import os
import re
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path

import chess.engine

from opening_trainer.atomic_io import atomic_write_text

# Stockfish rechnet höchstens bis Halbzug 246 (MAX_PLY); als Tiefengrenze 245.
DEPTH_MIN, DEPTH_MAX = 1, 245
TIME_MAX_S = 3600.0

PROFILE_ORDER = ("schnell", "theorie", "tiefe", "referenz")


@dataclass(frozen=True)
class AnalysisProfile:
    key: str
    depth: int
    multipv: int
    threads: int
    hash_mb: int
    time_limit_s: float | None = None     # optional: Suche endet spätestens nach x s
    clear_hash: bool = False              # Hash-Tabelle vor jeder neuen Stellung leeren (reproduzierbar)

    def limit(self) -> chess.engine.Limit:
        return chess.engine.Limit(depth=self.depth, time=self.time_limit_s)

    def engine_options(self) -> dict:
        """UCI-Optionen, die vor der Analyse gesetzt werden. MultiPV verwaltet
        python-chess selbst (``analyse(..., multipv=n)``)."""
        return {"Threads": self.threads, "Hash": self.hash_mb}


DEFAULT_PROFILES: dict[str, AnalysisProfile] = {
    "schnell": AnalysisProfile("schnell", depth=22, multipv=3, threads=2, hash_mb=128),
    "theorie": AnalysisProfile("theorie", depth=22, multipv=3, threads=4, hash_mb=256),
    "tiefe": AnalysisProfile("tiefe", depth=30, multipv=5, threads=4, hash_mb=512),
    # Referenz: 1 Thread + Hash leeren je Stellung -> so reproduzierbar wie möglich
    "referenz": AnalysisProfile("referenz", depth=30, multipv=3, threads=1, hash_mb=512,
                                time_limit_s=None, clear_hash=True),
}


# Was eine Theorieanalyse mindestens braucht. Flacher übersieht sie Ungenauigkeiten (gemessen 2026-12-19:
# Tiefe 16 fand 22 von 29 Befunden ab 0,30), ohne dass man es dem Ergebnis ansieht. Gilt für JEDES Profil (Achim).
MIN_DEPTH = 22
MIN_MULTIPV = 3


def minimum(field_: str) -> int | None:
    """Untergrenze eines Profilwerts — None = keine."""
    return {"depth": MIN_DEPTH, "multipv": MIN_MULTIPV}.get(field_)


def sound(p: AnalysisProfile) -> AnalysisProfile:
    """Gespeichertes Profil auf die Untergrenzen heben."""
    return replace(p, depth=max(p.depth, MIN_DEPTH), multipv=max(p.multipv, MIN_MULTIPV))


def for_theory(p: AnalysisProfile) -> AnalysisProfile:
    """So rechnet die Theorieanalyse wirklich: nie flacher als nötig. Ein Zeitlimit schneidet keine Stellung ab
    (halbe Ergebnisse gälten als unvollständig), sondern begrenzt die Tiefe auf das Nötige."""
    p = sound(p)
    return p if p.time_limit_s is None else replace(p, depth=MIN_DEPTH, time_limit_s=None)


@dataclass(frozen=True)
class OptionSpec:
    type: str
    default: object = None
    min: int | None = None
    max: int | None = None


@dataclass(frozen=True)
class EngineCapabilities:
    """Was die laufende Engine über sich verrät (UCI ``id`` + ``option``)."""

    name: str
    author: str
    path: str
    options: dict = field(default_factory=dict)   # Name -> OptionSpec

    @property
    def version(self) -> str:
        m = re.search(r"Stockfish\s+(\S+)", self.name)
        return m.group(1) if m else ""

    @property
    def network(self) -> str:
        """Verwendetes neuronales Netz (EvalFile[/EvalFileSmall]), soweit gemeldet."""
        parts = [str(self.options[k].default) for k in ("EvalFile", "EvalFileSmall")
                 if k in self.options and self.options[k].default not in (None, "", "<empty>")]
        return " + ".join(parts)

    def supports(self, option: str) -> bool:
        return option in self.options

    def bounds(self) -> dict:
        """Gültige Grenzen je Profil-Parameter (nach den Engine-Fähigkeiten)."""
        def rng(opt, fallback):
            spec = self.options.get(opt)
            if spec is None or spec.min is None or spec.max is None:
                return fallback
            return (int(spec.min), int(spec.max))
        return {
            "depth": (DEPTH_MIN, DEPTH_MAX),
            "multipv": rng("MultiPV", (1, 1)),
            "threads": rng("Threads", (1, 1)),
            "hash_mb": rng("Hash", (1, 16)),
            "time_limit_s": (0.01, TIME_MAX_S),
        }

    @classmethod
    def from_engine(cls, engine, path: str = "") -> "EngineCapabilities":
        opts = {}
        for name, o in engine.options.items():
            opts[name] = OptionSpec(type=str(o.type), default=o.default,
                                    min=o.min if o.min is not None else None,
                                    max=o.max if o.max is not None else None)
        return cls(name=str(engine.id.get("name", "")), author=str(engine.id.get("author", "")),
                   path=str(path), options=opts)


def probe_engine(path: str | Path, timeout: float = 10.0) -> EngineCapabilities:
    """Startet die Engine kurz, liest Identität und UCI-Optionen, beendet sie."""
    eng = chess.engine.SimpleEngine.popen_uci(str(path), timeout=timeout)
    try:
        return EngineCapabilities.from_engine(eng, str(path))
    finally:
        try:
            eng.quit()
        except Exception:  # noqa: BLE001
            pass


@dataclass(frozen=True)
class ProfileProblem:
    field: str
    value: object
    low: object
    high: object
    hard: bool = True          # True = ungültig (Engine lehnt ab); False = nur Hinweis (Hardware)


def validate_profile(p: AnalysisProfile, caps: EngineCapabilities,
                     cpu_count: int | None = None, ram_mb: int | None = None) -> list[ProfileProblem]:
    """Prüft ein Profil gegen die Engine-Grenzen (hart) und die Hardware (Hinweis)."""
    problems: list[ProfileProblem] = []
    b = caps.bounds()
    for f in ("depth", "multipv", "threads", "hash_mb"):
        lo, hi = b[f]
        v = getattr(p, f)
        if not isinstance(v, int) or v < lo or v > hi:
            problems.append(ProfileProblem(f, v, lo, hi))
    if p.time_limit_s is not None:
        lo, hi = b["time_limit_s"]
        if not (lo <= p.time_limit_s <= hi):
            problems.append(ProfileProblem("time_limit_s", p.time_limit_s, lo, hi))
    cpu = cpu_count if cpu_count is not None else (os.cpu_count() or 1)
    if p.threads > cpu:
        problems.append(ProfileProblem("threads", p.threads, 1, cpu, hard=False))
    if ram_mb and p.hash_mb > ram_mb // 2:
        problems.append(ProfileProblem("hash_mb", p.hash_mb, 1, ram_mb // 2, hard=False))
    return problems


def clamp_profile(p: AnalysisProfile, caps: EngineCapabilities) -> AnalysisProfile:
    """Profil in die Engine-Grenzen ziehen (z. B. nach Wechsel auf eine schwächere Engine)."""
    b = caps.bounds()
    vals = {}
    for f in ("depth", "multipv", "threads", "hash_mb"):
        lo, hi = b[f]
        vals[f] = min(max(int(getattr(p, f)), lo), hi)
    t = p.time_limit_s
    if t is not None:
        lo, hi = b["time_limit_s"]
        t = min(max(float(t), lo), hi)
    return replace(p, time_limit_s=t, **vals)


@dataclass
class EngineSettings:
    """Gespeicherte Engine-Einstellungen (Datei ``engine_settings.json``)."""

    stockfish_path: str | None = None            # None = mitgelieferte Engine
    profiles: dict = field(default_factory=lambda: dict(DEFAULT_PROFILES))

    def profile(self, key: str) -> AnalysisProfile:
        return self.profiles.get(key) or DEFAULT_PROFILES[key]

    def to_dict(self) -> dict:
        return {"version": 1, "stockfish_path": self.stockfish_path,
                "profiles": {k: asdict(v) for k, v in self.profiles.items()}}

    @classmethod
    def from_dict(cls, data) -> "EngineSettings":
        s = cls()
        if not isinstance(data, dict):
            return s
        path = data.get("stockfish_path")
        s.stockfish_path = str(path) if isinstance(path, str) and path.strip() else None
        raw = data.get("profiles")
        if isinstance(raw, dict):
            for key in PROFILE_ORDER:
                d = raw.get(key)
                if not isinstance(d, dict):
                    continue
                try:
                    t = d.get("time_limit_s")
                    s.profiles[key] = sound(AnalysisProfile(
                        key=key, depth=int(d["depth"]), multipv=int(d["multipv"]),
                        threads=int(d["threads"]), hash_mb=int(d["hash_mb"]),
                        time_limit_s=float(t) if t not in (None, "") else None,
                        clear_hash=bool(d.get("clear_hash", DEFAULT_PROFILES[key].clear_hash))))
                except (KeyError, TypeError, ValueError):
                    continue                              # kaputtes Profil -> Standard bleibt
        return s

    @classmethod
    def load(cls, path: str | Path) -> "EngineSettings":
        p = Path(path)
        if not p.exists():
            return cls()
        try:
            return cls.from_dict(json.loads(p.read_text(encoding="utf-8")))
        except (OSError, ValueError, UnicodeDecodeError):
            return cls()

    def save(self, path: str | Path) -> None:
        atomic_write_text(path, json.dumps(self.to_dict(), ensure_ascii=False, indent=2))
