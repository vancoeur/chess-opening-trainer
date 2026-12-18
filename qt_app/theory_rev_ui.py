"""Revisionsarbeitsplatz der Theorieanalyse-Seite (Auftrag 6). Fachlogik:
``opening_trainer/revision.py``, ``revision_changes.py``, ``revision_compare.py``.
Nichts hier verändert Repertoire oder PGN-Quellen; neue Fassungen sind neue Dateien."""
from __future__ import annotations

import json
from pathlib import Path

import chess
from PySide6 import QtCore, QtGui, QtWidgets

from opening_trainer import opening_db as odb
from opening_trainer import revision as rv
from opening_trainer import revision_changes as rc
from opening_trainer import theory as th
from opening_trainer import theory_db as tdb
from opening_trainer import theory_table as ttab
from qt_app.i18n import t
from qt_app import ui_style

VIEW_REV = "rev"
_REV_TO_TH = {rv.P_CHECK: 1, rv.P_HIGH: 2, rv.P_URGENT: 3, rv.P_MATE: 4}


SOURCE_LABELS = {"repertoire": ("Repertoirezug", "repertoire move"), "engine_best": ("bester Engine-Zug", "engine best"),
                 "engine_multipv": ("Engine-Kandidat", "engine candidate"),
                 "master_database": ("Meisterpraxis", "master practice"),
                 "db_supplemental_root_moves": ("nachgerechnet", "re-evaluated"), "manual": ("manuell", "manual")}
BASIS_LABELS = {"multipv": ("Engine-Kandidat", "engine candidate"), "root_moves": ("Einzelsuche", "single-move search"),
                "db_supplemental_root_moves": ("nachgerechnet", "re-evaluated")}


def _src(names) -> str:
    return ", ".join(_lbl(SOURCE_LABELS, n) for n in names) or "—"


def german_buttons(bb: QtWidgets.QDialogButtonBox) -> None:
    """Standardknöpfe in der Sprache der App beschriften (Qt bringt sonst Englisch)."""
    for std, de, en in ((QtWidgets.QDialogButtonBox.Ok, "OK", "OK"),
                        (QtWidgets.QDialogButtonBox.Save, "Speichern", "Save"),
                        (QtWidgets.QDialogButtonBox.Cancel, "Abbrechen", "Cancel"),
                        (QtWidgets.QDialogButtonBox.RestoreDefaults, "Standardwerte", "Restore defaults")):
        b = bb.button(std)
        if b is not None:
            b.setText(t(de, en))


def _lbl(d: dict, key: str) -> str:
    de, en = d.get(key, (key, key))
    return t(de, en)


