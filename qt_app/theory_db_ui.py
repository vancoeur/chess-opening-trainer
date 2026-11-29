"""Datenbankteil der Theorieanalyse-Seite (Auftrag 5): Lichess-Meisterpraxis je
Stellung, Abfrage im Hintergrund, Detailanzeige, Referenzpartien mit PGN-Abruf,
ergänzende Stockfish-Analyse datenbankrelevanter Züge. Fachlogik:
``opening_trainer/opening_db.py`` und ``opening_trainer/theory_db.py``."""
from __future__ import annotations

from pathlib import Path

import chess
from PySide6 import QtCore, QtWidgets

from opening_trainer import opening_db as odb
from opening_trainer import theory as th
from opening_trainer import theory_db as tdb
from qt_app.i18n import t

VIEW_DB = "db"
_STATUS = {odb.ST_OK: ("ok", "ok"), odb.ST_EMPTY: ("keine Partien", "no games"),
           odb.ST_FAILED: ("FEHLGESCHLAGEN", "FAILED"), odb.ST_NOT_QUERIED: ("nicht abgefragt", "not queried")}
_DB_STATE = {tdb.DB_STATE_DONE: ("✓ vollständig", "✓ complete"),
             tdb.DB_STATE_PARTIAL: ("⚠ unvollständig (einzelne Abfragen fehlgeschlagen)",
                                    "⚠ incomplete (some queries failed)"),
             tdb.DB_STATE_CANCELLED: ("⏹ abgebrochen", "⏹ cancelled"),
             tdb.DB_STATE_STOPPED: ("⛔ gestoppt (Rate Limit/Zugriff)", "⛔ stopped (rate limit/access)")}
_CLASS = {tdb.MISS_BOTH: ("häufig + Engine-kritisch", "frequent + engine-critical"),
          tdb.MISS_ENGINE: ("Engine-kritisch", "engine-critical"), tdb.MISS_FREQUENT: ("häufig", "frequent"),
          tdb.MISS_RARE: ("selten", "rare"), tdb.MISS_THIN: ("zu wenige Partien", "too few games")}
_CLASS_RANK = {tdb.MISS_BOTH: 3, tdb.MISS_ENGINE: 2, tdb.MISS_FREQUENT: 1, tdb.MISS_THIN: 0, tdb.MISS_RARE: 0}


def _pct(x) -> str:
    return "—" if x is None else f"{100 * x:.0f} %"


def _n(x) -> str:
    return "—" if x is None else f"{x:,}".replace(",", ".")


def _ev(e) -> str:
    from qt_app.theory_page import eval_text
    return eval_text(e)


class CallWorker(QtCore.QObject):
    """Führt ``fn(should_cancel)`` im Hintergrund-Thread aus."""
    finished = QtCore.Signal(object)
    failed = QtCore.Signal(str)
    progress = QtCore.Signal(int, int)

    def __init__(self, fn) -> None:
        super().__init__()
        self._fn = fn
        self._cancel = False

    def cancel(self) -> None:
        self._cancel = True

    @QtCore.Slot()
    def run(self) -> None:
        try:
            res = self._fn(lambda: self._cancel, self.progress.emit)
        except Exception as exc:  # noqa: BLE001
            self.failed.emit(f"{type(exc).__name__}: {exc}")
            return
        self.finished.emit(res)


