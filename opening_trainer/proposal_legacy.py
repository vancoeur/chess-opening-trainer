"""Alte »Übernehmen«-Entscheidungen in Vorschläge umwandeln (Achim 2026-12-17, Redteam B12).

Bis heute legte »Übernehmen« auf der Befund-Seite einen bestätigten »Zug ersetzen«-Vorschlag an
(der alte Zug wäre in der neuen Fassung samt Fortsetzung verschwunden). Diese Bestätigungen
werden zu OFFENEN Vorschlägen als Anhang; die alte Bestätigung wird mit Begründung abgelegt,
damit sie in »Neue Fassung« nicht mehr auftaucht. Nichts an den PGN-Dateien ändert sich.
"""
from __future__ import annotations

import shutil
from datetime import date
from pathlib import Path

import chess

from opening_trainer import proposals as pr
from opening_trainer import revision_changes as rc
from opening_trainer.comments import is_instructional

REASON = "übertragen nach »Offene Vorschläge« (Zug ersetzen ist abgeschaltet)"


def pending(rev_state) -> list:
    return [p for p in rev_state.proposals
            if p.get("kind") == "replace_move" and p.get("status") == rc.CONFIRMED and not p.get("migrated_to")
            and not (p.get("params") or {}).get("keep_old", False)]      # nur die, die den alten Zug löschen


def backup(rev_state_path) -> Path | None:
    src = Path(rev_state_path)
    if not src.exists():
        return None
    dst = src.with_name(f"revision_state_vor_Vorschlaegen_{date.today().isoformat()}.json")
    n = 2
    while dst.exists():
        dst = src.with_name(f"revision_state_vor_Vorschlaegen_{date.today().isoformat()}_{n}.json")
        n += 1
    shutil.copy2(src, dst)
    return dst


def migrate(rev_state, store: pr.ProposalStore, locate=None) -> list[dict]:
    """Wandelt alle bestätigten »Zug ersetzen« um. ``locate(item) -> {"chapters", "orphan"}``
    (Kapitel ohne Lehrmaterial). Liefert die neuen/aufgefrischten Vorschläge."""
    out = []
    for p in pending(rev_state):
        prm = p.get("params") or {}
        path = list(p.get("path_uci") or [])
        try:
            color = "black" if pr.board_after(path).turn == chess.BLACK else "white"
            item = pr.new_item(p["file"], path, prm["old_uci"], prm["new_uci"], color=color,
                               chapters=[p.get("chapter", "")], source="stockfish",
                               reason="aus einer früheren »Übernehmen«-Entscheidung",
                               finding_id=p.get("finding_id") or "")
        except (pr.ProposalError, KeyError, ValueError):
            continue
        teaching = is_instructional(p.get("chapter", ""))
        if locate is not None:
            loc = locate(item)
            if not loc["orphan"]:
                item["chapters"] = loc["chapters"]
                teaching = False
        item["instructional"] = teaching
        item["legacy_from"] = p["id"]
        if teaching:
            item["analysis"] = {"state": pr.AN_DONE, "skipped": "lehrmaterial"}
        it, _new = store.add(item)
        if teaching:
            it["analysis"] = {"state": pr.AN_DONE, "skipped": "lehrmaterial"}
        it["legacy_from"] = p["id"]
        it["instructional"] = teaching
        rc.decide(p, rc.REJECTED, REASON)
        p["migrated_to"] = it["id"]
        fid = p.get("finding_id")
        if fid and rev_state.status(fid) == "aenderung_bestaetigt":
            rev_state.set_status(fid, "vorschlag_gespeichert", REASON)
        out.append(it)
    return out