class RevisionPanelMixin:
    # ---------- Aufbau ----------
    def _make_rev_widgets(self) -> None:
        """Bedienelemente der Revision (angeordnet von der Seite)."""
        self.rev_state = rv.RevisionState.load(self.rev_state_path())
        self.rev_go_btn = QtWidgets.QPushButton(t("③  Befunde durchgehen", "③  Review findings"))
        self.rev_go_btn.clicked.connect(self.go_to_findings)
        self.rev_props_btn = QtWidgets.QPushButton(t("Vorschläge && neue Fassung …", "Proposals && new version …"))
        self.rev_props_btn.clicked.connect(lambda: self.proposals_dialog())
        # Aktionen für die gewählte Stellung
        specs = (("rev_status_btn", ("Status setzen …", "Set status …"), self.edit_rev_status),
                 ("rev_comment_btn", ("Kommentar …", "Comment …"), self.add_rev_comment),
                 ("rev_cmp_btn", ("Kandidaten vergleichen …", "Compare candidates …"), self.compare_candidates_dialog),
                 ("rev_prop_btn", ("Änderung vorschlagen …", "Propose change …"), self.propose_change_dialog),
                 ("rev_end_btn", ("Variantenende kennzeichnen …", "Mark variation end …"), self.mark_end_dialog),
                 ("rev_period_btn", ("Zeiträume vergleichen …", "Compare periods …"), self.compare_periods_dialog),
                 ("rev_requery_btn", ("Datenbank erneut (100 Züge)", "Re-query database (100 moves)"),
                  self.requery_selected))
        for attr, (de, en), fn in specs:
            act = QtGui.QAction(t(de, en), self)
            act.triggered.connect(lambda _=False, f=fn: f())
            setattr(self, attr, act)

    def go_to_findings(self) -> None:
        self.view.setCurrentIndex(self.view.findData(VIEW_REV))

    def final_status(self) -> dict | None:
        if self.report is None:
            return None
        return rv.final_status(self.report, self.rev_state, self.findings())

    def final_status_text(self) -> str:
        fs = self.final_status()
        if fs is None:
            return t("—", "—")
        sym = {rv.FS_DONE: "✓", rv.FS_OPEN: "✗", rv.FS_NA: "–"}
        parts = []
        for key, de, en in rv.FINAL_STAGES:
            parts.append(f"{sym[fs[key]['state']]}\u00a0{t(de, en)}")       # Zeichen bleibt am Text
        return "   ·   ".join(parts)

    def _build_rev_filters(self, filt) -> None:
        self.rev_class = ui_style.Combo()
        self.rev_class.addItem(t("alle Klassen", "all classes"), "")
        for k, (de, en) in rv.CLASSES.items():
            self.rev_class.addItem(f"{k} – {t(de, en)}", k)
        self.rev_status = ui_style.Combo()
        self.rev_status.addItem(t("jeder Status", "any status"), "")
        for k, (de, en) in rv.STATUSES.items():
            self.rev_status.addItem(t(de, en), k)
        for w in (self.rev_class, self.rev_status):
            w.currentIndexChanged.connect(self.fill_table)
            filt.addWidget(w)

    def rev_state_path(self) -> Path:
        return Path(self.win.analysis_cache_path).parent / "revision_state.json"

    def save_rev_state(self) -> None:
        try:
            self.rev_state.save(self.rev_state_path())
        except OSError:
            pass
        if self.report is not None:
            self.report.revision = self.rev_state
        if hasattr(self, "_color_steps"):
            self._color_steps()                     # Abschlussstufen + Schritt ③ aktuell halten

    def attach_rev_state(self) -> None:
        """Bericht bekommt den gespeicherten Bearbeitungsstand; Einträge aus einem geöffneten
        Bericht werden ERGÄNZT (nichts im Datenordner wird überschrieben)."""
        if self.report is None:
            return
        other = self.report.revision
        if other is not None and other is not self.rev_state:
            for fid, e in other.findings.items():
                self.rev_state.findings.setdefault(fid, e)
            for k, v in other.end_marks.items():
                self.rev_state.end_marks.setdefault(k, v)
            ids = {c.get("id") for c in self.rev_state.comparisons}
            self.rev_state.comparisons += [c for c in other.comparisons if c.get("id") not in ids]
            ids = {p["id"] for p in self.rev_state.proposals}
            self.rev_state.proposals += [p for p in other.proposals if p["id"] not in ids]
            self.save_rev_state()
        self.report.revision = self.rev_state

    def _rev_actions(self, idle: bool) -> None:
        if not hasattr(self, "rev_status_btn"):
            return
        have = self.report is not None
        obj = getattr(self, "shown_obj", None)
        sel = have and obj is not None
        for b in (self.rev_status_btn, self.rev_comment_btn, self.rev_cmp_btn, self.rev_prop_btn):
            b.setEnabled(idle and sel)
        self.rev_end_btn.setEnabled(idle and sel and isinstance(obj, th.EndpointResult))
        db = getattr(self.report, "database", None) if have else None
        self.rev_period_btn.setEnabled(idle and sel and bool(getattr(self.win, "_lichess_token", "")))
        self.rev_requery_btn.setEnabled(idle and sel and db is not None)
        n_open = sum(1 for p in self.rev_state.proposals if p["status"] == rc.PROPOSED)
        n_conf = sum(1 for p in self.rev_state.proposals if p["status"] == rc.CONFIRMED)
        self.rev_props_btn.setText(t(f"Vorschläge && neue Fassung ({n_open} offen, {n_conf} bestätigt) …",
                                     f"Proposals && new version ({n_open} open, {n_conf} confirmed) …"))
        self.rev_props_btn.setEnabled(idle and bool(self.rev_state.proposals))
        self.rev_go_btn.setEnabled(have)

    # ---------- Befundliste ----------
    def findings(self) -> list:
        if self.report is None:
            return []
        self.report.revision = self.rev_state
        return rv.build_findings(self.report, self.rev_state)

    def _obj_for_key(self, key: str):
        for coll in (self.report.own, self.report.opponent, self.report.endpoints):
            for r in coll:
                if r.position_key == key:
                    return r
        return None

    def rev_rows(self):
        heads = [t("Priorität", "Priority"), t("Klassen", "Classes"), t("Status", "Status"), t("Kapitel", "Chapter"),
                 t("Variantenpfad", "Variation path"), t("am Zug", "to move"), t("Begründung", "Reason"),
                 t("Grundlage", "Basis")]
        rows = []
        cls_f = self.rev_class.currentData() if hasattr(self, "rev_class") else ""
        st_f = self.rev_status.currentData() if hasattr(self, "rev_status") else ""
        for f in self.findings():
            if cls_f and cls_f not in f.classes:
                continue
            status = self.rev_state.status(f.id)
            if st_f and status != st_f:
                continue
            obj = self._obj_for_key(f.id)
            if obj is None:
                continue
            o = f.occurrences[0]
            rank = rv.PRIORITY_RANK[f.priority]
            reason = next((r.text for r in sorted(f.rules, key=lambda r: -rv.PRIORITY_RANK[r.priority])), "—")
            side = t("eigener Zug", "own move") if (f.to_move == "white") == (self.report.color == chess.WHITE) \
                else t("Gegner", "opponent")
            basis = t("vollständig", "complete") if f.complete else t("UNVOLLSTÄNDIG", "INCOMPLETE")
            rows.append(([(_lbl(rv.PRIORITY_LABELS, f.priority), rank), ("".join(f.classes) or "—", "".join(f.classes)),
                          (_lbl(rv.STATUSES, status), status), (self._ch(o["chapter"]), o["chapter"]),
                          (o["path"] or t("(Start)", "(start)"), o["path"]), (side, side), (reason, reason),
                          (basis, basis)],
                         obj, _REV_TO_TH.get(f.priority, 0), _REV_TO_TH.get(f.priority, 0), obj.fen))
        return heads, rows

    # ---------- Detail ----------
    def rev_detail_lines(self, obj) -> list[str]:
        if self.report is None:
            return []
        key = getattr(obj, "position_key", "")
        f = next((x for x in self.findings() if x.id == key), None)
        if f is None:
            return []
        L = ["", t(f"— Revision: {_lbl(rv.PRIORITY_LABELS, f.priority)} · Klassen "
                   f"{', '.join(f'{c} ({_lbl(rv.CLASSES, c)})' for c in f.classes) or '—'}",
                   f"— Revision: {_lbl(rv.PRIORITY_LABELS, f.priority)} · classes "
                   f"{', '.join(f'{c} ({_lbl(rv.CLASSES, c)})' for c in f.classes) or '—'}")]
        if not f.complete:
            L.append(t("Analysegrundlage UNVOLLSTÄNDIG — gilt nicht als bestanden.",
                       "Analysis basis INCOMPLETE — does not count as passed."))
        for r in f.rules:
            lvl = t("Hinweis", "Note") if r.priority == rv.P_NONE else _lbl(rv.PRIORITY_LABELS, r.priority)
            L.append(f"  [{r.cls} · {lvl}] {r.text}")
        e = self.rev_state.findings.get(f.id, {})
        L.append(t(f"Status: {_lbl(rv.STATUSES, self.rev_state.status(f.id))}",
                   f"Status: {_lbl(rv.STATUSES, self.rev_state.status(f.id))}"))
        for d in e.get("history", []):
            L.append(f"  {d['at'][:16].replace('T', ' ')}: {_lbl(rv.STATUSES, d['from'])} → {_lbl(rv.STATUSES, d['to'])}"
                     + (f" — {d['reason']}" if d["reason"] else ""))
        for c in e.get("comments", []):
            L.append(f"  💬 {c['at'][:16].replace('T', ' ')}: {c['text']}")
        for g in rv.repertoire_gaps(self.report, self.rev_state):
            if g["position_key"] == key and g["kind"] not in ("open_end",):
                L.append(t("  Lücke: ", "  Gap: ") + g["kind"] + (f" {g.get('san', '')}" if g.get("san") else "")
                         + (f" ({g.get('covered_in')})" if g.get("covered_in") else ""))
        for c in self.rev_state.comparisons:
            if c.get("position_key") == key:
                pr = c["profile"]
                L.append(t(f"Kandidatenvergleich {c['analysed_at'][:16].replace('T', ' ')} (Tiefe {pr['depth']}, "
                           f"MultiPV {c['multipv']}, {pr['threads']} Thread, Hash {pr['hash_mb']} MB, geleert, "
                           f"{'vollständig' if c['complete'] else 'UNVOLLSTÄNDIG'}):",
                           f"Candidate comparison {c['analysed_at'][:16].replace('T', ' ')} (depth {pr['depth']}, "
                           f"MultiPV {c['multipv']}, {pr['threads']} thread, hash {pr['hash_mb']} MB, cleared, "
                           f"{'complete' if c['complete'] else 'INCOMPLETE'}):"))
                for x in c["results"]:
                    ev = x["eval"]
                    evs = "—" if not ev else (f"#{ev['mate_white']}" if ev["type"] == "mate" else f"{ev['cp_white'] / 100:+.2f}")
                    L.append(f"    {x['san']}: {evs} ({t('Tiefe', 'depth')} {x['depth']}) · {_src(x.get('sources', []))}")
        for p in self.rev_state.proposals:
            if p.get("finding_id") == key:
                L.append(t(f"Vorschlag ({_lbl(rc.STATUS_LABELS, p['status'])}): {_lbl(rc.KIND_LABELS, p['kind'])} — "
                           f"{rc.describe(p, True)}",
                           f"Proposal ({_lbl(rc.STATUS_LABELS, p['status'])}): {_lbl(rc.KIND_LABELS, p['kind'])} — "
                           f"{rc.describe(p, False)}"))
        runs = ([self.report.database] if self.report.database is not None else []) + list(self.report.db_runs)
        cr = tdb.compare_runs(runs, key) if len(runs) >= 2 else None
        if cr:
            L.append(t("Datenbankläufe im Vergleich:", "Database runs compared:"))
            for per in cr["periods"]:
                L.append(f"    {per['profile_key']}: {per['since'] or '…'}–{per['until'] or '…'} · {per['games_total']} "
                         + t("Partien", "games"))
            for m in cr["moves"]:
                parts = " | ".join(_games_pct(x) for x in m["per_run"])
                ch = ", ".join(c["kind"] for c in m["changes"])
                L.append(f"    {m['san']}: {parts}" + (f" → {ch}" if ch else ""))
            if cr["overlapping_periods"]:
                L.append(t("    ACHTUNG: Zeiträume überlappen.", "    NOTE: periods overlap."))
        return L

    # ---------- Status / Kommentar / Endstellung ----------
    def _selected_key(self):
        obj = getattr(self, "shown_obj", None)
        return obj, getattr(obj, "position_key", "")

    def edit_rev_status(self, status: str | None = None, reason: str | None = None) -> None:
        obj, key = self._selected_key()
        if not key:
            return
        if status is None:
            dlg = QtWidgets.QDialog(self)
            dlg.setWindowTitle(t("Bearbeitungsstatus", "Review status"))
            form = QtWidgets.QFormLayout(dlg)
            combo = ui_style.Combo()
            for k, (de, en) in rv.STATUSES.items():
                combo.addItem(t(de, en), k)
            combo.setCurrentIndex(combo.findData(self.rev_state.status(key)))
            why = QtWidgets.QLineEdit()
            form.addRow(t("Status", "Status"), combo)
            form.addRow(t("Begründung (optional)", "Reason (optional)"), why)
            bb = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Save | QtWidgets.QDialogButtonBox.Cancel)
            german_buttons(bb)
            form.addRow(bb)
            bb.accepted.connect(lambda: (self.edit_rev_status(combo.currentData(), why.text()), dlg.accept()))
            bb.rejected.connect(dlg.reject)
            self._rev_dialog = (dlg, combo, why)
            dlg.open()
            return
        self.rev_state.set_status(key, status, reason or "")
        self.save_rev_state()
        self.show_result(obj)
        self.fill_table()

    def add_rev_comment(self, text: str | None = None) -> None:
        obj, key = self._selected_key()
        if not key:
            return
        if text is None:
            text, ok = QtWidgets.QInputDialog.getMultiLineText(
                self, t("Kommentar / theoretische Begründung", "Comment / theoretical reasoning"),
                t("Kommentar:", "Comment:"))
            if not ok:
                return
        if not text.strip():
            return
        self.rev_state.add_comment(key, text)
        self.save_rev_state()
        self.show_result(obj)

    def mark_end_dialog(self, mark: str | None = "ask", reason: str = "") -> None:
        obj, key = self._selected_key()
        if not isinstance(obj, th.EndpointResult):
            return
        if mark == "ask":
            items = [t("bewusst abgeschlossen", "deliberately closed"), t("weiter untersuchen", "needs further work"),
                     t("Kennzeichnung entfernen", "remove mark")]
            choice, ok = QtWidgets.QInputDialog.getItem(self, t("Variantenende", "Variation end"),
                                                        t("Kennzeichnung:", "Mark:"), items, 0, False)
            if not ok:
                return
            mark = {items[0]: rv.END_DELIBERATE, items[1]: rv.END_NEEDS_WORK, items[2]: None}[choice]
        self.rev_state.mark_end(key, obj.chapter, obj.path, mark, reason)
        self.save_rev_state()
        self.show_result(obj)
        self.fill_table()

    # ---------- Kandidatenvergleich ----------
    def compare_candidates_dialog(self, chosen: list | None = None, engine_factory=None) -> None:
        obj, key = self._selected_key()
        if not key or self._thread is not None:
            return
        pos = next((p for p in self.report.positions if p["position_key"] == key), None)
        board = th.board_for(pos, obj.fen)
        cands = rv.candidate_sources(self.report, key, obj.fen)
        if chosen is None:
            dlg = QtWidgets.QDialog(self)
            dlg.setWindowTitle(t("Kandidaten vergleichen (Referenzbedingungen)", "Compare candidates (reference conditions)"))
            lay = QtWidgets.QVBoxLayout(dlg)
            intro = QtWidgets.QLabel(t(
                "Gemeinsame Suche aller gewählten Züge: Tiefe 30, MultiPV = Anzahl der Kandidaten, 1 Thread, "
                "Hash 512 MB, Hash geleert, kein Zeitlimit. Kann einige Minuten dauern (abbrechbar).",
                "Joint search of all selected moves: depth 30, MultiPV = number of candidates, 1 thread, hash 512 MB, "
                "hash cleared, no time limit. May take several minutes (cancellable)."))
            intro.setWordWrap(True)
            lay.addWidget(intro)
            lst = QtWidgets.QListWidget()
            for c in cands:
                prev = "" if c["previous_eval"] is None else t(
                    f" · bisher {self._ev(c['previous_eval'])} ({_lbl(BASIS_LABELS, c['previous_basis'])})",
                    f" · so far {self._ev(c['previous_eval'])} ({_lbl(BASIS_LABELS, c['previous_basis'])})")
                it = QtWidgets.QListWidgetItem(f"{c['san']}  ({_src(c['sources'])}){prev}")
                it.setData(QtCore.Qt.UserRole, c["uci"])
                it.setFlags(it.flags() | QtCore.Qt.ItemIsUserCheckable)
                it.setCheckState(QtCore.Qt.Checked if {"repertoire", "engine_best"} & set(c["sources"])
                                 else QtCore.Qt.Unchecked)
                lst.addItem(it)
            lay.addWidget(lst)
            extra = QtWidgets.QLineEdit()
            extra.setPlaceholderText(t("weitere Züge (SAN, durch Leerzeichen getrennt), z. B. Nf3 d4",
                                       "more moves (SAN, space separated), e.g. Nf3 d4"))
            lay.addWidget(extra)
            bb = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
            german_buttons(bb)
            lay.addWidget(bb)

            def go():
                ucis = [lst.item(i).data(QtCore.Qt.UserRole) for i in range(lst.count())
                        if lst.item(i).checkState() == QtCore.Qt.Checked]
                for tok in extra.text().split():
                    try:
                        ucis.append(board.parse_san(_english_san(tok)).uci())
                    except ValueError:
                        QtWidgets.QMessageBox.warning(dlg, t("Zug", "Move"), t(f"Unbekannter/illegaler Zug: {tok}",
                                                                              f"Unknown/illegal move: {tok}"))
                        return
                if not ucis:
                    return
                dlg.accept()
                self.compare_candidates_dialog(ucis, engine_factory)

            bb.accepted.connect(go)
            bb.rejected.connect(dlg.reject)
            self._cmp_dialog = (dlg, lst, extra)
            dlg.open()
            return
        sources = {c["uci"]: c["sources"] for c in cands}
        for u in chosen:
            sources.setdefault(u, ["manual"])
        history = self.report.history

        def job(should_cancel, progress):
            import chess.engine
            from qt_app.engine import find_stockfish
            sf = find_stockfish()
            if sf is None:
                raise RuntimeError(t("Stockfish nicht gefunden", "Stockfish not found"))
            eng = engine_factory() if engine_factory else chess.engine.SimpleEngine.popen_uci(str(sf))
            try:
                return rv.compare_candidates(eng, board, chosen, rv.reference_profile(), str(sf), history,
                                             should_cancel, sources, key)
            finally:
                try:
                    eng.quit()
                except Exception:  # noqa: BLE001
                    pass

        self._run_in_thread(job, self._on_cmp_done, self._on_db_failed,
                            t(f"Kandidatenvergleich unter Referenzbedingungen ({len(chosen)} Züge, Tiefe 30) …",
                              f"Candidate comparison under reference conditions ({len(chosen)} moves, depth 30) …"))

    def _on_cmp_done(self, c) -> None:
        self._teardown()
        self.rev_state.comparisons.append(rv.comparison_to_json(c))       # angehängt, nichts überschrieben
        self.save_rev_state()
        self.status.setText(self._db_status_before + "\n" + t(
            f"Kandidatenvergleich gespeichert ({'vollständig' if c['complete'] else 'UNVOLLSTÄNDIG'}).",
            f"Candidate comparison stored ({'complete' if c['complete'] else 'INCOMPLETE'})."))
        if getattr(self, "shown_obj", None) is not None:
            self.show_result(self.shown_obj)

    @staticmethod
    def _ev(e) -> str:
        from qt_app.theory_page import eval_text
        return eval_text(e)

    # ---------- Änderungsvorschläge ----------
    def _chapter_candidates(self, chapter: str, history: list) -> list:
        """Alle (Pfad, Kapitelindex, Fingerabdruck) der Quelldateien, deren Kapitel GENAU so heißt
        (App-Name, gleichnamige Kapitel als »X (2)«) und die Zugfolge enthält."""
        out = []
        for e in (self.report.sources or []):
            p = Path(e.get("path", ""))
            if not p.is_file():
                continue
            raw = p.read_bytes()
            games = rc.read_games(raw.decode("utf-8", "replace"))
            for i in rc.locate_chapters(games, chapter, history, p.name):
                out.append((p, i, rc.chapter_fingerprint(raw, games, i, p.name)))
        return out

    def _files_of(self, occs: list) -> list[set]:
        """Je Fundstelle die Quelldateien, in denen ihr Kapitel steht. Jede Datei wird nur einmal gelesen;
        bei nur einer Quelldatei gar nicht."""
        paths = [Path(e.get("path", "")) for e in (self.report.sources or [])]
        if len(paths) == 1:
            return [{paths[0]} for _o in occs]
        out = [set() for _o in occs]
        for p in paths:
            if not p.is_file():
                continue
            games = rc.read_games(p.read_bytes().decode("utf-8", "replace"))
            for k, o in enumerate(occs):
                if rc.locate_chapters(games, o["chapter"], o["history_uci"], p.name):
                    out[k].add(p)
        return out

    def _choose_occurrence(self, occs: list, obj=None):
        """Stellung mit mehreren Fundstellen: ausdrückliche Auswahl (vorausgewählt = gezeigte Zeile)."""
        items = [self._ch(o["chapter"]) for o in occs]
        if len(set(items)) < len(items) or len({o["path"] for o in occs}) > 1:   # Zugfolge nur, wenn sie unterscheidet
            items = [f"{n} · {ttab.book_path(o['path']) or t('(Start)', '(start)')}" for n, o in zip(items, occs)]
        cur = next((k for k, o in enumerate(occs) if obj is not None and o["chapter"] == getattr(obj, "chapter", None)
                    and o["path"] == getattr(obj, "path", None)), 0)
        item, ok = QtWidgets.QInputDialog.getItem(
            self, t("Kapitel wählen", "Choose chapter"),
            t("Diese Stellung kommt mehrfach vor. Zu welchem Kapitel gehört der Vorschlag?",
              "This position occurs several times. Which chapter is the proposal for?"), items, cur, False)
        return occs[items.index(item)] if ok and item in items else None

    def _choose_chapter(self, chapter: str, cands: list):
        """Mehrdeutig: ausdrückliche Auswahl (Abbrechen = kein Vorschlag). Nie automatisch das erste."""
        items = [t(f"{p.name} · Kapitel {i + 1}: {chapter}", f"{p.name} · chapter {i + 1}: {chapter}")
                 for p, i, _f in cands]
        item, ok = QtWidgets.QInputDialog.getItem(
            self, t("Kapitel wählen", "Choose chapter"),
            t("Die Stellung passt zu mehreren Kapiteln. Für welches gilt der Vorschlag?",
              "The position matches several chapters. Which one is the proposal for?"), items, 0, False)
        return cands[items.index(item)] if ok and item in items else None

    def _source_and_chapter(self, chapter: str, history: list):
        """(Pfad, Dateiname, Kapitelindex, Fingerabdruck). Genau ein Treffer -> dieser; mehrere ->
        ausdrückliche Auswahl; keiner oder Auswahl abgebrochen -> ChangeError (kein Vorschlag)."""
        cands = self._chapter_candidates(chapter, history)
        if not cands:
            raise rc.ChangeError(t(f"Kapitel »{chapter}« mit dieser Zugfolge in keiner Quelldatei eindeutig gefunden "
                                   "(Quelldatei verändert oder Bericht ohne gespeicherte PGN-Quelle?)",
                                   f"Chapter “{chapter}” with this move sequence not found in any source file "
                                   "(source changed, or report without stored PGN source?)"))
        pick = cands[0] if len(cands) == 1 else self._choose_chapter(chapter, cands)
        if pick is None:
            raise rc.ChangeError(t("Kapitel nicht eindeutig — keine Auswahl getroffen, kein Vorschlag angelegt.",
                                   "Chapter ambiguous — nothing chosen, no proposal created."))
        p, i, fp = pick
        return p, p.name, i, fp

    def propose_change(self, kind: str, params: dict, reason: str = "") -> dict | None:
        """Vorschlag zur gewählten Stellung anlegen (ändert NICHTS am Repertoire)."""
        obj, key = self._selected_key()
        if not key:
            return None
        pos = next(p for p in self.report.positions if p["position_key"] == key)
        occs = []
        for o in pos["occurrences"]:                      # verschiedene Fundstellen (Kapitel + Zugfolge)
            if not any(o["chapter"] == x["chapter"] and o["path"] == x["path"] for x in occs):
                occs.append(o)
        if len(occs) == 1:
            occ = occs[0]
        else:                                             # Zugumstellung: ausdrücklich wählen lassen
            occ = self._choose_occurrence(occs, obj)
            if occ is None:
                raise rc.ChangeError(t("Stellung kommt mehrfach vor — keine Fundstelle gewählt, kein Vorschlag angelegt.",
                                       "Position occurs several times — no occurrence chosen, no proposal created."))
        _path, fname, idx, fp = self._source_and_chapter(occ["chapter"], occ["history_uci"])
        p = rc.new_proposal(kind, fname, idx, occ["chapter"], occ["history_uci"], params, reason, key, fp)
        self.rev_state.proposals.append(p)
        if self.rev_state.status(key) in ("offen", "in_untersuchung", "nachanalyse"):
            self.rev_state.set_status(key, "aenderung_vorgeschlagen", reason)
        self.save_rev_state()
        self.show_result(obj)
        self.fill_table()
        return p

    def propose_change_dialog(self) -> None:
        obj, key = self._selected_key()
        if not key:
            return
        board = chess.Board(obj.fen)
        dlg = QtWidgets.QDialog(self)
        dlg.setWindowTitle(t("Änderung vorschlagen", "Propose change"))
        form = QtWidgets.QFormLayout(dlg)
        form.addRow(QtWidgets.QLabel(t("Ein Vorschlag ändert nichts. Erst nach Bestätigung entsteht daraus eine "
                                       "NEUE Repertoirefassung (neue Datei).",
                                       "A proposal changes nothing. Only after confirmation is a NEW repertoire "
                                       "version created (new file).")))
        kind = ui_style.Combo()
        options = ["add_comment"]
        if isinstance(obj, th.OwnMoveResult):
            options = ["replace_move", "merge_redundant", "reorder", "add_comment"]
        elif isinstance(obj, th.OpponentResult):
            options = ["add_opponent_move", "merge_redundant", "reorder", "add_comment"]
        elif isinstance(obj, th.EndpointResult):
            options = ["extend_endpoint", "merge_redundant", "add_comment"]
        for k in options:
            kind.addItem(_lbl(rc.KIND_LABELS, k), k)
        move = QtWidgets.QLineEdit()
        move.setPlaceholderText(t("Zug, z. B. Qxg4", "move, e.g. Qxg4"))
        line = QtWidgets.QLineEdit()
        line.setPlaceholderText(t("Fortsetzung / Zugfolge (SAN), optional", "continuation / sequence (SAN), optional"))
        old_seg = QtWidgets.QLineEdit()
        old_seg.setPlaceholderText(t("nur Zugreihenfolge: bisherige Teilfolge (SAN)", "move order only: current segment (SAN)"))
        keep = QtWidgets.QCheckBox(t("alten Zug als Nebenvariante behalten", "keep old move as sideline"))
        # Achim 2026-12-17: der alte Zug wird nie mehr samt Fortsetzung gelöscht
        keep.setChecked(True)
        keep.setEnabled(False)
        text = QtWidgets.QLineEdit()
        text.setPlaceholderText(t("Kommentar (nur Kommentar-Vorschlag)", "comment (comment proposal only)"))
        why = QtWidgets.QLineEdit()
        for lab, w in ((t("Art", "Kind"), kind), (t("Neuer Zug", "New move"), move), (t("Zugfolge", "Sequence"), line),
                       (t("Bisherige Teilfolge", "Current segment"), old_seg), ("", keep),
                       (t("Kommentar", "Comment"), text), (t("Begründung", "Reason"), why)):
            form.addRow(lab, w)
        bb = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Save | QtWidgets.QDialogButtonBox.Cancel)
        german_buttons(bb)
        form.addRow(bb)

        def san_seq(b, s):
            out, bb_ = [], b.copy()
            for tok in s.split():
                tok = tok.strip().rstrip(".")
                if not tok or tok[0].isdigit():
                    continue
                mv = bb_.parse_san(_english_san(tok))
                out.append(mv.uci())
                bb_.push(mv)
            return out, bb_

        def save():
            k = kind.currentData()
            try:
                if k == "replace_move":
                    nb = board.copy()
                    mv = nb.parse_san(_english_san(move.text().strip()))
                    nb.push(mv)
                    rest, _ = san_seq(nb, line.text())
                    params = {"old_uci": obj.move_uci, "new_uci": mv.uci(), "line_uci": rest, "keep_old": keep.isChecked()}
                elif k == "add_opponent_move":
                    nb = board.copy()
                    mv = nb.parse_san(_english_san(move.text().strip()))
                    nb.push(mv)
                    rest, _ = san_seq(nb, line.text())
                    params = {"move_uci": mv.uci(), "line_uci": rest}
                elif k == "extend_endpoint":
                    seq, _ = san_seq(board, line.text() or move.text())
                    params = {"line_uci": seq}
                elif k == "reorder":
                    o_seq, b1 = san_seq(board, old_seg.text())
                    n_seq, b2 = san_seq(board, line.text())
                    if b1.epd() != b2.epd():
                        raise rc.ChangeError(t("neue Zugfolge führt nicht in dieselbe Stellung",
                                               "new sequence does not reach the same position"))
                    params = {"old_segment_uci": o_seq, "new_segment_uci": n_seq}
                elif k == "merge_redundant":
                    params = {}
                else:
                    if not text.text().strip():
                        raise rc.ChangeError(t("leerer Kommentar", "empty comment"))
                    params = {"text": text.text().strip()}
                self.propose_change(k, params, why.text())
            except (ValueError, rc.ChangeError) as e:
                QtWidgets.QMessageBox.warning(dlg, t("Vorschlag", "Proposal"), str(e))
                return
            dlg.accept()

        bb.accepted.connect(save)
        bb.rejected.connect(dlg.reject)
        self._prop_dialog = (dlg, kind, move, line, old_seg, keep, text, why)
        dlg.open()

    def proposals_dialog(self) -> None:
        dlg = QtWidgets.QDialog(self)
        dlg.setWindowTitle(t("Änderungsvorschläge", "Change proposals"))
        dlg.resize(820, 520)
        lay = QtWidgets.QVBoxLayout(dlg)
        lst = QtWidgets.QListWidget()
        lst.setWordWrap(True)

        def refill():
            lst.clear()
            for p in self.rev_state.proposals:
                from qt_app.i18n import language
                it = QtWidgets.QListWidgetItem(
                    f"[{_lbl(rc.STATUS_LABELS, p['status'])}] {_lbl(rc.KIND_LABELS, p['kind'])} · {p['chapter']} · "
                    f"{rc.describe(p, language() == 'de')}"
                    + (f" — {p['reason']}" if p.get("reason") else ""))
                it.setData(QtCore.Qt.UserRole, p["id"])
                lst.addItem(it)

        refill()
        lay.addWidget(lst, 1)
        out = QtWidgets.QPlainTextEdit()
        out.setReadOnly(True)
        lay.addWidget(out, 1)
        row = QtWidgets.QHBoxLayout()
        conf = QtWidgets.QPushButton(t("Bestätigen", "Confirm"))
        rej = QtWidgets.QPushButton(t("Ablehnen", "Reject"))
        build = QtWidgets.QPushButton(t("Neue Repertoirefassung erzeugen …", "Create new repertoire version …"))
        close = QtWidgets.QPushButton(t("Schließen", "Close"))
        for b in (conf, rej, build):
            row.addWidget(b)
        row.addStretch(1)
        row.addWidget(close)
        lay.addLayout(row)

        def decide(status):
            it = lst.currentItem()
            if it is None:
                return
            p = next(x for x in self.rev_state.proposals if x["id"] == it.data(QtCore.Qt.UserRole))
            reason, ok = QtWidgets.QInputDialog.getText(dlg, t("Begründung", "Reason"), t("Begründung (optional):",
                                                                                         "Reason (optional):"))
            if not ok:
                return
            rc.decide(p, status, reason)
            if status == rc.CONFIRMED and p.get("finding_id"):
                self.rev_state.set_status(p["finding_id"], "aenderung_bestaetigt", reason)
            self.save_rev_state()
            refill()

        conf.clicked.connect(lambda: decide(rc.CONFIRMED))
        rej.clicked.connect(lambda: decide(rc.REJECTED))
        build.clicked.connect(lambda: out.setPlainText(self.build_new_version() or ""))
        close.clicked.connect(dlg.accept)
        self._props_dialog = (dlg, lst, out, conf, rej, build)
        dlg.open()

    def _confirm_changed_chapter(self, p: dict, err: dict) -> bool:
        """Rückfrage: Zielkapitel seit dem Vorschlag inhaltlich verändert. Standard = Nein (blockiert)."""
        box = QtWidgets.QMessageBox(self)
        box.setIcon(QtWidgets.QMessageBox.Icon.Warning)
        box.setWindowTitle(t("Kapitel verändert", "Chapter changed"))
        box.setText(t(f"Das Kapitel »{err['chapter']}« (jetzt Nr. {err['chapter_index'] + 1}) wurde seit dem "
                      "Vorschlag in der PGN-Datei inhaltlich verändert.\n\n"
                      f"Vorschlag: {rc.describe(p)}\n\n"
                      "Soll der Vorschlag auf die VERÄNDERTE Fassung dieses Kapitels angewendet werden?",
                      f"The chapter “{err['chapter']}” (now no. {err['chapter_index'] + 1}) has changed in the PGN "
                      "file since the proposal was made.\n\nApply the proposal to the CHANGED chapter?"))
        yes = box.addButton(t("Ja, auf verändertes Kapitel anwenden", "Yes, apply to changed chapter"),
                            QtWidgets.QMessageBox.ButtonRole.AcceptRole)
        no = box.addButton(t("Nein, blockiert lassen", "No, keep blocked"), QtWidgets.QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(no)
        box.exec()
        return box.clickedButton() is yes

    def _source_dirs(self) -> list:
        """Geladene Quell-ORDNER: dort darf keine neue Fassung landen (würde doppelt geübt)."""
        win = getattr(self, "win", None)
        store = getattr(win, "settings_store", None)
        srcs = list(getattr(getattr(store, "settings", None), "pgn_sources", ()) or ())
        return [s for s in srcs if Path(s).is_dir()]

    def build_new_version(self, out_dir: str | None = None) -> str | None:
        """Bestätigte Vorschläge je Quelldatei auf eine KOPIE anwenden; neue Datei + Unterschied."""
        confirmed = [p for p in self.rev_state.proposals if p["status"] == rc.CONFIRMED]
        if not confirmed:
            return t("Keine bestätigten Vorschläge.", "No confirmed proposals.")
        if out_dir is None:
            out_dir = QtWidgets.QFileDialog.getExistingDirectory(
                self, t("Ordner für die neue Repertoirefassung", "Folder for the new repertoire version"))
            if not out_dir:
                return None
        texts = []
        color = self.report.color if self.report else None
        for fname in sorted({p["file"] for p in confirmed}):
            src = next((Path(e["path"]) for e in (self.report.sources if self.report else [])
                        if e.get("file") == fname and Path(e.get("path", "")).is_file()), None)
            if src is None:
                texts.append(t(f"✗ {fname}: Quelldatei nicht gefunden", f"✗ {fname}: source file not found"))
                continue
            try:
                res = rc.write_revised_version(src, confirmed, out_dir, color, forbidden_dirs=self._source_dirs())
            except rc.ChangeError as e:
                texts.append(f"✗ {fname}: {e}")
                continue
            pending = [e for e in res.get("errors", []) if e.get("needs_reconfirmation")]
            if pending and not res["ok"]:
                # Zielkapitel inhaltlich verändert: jede Zuordnung einzeln ausdrücklich bestätigen lassen
                asked = False
                for e in pending:
                    p = next((q for q in self.rev_state.proposals if q["id"] == e["id"]), None)
                    if p is not None and self._confirm_changed_chapter(p, e):
                        rc.reconfirm_chapter(p, e["chapter_sha256"], e["chapter"])
                        asked = True
                if asked:
                    self.save_rev_state()
                    confirmed = [p for p in self.rev_state.proposals if p["status"] == rc.CONFIRMED]
                    res = rc.write_revised_version(src, confirmed, out_dir, color,
                                                   forbidden_dirs=self._source_dirs())
            md = rc.diff_markdown(res)
            if res["ok"]:
                self.rev_state.record_validation(rv.VAL_NEW_VERSION, ok=True, file=fname, output=res["output"],
                                                 proposal_ids=list(res["applied"]),
                                                 unintended_losses=len(res["unintended_losses"]),
                                                 coverage_losses=len(res.get("coverage_losses", [])))
                self.save_rev_state()
                from opening_trainer.theory_export import unique_path
                diff_path = unique_path(Path(res["output"]).with_suffix(".unterschied.md"))
                diff_path.write_text(md, encoding="utf-8")
                texts.append(t(f"✓ Neue Fassung: {res['output']}\n  Unterschied: {diff_path}\n  Original unverändert: "
                               f"{'ja' if res['source_unchanged'] else 'NEIN'}",
                               f"✓ New version: {res['output']}\n  Difference: {diff_path}\n  Original unchanged: "
                               f"{'yes' if res['source_unchanged'] else 'NO'}"))
            else:
                texts.append(t(f"✗ {fname}: keine neue Fassung — Prüfung fehlgeschlagen", f"✗ {fname}: no new version — check failed"))
            texts.append(md)
        return "\n".join(texts)

    def compare_versions_dialog(self, old_path: str | None = None, new_path: str | None = None) -> dict | None:
        from opening_trainer import revision_compare as rcmp
        from opening_trainer import theory_export as tx
        if old_path is None:
            old_path, _ = QtWidgets.QFileDialog.getOpenFileName(self, t("Bericht der URSPRÜNGLICHEN Fassung",
                                                                        "Report of the ORIGINAL version"), "", "JSON (*.json)")
            if not old_path:
                return None
        if new_path is None:
            new_path, _ = QtWidgets.QFileDialog.getOpenFileName(self, t("Bericht der REVIDIERTEN Fassung",
                                                                        "Report of the REVISED version"), "", "JSON (*.json)")
            if not new_path:
                return None
        try:
            old, new = tx.load_report(old_path), tx.load_report(new_path)
        except (OSError, ValueError) as e:
            QtWidgets.QMessageBox.warning(self, t("Fassungen vergleichen", "Compare versions"), str(e))
            return None
        c = rcmp.compare_versions(old, new, self.rev_state)
        self.rev_state.record_validation(
            rv.VAL_COMPARISON, old_analysis=old.analysis_id, new_analysis=new.analysis_id,
            fully_examined=c["fully_examined"], reasons=list(c["examination_reasons"]),
            open_keys=[x["position_key"] for x in c["findings_open"]],
            new_critical_keys=[x["position_key"] for x in c["new_critical_positions"]])
        self.save_rev_state()
        lines = [c["verdict"], "",
                 t(f"Hinzugefügte Varianten: {len(c['added_variations'])}", f"Added variations: {len(c['added_variations'])}")]
        lines += [f"  + {x}" for x in c["added_variations"][:30]]
        lines.append(t(f"Entfernte Varianten: {len(c['removed_variations'])}", f"Removed variations: {len(c['removed_variations'])}"))
        lines += [f"  − {x}" for x in c["removed_variations"][:30]]
        lines.append(t(f"Geänderte Repertoirezüge: {len(c['changed_repertoire_moves'])}",
                       f"Changed repertoire moves: {len(c['changed_repertoire_moves'])}"))
        lines.append(t(f"Befunde behoben: {len(c['findings_resolved'])} · weiter offen: {len(c['findings_open'])} · "
                       f"neue kritische Stellungen: {len(c['new_critical_positions'])}",
                       f"Findings resolved: {len(c['findings_resolved'])} · still open: {len(c['findings_open'])} · "
                       f"new critical positions: {len(c['new_critical_positions'])}"))
        lines.append(t(f"Abdeckung vorher: {c['coverage_before']}", f"Coverage before: {c['coverage_before']}"))
        lines.append(t(f"Abdeckung nachher: {c['coverage_after']}", f"Coverage after: {c['coverage_after']}"))
        lines += ["", c["note"]]
        QtWidgets.QMessageBox.information(self, t("Fassungen vergleichen", "Compare versions"), "\n".join(lines))
        return c

    # ---------- Datenbank: Zeiträume / Nachabfrage ----------
    def compare_periods_dialog(self, boundaries: list | None = None, client=None, sleep=None) -> None:
        obj, key = self._selected_key()
        if not key or self._thread is not None:
            return
        if boundaries is None:
            text, ok = QtWidgets.QInputDialog.getText(
                self, t("Zeiträume vergleichen", "Compare periods"),
                t("Jahresgrenzen (getrennte Zeiträume), z. B. 2000, 2010, 2020:",
                  "Year boundaries (disjoint periods), e.g. 2000, 2010, 2020:"), text="2000, 2010, 2020")
            if not ok:
                return
            try:
                boundaries = [int(x) for x in text.replace(";", ",").split(",") if x.strip()]
            except ValueError:
                return
        profiles = tdb.period_profiles(boundaries, self.db_settings)
        report, settings = self.report, self.db_settings
        client = client or self.db_client()
        kw = {"sleep": sleep} if sleep else {}

        def job(should_cancel, progress):
            runs = []
            for i, p in enumerate(profiles, 1):
                if should_cancel():
                    break
                runs.append(tdb.DbRunner(report, client, p, settings, keys=[key], purpose="period_comparison",
                                         should_cancel=should_cancel, **kw).run())
                progress(i, len(profiles))
            return runs

        self._run_in_thread(job, self._on_runs_done, self._on_db_failed,
                            t(f"Zeiträume werden abgefragt ({len(profiles)} Abfragen) …",
                              f"Querying periods ({len(profiles)} queries) …"))

    def requery_selected(self, client=None, sleep=None) -> None:
        obj, key = self._selected_key()
        db = getattr(self.report, "database", None)
        if not key or db is None or self._thread is not None:
            return
        base = odb.DbProfile(db.profile["key"], db.profile["source"], db.profile.get("since"), db.profile.get("until"),
                             db.profile.get("moves", 30), db.profile.get("top_games", 5),
                             tuple(db.profile.get("speeds", [])), tuple(db.profile.get("ratings", [])))
        prof = tdb.requery_profile(base, 100)
        report, settings = self.report, self.db_settings
        client = client or self.db_client()
        kw = {"sleep": sleep} if sleep else {}

        def job(should_cancel, progress):
            return [tdb.DbRunner(report, client, prof, settings, keys=[key], purpose="requery_limit",
                                 should_cancel=should_cancel, **kw).run()]

        self._run_in_thread(job, self._on_runs_done, self._on_db_failed,
                            t("Erneute Abfrage mit bis zu 100 Fortsetzungen …", "Re-query with up to 100 continuations …"))

    def _on_runs_done(self, runs) -> None:
        self._teardown()
        self.report.db_runs.extend(runs)                 # frühere Ergebnisse bleiben erhalten
        self.status.setText(self._db_status_before + "\n" + t(
            f"{len(runs)} weitere(r) Datenbanklauf/-läufe gespeichert (nichts überschrieben).",
            f"{len(runs)} additional database run(s) stored (nothing overwritten)."))
        if getattr(self, "shown_obj", None) is not None:
            self.show_result(self.shown_obj)


def _games_pct(x: dict) -> str:
    f = x["frequency"]
    return f"{x['games']} ({'—' if f is None else round(100 * f)} %)"


def _english_san(tok: str) -> str:
    """Deutsche Figurenbuchstaben (S, L, T, D) in englische SAN umsetzen."""
    if not tok:
        return tok
    m = {"S": "N", "L": "B", "T": "R", "D": "Q"}
    return (m.get(tok[0], tok[0]) + tok[1:]).replace("=D", "=Q").replace("=T", "=R").replace("=L", "=B").replace("=S", "=N")


def _san_path(p: dict) -> str:
    b = chess.Board()
    out = []
    try:
        for u in p["path_uci"]:
            mv = chess.Move.from_uci(u)
            out.append(b.san(mv))
            b.push(mv)
    except (ValueError, AssertionError):
        return " ".join(p["path_uci"])
    return " ".join(out) or "(Start)"