class DbPanelMixin:
    """Wird in ``TheoryPage`` eingemischt."""

    # ---------- Aufbau ----------
    def _build_db_bar(self, outer) -> None:
        self.db_settings = odb.DbSettings.load(self.db_settings_path())
        row = QtWidgets.QHBoxLayout()
        row.addWidget(QtWidgets.QLabel(t("Datenbank:", "Database:")))
        self.db_profile = QtWidgets.QComboBox()
        row.addWidget(self.db_profile, 1)
        self.db_refresh = QtWidgets.QComboBox()
        self.db_refresh.addItem(t("Cache nutzen", "use cache"), "none")
        self.db_refresh.addItem(t("veraltete neu laden", "reload stale"), "stale")
        self.db_refresh.addItem(t("alles neu laden", "reload all"), "all")
        row.addWidget(self.db_refresh)
        self.db_btn = QtWidgets.QPushButton(t("Meisterpraxis abfragen", "Query master practice"))
        self.db_btn.clicked.connect(self.start_db)
        self.db_supp_btn = QtWidgets.QPushButton(t("Stockfish: Datenbankzüge nachanalysieren",
                                                   "Stockfish: analyse database moves"))
        self.db_supp_btn.clicked.connect(self.start_supplemental)
        self.db_games_btn = QtWidgets.QPushButton(t("Referenzpartien …", "Reference games …"))
        self.db_games_btn.clicked.connect(self.show_reference_games)
        self.db_set_btn = QtWidgets.QPushButton(t("Datenbank-Einstellungen …", "Database settings …"))
        self.db_set_btn.clicked.connect(self.edit_db_settings)
        token = QtWidgets.QPushButton(t("🔑 Lichess-Token", "🔑 Lichess token"))
        token.clicked.connect(self.win._edit_lichess_token)
        self.db_btn.setObjectName("more")
        row.addWidget(self.db_btn)
        outer.addLayout(row)
        row2 = QtWidgets.QHBoxLayout()                  # zweite Zeile: hält die Seite schmal
        for b in (self.db_supp_btn, self.db_games_btn, self.db_set_btn, token):
            b.setObjectName("more")
            row2.addWidget(b)
        row2.addStretch(1)
        outer.addLayout(row2)
        self._fill_db_profiles()

    def _fill_db_profiles(self) -> None:
        cur = self.db_profile.currentData() if self.db_profile.count() else "historisch"
        self.db_profile.clear()
        profs = self.db_settings.profiles()
        for key in odb.PROFILE_ORDER:
            de, en = odb.PROFILE_LABELS[key]
            self.db_profile.addItem(t(de, en).format(since=profs[key].since or ""), key)
        self.db_profile.setCurrentIndex(max(0, self.db_profile.findData(cur)))

    def db_settings_path(self) -> Path:
        return Path(self.win.analysis_cache_path).parent / "opening_db_settings.json"

    def db_cache_path(self) -> Path:
        return Path(self.win.analysis_cache_path).parent / "opening_db_cache.json"

    def _db_actions(self, idle: bool) -> None:
        if not hasattr(self, "db_btn"):
            return
        have = self.report is not None
        db = getattr(self.report, "database", None) if have else None
        self.db_btn.setEnabled(idle and have)
        self.db_supp_btn.setEnabled(idle and db is not None)
        obj = getattr(self, "shown_obj", None)
        games = bool(db and obj is not None and db.results.get(getattr(obj, "position_key", "")) is not None
                     and db.results[obj.position_key].top_games)
        self.db_games_btn.setEnabled(idle and games)
        self.db_set_btn.setEnabled(idle)

    # ---------- Lauf ----------
    def _run_in_thread(self, fn, on_done, on_fail, text) -> None:
        self._thread = QtCore.QThread(self)
        self._worker = CallWorker(fn)
        self._worker.moveToThread(self._thread)
        self._thread.started.connect(self._worker.run)
        self._worker.finished.connect(on_done)
        self._worker.failed.connect(on_fail)
        self._worker.progress.connect(lambda i, n: self.status.setText(f"{text} {i}/{n}"))
        self.start_btn.setEnabled(False)
        self.cancel_btn.setVisible(True)
        self._db_status_before = self.status.text()
        self.status.setText(text)
        self._update_actions()
        self._thread.start()

    def db_client(self):
        return odb.ExplorerClient(getattr(self.win, "_lichess_token", "") or "")

    def start_db(self, client=None, sleep=None) -> None:
        if self.report is None or self._thread is not None:
            return
        if not getattr(self.win, "_lichess_token", "") and client is None:
            QtWidgets.QMessageBox.information(self, t("Lichess-Token", "Lichess token"), t(
                "Die Lichess-Datenbank verlangt einen (kostenlosen) Token. Bitte über »🔑 Lichess-Token« eintragen.",
                "The Lichess database requires a (free) token. Please enter it via »🔑 Lichess token«."))
            return
        profile = self.db_settings.profiles()[self.db_profile.currentData()]
        report, settings, refresh = self.report, self.db_settings, self.db_refresh.currentData()
        cache_path = self.db_cache_path()
        client = client or self.db_client()
        kw = {"sleep": sleep} if sleep else {}

        def job(should_cancel, progress):
            cache = odb.DbCache.load(cache_path)
            runner = tdb.DbRunner(report, client, profile, settings, cache=cache, refresh=refresh,
                                  should_cancel=should_cancel, on_progress=lambda i, n, k: progress(i, n),
                                  on_save=lambda: cache.save(cache_path), **kw)
            return runner.run()

        self._run_in_thread(job, self._on_db_done, self._on_db_failed,
                            t("Meisterpraxis wird abgefragt (eine Anfrage nach der anderen) …",
                              "Querying master practice (one request at a time) …"))

    def _on_db_done(self, db) -> None:
        self._teardown()
        if self.report.database is not None:   # früherer Lauf bleibt erhalten (Auftrag 6, Abschnitt 4)
            self.report.db_runs.append(self.report.database)
        self.report.database = db              # Engine-Ergebnisse bleiben unverändert
        self.status.setText(self._db_status_before + "\n" + self.db_summary())
        self.view.setCurrentIndex(self.view.findData(VIEW_DB))
        self.fill_table()

    def _on_db_failed(self, msg: str) -> None:
        self._teardown()
        self.status.setText(self._db_status_before + "\n" + t("Datenbankabfrage fehlgeschlagen: ",
                                                              "Database query failed: ") + msg)

    def db_summary(self) -> str:
        db = getattr(self.report, "database", None)
        if db is None:
            return ""
        c = db.counts()
        de, en = _DB_STATE.get(db.state, (db.state, db.state))
        p = db.profile
        return t(f"Datenbank ({'Meister' if db.source == 'masters' else 'Lichess-Spieler'}, "
                 f"{p.get('since') or 'gesamt'}–{p.get('until') or 'heute'}): {de} · {c['planned']} Stellungen · "
                 f"{c['ok']} mit Partien · {c['empty']} ohne Partien · {c['failed']} fehlgeschlagen · "
                 f"{c['not_queried']} nicht abgefragt · {c['from_cache']} aus dem Cache · {c['stale']} veraltet"
                 + (f" · {db.message}" if db.message else ""),
                 f"Database ({'masters' if db.source == 'masters' else 'Lichess players'}, "
                 f"{p.get('since') or 'all'}–{p.get('until') or 'today'}): {en} · {c['planned']} positions · "
                 f"{c['ok']} with games · {c['empty']} without games · {c['failed']} failed · "
                 f"{c['not_queried']} not queried · {c['from_cache']} from cache · {c['stale']} stale"
                 + (f" · {db.message}" if db.message else ""))

    def start_supplemental(self, engine_factory=None) -> None:
        db = getattr(self.report, "database", None)
        if db is None or self._thread is not None:
            return
        profile = self.win.engine_settings.profile(self.profile.currentData())
        report = self.report
        obj = getattr(self, "shown_obj", None)
        keys = [obj.position_key] if obj is not None and getattr(obj, "position_key", "") in db.results else None

        def job(should_cancel, progress):
            import chess.engine
            from qt_app.engine import find_stockfish
            sf = find_stockfish()
            if sf is None:
                raise RuntimeError(t("Stockfish nicht gefunden", "Stockfish not found"))
            eng = engine_factory() if engine_factory else chess.engine.SimpleEngine.popen_uci(str(sf))
            try:
                return tdb.supplemental_analysis(eng, report, db, profile, str(sf), keys=keys,
                                                 should_stop=should_cancel)
            finally:
                try:
                    eng.quit()
                except Exception:  # noqa: BLE001
                    pass

        what = t("gewählte Stellung", "selected position") if keys else t("alle Stellungen", "all positions")
        self._run_in_thread(job, self._on_supp_done, self._on_db_failed,
                            t(f"Stockfish bewertet Datenbankzüge außerhalb der MultiPV-Kandidaten ({what}, root_moves) …",
                              f"Stockfish evaluates database moves outside the MultiPV candidates ({what}, root_moves) …"))

    def _on_supp_done(self, new) -> None:
        self._teardown()
        self.status.setText(self._db_status_before + "\n" + t(
            f"Ergänzende Datenbankanalyse: {len(new)} Züge bewertet (getrennt von der Theorieanalyse gespeichert).",
            f"Supplemental database analysis: {len(new)} moves evaluated (kept separate from the theory analysis)."))
        if getattr(self, "shown_obj", None) is not None:
            self.show_result(self.shown_obj)
        self.fill_table()

    # ---------- Tabelle ----------
    def _db_obj_for(self, key: str):
        for coll in (self.report.own, self.report.opponent, self.report.endpoints):
            for r in coll:
                if r.position_key == key:
                    return r
        return None

    def db_rows(self):
        heads = [t("Befund", "Finding"), t("Abfrage", "Query"), t("Kapitel", "Chapter"),
                 t("Variantenpfad", "Variation path"), t("am Zug", "to move"), t("Repertoirezug", "Repertoire move"),
                 t("Partien", "Games"), t("häufigste Fortsetzung", "most played"),
                 t("Repertoirezug: Anteil", "repertoire move: share"),
                 t("Repertoirezug: Erfolg", "repertoire move: score"),
                 t("fehlende Kandidaten", "missing candidates"), t("Abruf", "fetched")]
        rows = []
        db = getattr(self.report, "database", None)
        if db is None:
            return heads, rows
        for key, r in db.results.items():
            obj = self._db_obj_for(key)
            if obj is None:
                continue
            status = t(*_STATUS.get(r.status, (r.status, r.status)))
            if r.status in (odb.ST_OK, odb.ST_EMPTY) and r.is_stale(self.db_settings.stale_days):
                status += t(" · veraltet", " · stale")
            if r.error:
                status += f" ({r.error.kind})"
            rep_san = share = score = "—"
            rank = 0
            missing_txt = "—"
            own_rows = [x for x in self.report.own if x.position_key == key]
            if own_rows:
                rep_san = ", ".join(dict.fromkeys(x.move_san for x in own_rows))
                c = tdb.own_comparison(self.report, db, own_rows[0])
                if c and c.get("repertoire"):
                    share, score = _pct(c["repertoire"]["frequency"]), _pct(c["repertoire"]["score_mover"])
                elif c and r.status == odb.ST_OK:
                    share = t("nicht in der Liste", "not in list")
                if c and "practice_and_engine_disagree" in c.get("flags", []):
                    rank = 1
            opp = next((x for x in self.report.opponent if x.position_key == key), None)
            if opp is not None:
                om = tdb.opponent_missing(self.report, db, opp)
                if om and om["missing"]:
                    counts = {}
                    for m in om["missing"]:
                        counts[m["classification"]] = counts.get(m["classification"], 0) + 1
                        rank = max(rank, _CLASS_RANK[m["classification"]])
                    missing_txt = ", ".join(f"{n}× {t(*_CLASS[k])}" for k, n in counts.items())
            most = max(r.moves, key=lambda m: m.total, default=None)
            side = chess.Board(r.params.get("fen")).turn
            mover = t("eigener Zug", "own move") if side == self.report.color else t("Gegner", "opponent")
            prio = {3: "dringend", 2: "hoch", 1: "untersuchen", 0: "keine"}[rank]
            from qt_app.theory_page import prio_text
            rows.append(([(prio_text(prio), rank), (status, status), (obj.chapter, obj.chapter),
                          (obj.path or t("(Start)", "(start)"), obj.path), (mover, mover), (rep_san, rep_san),
                          (_n(r.total) if r.status in (odb.ST_OK, odb.ST_EMPTY) else "—", r.total),
                          (f"{most.san} ({_pct(odb.frequency(most.total, r.total))})" if most else "—",
                           most.total if most else 0),
                          (share, share), (score, score), (missing_txt, missing_txt),
                          ((r.fetched_at or "—")[:16].replace("T", " "), r.fetched_at or "")],
                         obj, rank, rank, obj.fen))
        return heads, rows

    # ---------- Detail ----------
    def db_detail_lines(self, obj) -> list[str]:
        db = getattr(self.report, "database", None) if self.report else None
        key = getattr(obj, "position_key", "")
        if db is None or key not in db.results:
            return []
        r = db.results[key]
        src = t("Lichess-Meisterdatenbank", "Lichess masters database") if r.source == odb.SOURCE_MASTERS \
            else t("Lichess-Spielerdatenbank (getrennte Quelle)", "Lichess player database (separate source)")
        p = r.params
        period = f"{p.get('since') or t('gesamt', 'all')} – {p.get('until') or t('heute', 'today')}"
        when = (r.fetched_at or "—")[:16].replace("T", " ")
        flags = []
        if r.from_cache:
            flags.append(t("aus dem Cache", "from cache"))
        if r.status in (odb.ST_OK, odb.ST_EMPTY) and r.is_stale(self.db_settings.stale_days):
            flags.append(t("VERALTET", "STALE"))
        lines = ["", t(f"— Datenbank: {src} · Zeitraum {period} · Abruf {when}", f"— Database: {src} · period "
                       f"{period} · fetched {when}") + (f" ({', '.join(flags)})" if flags else "")]
        if r.status == odb.ST_FAILED:
            lines.append(t(f"Abfrage fehlgeschlagen: {r.error.message if r.error else '?'} — "
                           "keine Aussage über die Meisterpraxis.",
                           f"Query failed: {r.error.message if r.error else '?'} — no statement about master practice."))
            return lines
        if r.status == odb.ST_NOT_QUERIED:
            lines.append(t("Nicht abgefragt — keine Aussage über die Meisterpraxis.",
                           "Not queried — no statement about master practice."))
            return lines
        if r.status == odb.ST_EMPTY:
            lines.append(t("Abfrage erfolgreich: keine Partien mit dieser Stellung.",
                           "Query succeeded: no games with this position."))
            return lines
        sw, sb = odb.score(r.white, r.draws, r.black, chess.WHITE), odb.score(r.white, r.draws, r.black, chess.BLACK)
        lines.append(t(f"{_n(r.total)} Partien · Weiß gewinnt {_pct(r.white / r.total)} · Remis {_pct(r.draws / r.total)}"
                       f" · Schwarz gewinnt {_pct(r.black / r.total)} · Erfolgsquote Weiß {_pct(sw)} / Schwarz {_pct(sb)}",
                       f"{_n(r.total)} games · White wins {_pct(r.white / r.total)} · draws {_pct(r.draws / r.total)}"
                       f" · Black wins {_pct(r.black / r.total)} · score White {_pct(sw)} / Black {_pct(sb)}"))
        if r.truncated:
            lines.append(t(f"Kandidatenliste begrenzt: {len(r.moves)} Züge angefragt und geliefert — weitere "
                           f"Fortsetzungen können fehlen ({_n(r.moves_total)} von {_n(r.total)} Partien abgedeckt).",
                           f"Candidate list limited: {len(r.moves)} moves requested and returned — further "
                           f"continuations may be missing ({_n(r.moves_total)} of {_n(r.total)} games covered)."))
        elif r.uncovered_games:
            lines.append(t(f"{_n(r.uncovered_games)} von {_n(r.total)} Partien ohne zurückgegebene Fortsetzung "
                           "(Grund gibt die API nicht an).",
                           f"{_n(r.uncovered_games)} of {_n(r.total)} games without a returned continuation "
                           "(the API gives no reason)."))
        mover = chess.Board(p.get("fen")).turn
        rep_moves = {x.move_uci for x in self.report.own if x.position_key == key}
        lines.append(t("Fortsetzungen (Partien · Anteil · Erfolg für die ziehende Seite · Stockfish Weiß-Sicht):",
                       "Continuations (games · share · score for the side to move · Stockfish White's view):"))
        for m in r.moves:
            ev, basis = tdb.engine_eval_for(self.report, db, key, m.uci)
            star = "  ★ " + t("Repertoire", "repertoire") if m.uci in rep_moves else ""
            small = t(" (kleine Stichprobe)", " (small sample)") if m.total < self.db_settings.min_games else ""
            lines.append(f"  {m.san}: {_n(m.total)} · {_pct(odb.frequency(m.total, r.total))} · "
                         f"{_pct(odb.score(m.white, m.draws, m.black, mover))}{small} · "
                         f"{_ev(ev) if ev is not None else t('keine Bewertung', 'no evaluation')}"
                         f"{f' [{basis}]' if basis else ''}{star}")
        if rep_moves and not any(r.move(u) for u in rep_moves):
            lines.append(t("Repertoirezug nicht in der zurückgegebenen Liste"
                           + (" (Liste begrenzt)" if r.truncated else " (in der Datenbank nicht gespielt)") + ".",
                           "Repertoire move not in the returned list"
                           + (" (list limited)" if r.truncated else " (not played in the database)") + "."))
        opp = next((x for x in self.report.opponent if x.position_key == key), None)
        if opp is not None:
            om = tdb.opponent_missing(self.report, db, opp)
            if om and om["missing"]:
                lines.append(t("Fehlende gegnerische Fortsetzungen (Untersuchungskandidaten, keine bestätigten Lücken):",
                               "Missing opponent continuations (investigation candidates, not confirmed gaps):"))
                for m in om["missing"]:
                    lines.append(f"  {m['san']}: {t(*_CLASS[m['classification']])} · "
                                 f"{_n(m['games'])} {t('Partien', 'games')} · {_pct(m['frequency'])} · "
                                 f"{_ev(m['engine_eval']) if m['engine_eval'] is not None else t('keine Bewertung', 'no evaluation')}")
        if r.top_games:
            lines.append(t(f"Referenzpartien: {len(r.top_games)} (Knopf »Referenzpartien …«; Turnier und Link liefert "
                           "die API nicht — das Turnier steht nur in der vollständigen PGN).",
                           f"Reference games: {len(r.top_games)} (button »Reference games …«; the API gives no event "
                           "or link — the event is only in the full PGN)."))
        lines.append(t("Hinweis: Häufigkeit und Erfolgsquote zeigen die Praxis, nicht die objektive Zugqualität; "
                       "seltene Züge sind nicht automatisch schlechter (Stichprobe, Auswahl, Spielstärke beachten).",
                       "Note: frequency and score show practice, not objective move quality; rare moves are not "
                       "automatically worse (mind sample size, selection and playing strength)."))
        return lines

    def conflict_lines(self, obj) -> list[str]:
        if not isinstance(obj, th.OwnMoveResult) or self.report is None:
            return []
        refs = [x for x in self.report.reference if x.position_key == obj.position_key]
        out = []
        for c in tdb.analysis_conflicts(obj, refs):
            who = " ⇔ ".join({"original": t("ursprüngliche Analyse", "original analysis"),
                               "control_search": t("Kontrollsuche", "control search")}.get(x, x.replace(
                                   "reference", t("Referenzanalyse", "reference analysis"))) for x in c["between"])
            what = t("Priorität", "priority") if c["kind"] == "priority_mismatch" else t("bester Zug", "best move")
            out.append(t(f"⚠ Widersprüchliche Ergebnisse ({who}): {what} {c['original']} ⇔ {c['other']} "
                         "— beide Ergebnisse bleiben unverändert erhalten.",
                         f"⚠ Conflicting results ({who}): {what} {c['original']} ⇔ {c['other']} "
                         "— both results are kept unchanged."))
        return out

    # ---------- Referenzpartien ----------
    def show_reference_games(self, fetch=None) -> QtWidgets.QDialog | None:
        db = getattr(self.report, "database", None)
        obj = getattr(self, "shown_obj", None)
        if db is None or obj is None or obj.position_key not in db.results:
            return None
        r = db.results[obj.position_key]
        dlg = QtWidgets.QDialog(self)
        dlg.setWindowTitle(t("Referenzpartien", "Reference games"))
        dlg.resize(760, 520)
        lay = QtWidgets.QVBoxLayout(dlg)
        lay.addWidget(QtWidgets.QLabel(t(
            "Angaben genau wie von Lichess geliefert. Turnier und Link zur Originalpartie liefert die API nicht; "
            "die vollständige Partie (mit Turnier) kann für Meisterpartien als PGN geladen werden.",
            "Data exactly as delivered by Lichess. The API gives no event or link to the original game; the full "
            "game (with event) can be loaded as PGN for master games.")))
        lst = QtWidgets.QListWidget()
        for g in r.top_games:
            def pl(p):
                return f"{(p.title + ' ') if p.title else ''}{p.name or t('unbekannt', 'unknown')}" \
                       f" ({p.rating if p.rating is not None else '—'})"
            when = g.month or (str(g.year) if g.year else t("Datum unbekannt", "date unknown"))
            mv = ""
            if g.uci:
                try:
                    mv = chess.Board(r.params["fen"]).san(chess.Move.from_uci(g.uci)) + " · "
                except (ValueError, AssertionError):
                    mv = g.uci + " · "
            it = QtWidgets.QListWidgetItem(f"{mv}{pl(g.white)} – {pl(g.black)} · {g.result} · {when} · ID {g.id}")
            it.setData(QtCore.Qt.UserRole, g)
            lst.addItem(it)
        lay.addWidget(lst)
        pgn_box = QtWidgets.QPlainTextEdit()
        pgn_box.setReadOnly(True)
        lay.addWidget(pgn_box, 1)
        btns = QtWidgets.QHBoxLayout()
        load = QtWidgets.QPushButton(t("Vollständige Partie laden (PGN)", "Load full game (PGN)"))
        save = QtWidgets.QPushButton(t("PGN speichern …", "Save PGN …"))
        save.setEnabled(False)
        close = QtWidgets.QPushButton(t("Schließen", "Close"))
        for b in (load, save):
            btns.addWidget(b)
        btns.addStretch(1)
        btns.addWidget(close)
        lay.addLayout(btns)
        fetch = fetch or (lambda gid: self.db_client().pgn(gid))

        def do_load():
            it = lst.currentItem() or (lst.item(0) if lst.count() else None)
            if it is None:
                return
            g = it.data(QtCore.Qt.UserRole)
            if g.source != odb.SOURCE_MASTERS:
                pgn_box.setPlainText(t("PGN-Abruf ist nur für Meisterpartien dokumentiert.",
                                       "PGN download is only documented for master games."))
                return
            text, err = fetch(g.id)
            if err is not None:
                pgn_box.setPlainText(t("Partie konnte nicht geladen werden: ", "Could not load game: ") + err.message)
                save.setEnabled(False)
                return
            pgn_box.setPlainText(text)
            save.setEnabled(True)

        def do_save():
            from opening_trainer.theory_export import unique_path
            path, _ = QtWidgets.QFileDialog.getSaveFileName(dlg, t("PGN speichern", "Save PGN"),
                                                            str(Path.home() / "Referenzpartie.pgn"), "PGN (*.pgn)",
                                                            options=QtWidgets.QFileDialog.DontConfirmOverwrite)
            if path:
                target = unique_path(path)
                target.write_text(pgn_box.toPlainText(), encoding="utf-8")

        load.clicked.connect(do_load)
        save.clicked.connect(do_save)
        close.clicked.connect(dlg.accept)
        self._games_dialog = (dlg, lst, pgn_box, load, save)
        dlg.open()
        return dlg

    # ---------- Einstellungen ----------
    def edit_db_settings(self) -> None:
        s = self.db_settings
        dlg = QtWidgets.QDialog(self)
        dlg.setWindowTitle(t("Datenbank-Einstellungen", "Database settings"))
        form = QtWidgets.QFormLayout(dlg)
        form.addRow(QtWidgets.QLabel(t(
            "Schwellen sind nur Filter für die Durchsicht — sie blenden Engine-kritische Züge nie aus.",
            "Thresholds are only review filters — they never hide engine-critical moves.")))
        w = {}

        def spin(name, lo, hi, val, suffix=""):
            sp = QtWidgets.QDoubleSpinBox() if isinstance(val, float) else QtWidgets.QSpinBox()
            sp.setRange(lo, hi)
            sp.setValue(val)
            if suffix:
                sp.setSuffix(suffix)
            w[name] = sp
            return sp

        form.addRow(t("Moderne Meisterpraxis ab Jahr", "Modern master practice from year"),
                    spin("modern_since", 1952, 2100, s.modern_since))
        form.addRow(t("Aktuelle Meisterpraxis: letzte Kalenderjahre", "Current master practice: last calendar years"),
                    spin("recent_years", 1, 50, s.recent_years))
        form.addRow(t("Häufigkeit ab", "Frequency from"), spin("freq_threshold_pct", 0.0, 100.0, s.freq_threshold_pct, " %"))
        form.addRow(t("Mindestens Partien", "Minimum games"), spin("min_games", 0, 1_000_000, s.min_games))
        form.addRow(t("Cache gilt als veraltet nach Tagen", "Cache is stale after days"),
                    spin("stale_days", 1, 3650, s.stale_days))
        form.addRow(t("Länge der Kandidatenliste", "Candidate list length"), spin("moves", 1, 100, s.moves))
        form.addRow(t("Referenzpartien je Stellung", "Reference games per position"), spin("top_games", 0, 15, s.top_games))
        rat = QtWidgets.QLineEdit(",".join(str(x) for x in s.practice_ratings))
        spd = QtWidgets.QLineEdit(",".join(s.practice_speeds))
        form.addRow(t("Lichess-Spieler: Wertungsgruppen", "Lichess players: rating groups"), rat)
        form.addRow(t("Lichess-Spieler: Bedenkzeiten", "Lichess players: speeds"), spd)
        bb = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Save | QtWidgets.QDialogButtonBox.Cancel)
        form.addRow(bb)

        def save():
            raw = {k: sp.value() for k, sp in w.items()}
            raw["practice_ratings"] = [x.strip() for x in rat.text().split(",") if x.strip()]
            raw["practice_speeds"] = [x.strip() for x in spd.text().split(",") if x.strip()]
            new, probs = odb.DbSettings.parse(raw)
            if new is None:
                QtWidgets.QMessageBox.warning(dlg, t("Datenbank-Einstellungen", "Database settings"), t(
                    f"Ungültige Werte: {'; '.join(probs)}\n(Wertungsgruppen: {', '.join(map(str, odb.RATINGS))}; "
                    f"Bedenkzeiten: {', '.join(odb.SPEEDS)})",
                    f"Invalid values: {'; '.join(probs)}\n(rating groups: {', '.join(map(str, odb.RATINGS))}; "
                    f"speeds: {', '.join(odb.SPEEDS)})"))
                return
            self.db_settings = new
            try:
                new.save(self.db_settings_path())
            except OSError:
                pass
            self._fill_db_profiles()
            dlg.accept()

        bb.accepted.connect(save)
        bb.rejected.connect(dlg.reject)
        self._db_dialog = (dlg, w, rat, spd)
        dlg.open()
