"""Tagesstand von »Heute fällig« über einen Neustart hinweg (Achim 2026-12-09).

Gespeichert wird nur, was ein Neustart sonst verliert:
- ``practised``: wie viele Züge heute in »Heute fällig« beantwortet/gelernt wurden
  (für »Heute schon N geübt«),
- ``pending_recall``: heute neu gelernte Stellungen (EPD), deren Nachfrage am
  Rundenende noch aussteht — beim nächsten Start am selben Tag kommen sie wieder.

Gehört der gespeicherte Stand zu einem anderen Tag, gilt er als leer.
Kein Qt, keine Bäume — nur Datum, Zahl, EPD-Liste."""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path


class DayProgress:
    def __init__(self, path: Path | None, today: date):
        self.path = Path(path) if path is not None else None
        self.day = today.isoformat()
        self.practised = 0
        self.pending_recall: list[str] = []

    @classmethod
    def load(cls, path: Path | None, today: date) -> "DayProgress":
        dp = cls(path, today)
        if dp.path is None or not dp.path.exists():
            return dp
        try:
            raw = json.loads(dp.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return dp                                   # kaputte Datei: leer anfangen
        if not isinstance(raw, dict) or raw.get("date") != dp.day:
            return dp                                   # anderer Tag: leer
        try:
            dp.practised = max(0, int(raw.get("practised", 0)))
        except (TypeError, ValueError):
            dp.practised = 0
        rec = raw.get("pending_recall", [])
        if isinstance(rec, list):
            dp.pending_recall = [e for e in dict.fromkeys(rec) if isinstance(e, str)]
        return dp

    def save(self) -> None:
        if self.path is None:
            return
        data = {"date": self.day, "practised": self.practised,
                "pending_recall": self.pending_recall}
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(self.path)

    def add_practised(self, n: int = 1) -> None:
        self.practised += max(0, n)

    def add_recall(self, epd: str) -> None:
        if epd not in self.pending_recall:
            self.pending_recall.append(epd)

    def recall_done(self, epd: str) -> None:
        if epd in self.pending_recall:
            self.pending_recall.remove(epd)
