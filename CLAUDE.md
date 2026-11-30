# OpeningTrainer — Projekt-Anweisungen für Claude

Persönlicher Schach-Eröffnungstrainer (macOS). Achim ist Nutzer/Auftraggeber,
kein Programmierer — er denkt in Schach- und Bedien-Begriffen, nicht in Code.

## Stack
- **Python 3** · **PySide6** (Qt) · **python-chess** · **Stockfish** (im App-Bundle).
- Reine Fachlogik in `opening_trainer/`, Qt-Oberfläche in `qt_app/` (Hauptdatei:
  `qt_app/main_window.py`, eine `QStackedWidget` mit Seiten 0–13).
- Einstiegspunkt: `qt_main.py`.

## Schnell iterieren — NICHT bei jeder Änderung das Bundle bauen
- **Tests (Sekunden, immer zuerst):**
  `QT_QPA_PLATFORM=offscreen python3 -m pytest -q`
  (bei Hängern in der Hintergrund-Shell hilft `-p no:cacheprovider`).
  Aktuell ~423 Tests, müssen grün bleiben.
- **App aus dem Quellcode starten (Sekunden, zum Ausprobieren):**
  `python3 qt_main.py`
- **Bundle bauen + deployen (Minuten — NUR wenn Achim es real testen/„rausgeben"
  will, am Ende eines Schwungs):**
  `./build_app.sh` → `rm -rf "/Applications/Opening Trainer.app" && cp -R "dist/Opening Trainer.app" /Applications/`
  Danach muss Achim die App **⌘Q** + neu öffnen.

## Architektur-Kern (Stand 2026-06)
- **Positionsmodell ist primär** (Chessable-Stil): Repertoire = `RepertoireTree`-Bäume
  (`tree_store`, `repertoire_trees.json`); Training/Statistik/Auswertung/Prüfung laufen
  über Stellungen (EPD-Schlüssel), nicht über lineare Linien.
- **Cutover KOMPLETT (Teil A 2026-06-25, Teil B 2026-06-27):** die alte lineare
  Maschinerie ist ganz weg. `self.lines` ist **eliminiert** — die Eröffnungs-Liste
  (Bibliothek/Seiten-Zuordnung/Meldungen) leitet sich jetzt aus den Bäumen ab via
  `opening_trainer/catalog.py` (`build_catalog`→`CatalogEntry`, ein Eintrag je Auto-Baum)
  über die Methode `_catalog()`. Bäume = einzige Quelle. `_load_lines()` lebt nur noch als
  Einmal-Parser für `run_migration`. **`opening_sides` bleibt** (per-Eröffnung-Seitenspeicher,
  speist die `dominant_side` des Tree-Syncs UND die Bibliotheks-Anzeige via `_side_of_line`).
  Partien-Auswertung nutzte schon die Bäume (`build_san_book`).
- Reine, getestete Helfer in `opening_trainer/tree_session.py`, `position_book.py`,
  `position_training.py`, `opening_id.py` (Eröffnungs-Erkennung), `tree_sync.py`,
  `comments.py` (Kommentar-/Kapitelnamen säubern).
- **Repertoire-Baum-Seite (Index 13) = namens-orientierte Übersicht (Stand v1.4.1):**
  flaches QListWidget ist durch ein **aufklappbares QTreeWidget** ersetzt, gruppiert nach
  **ECO-Eröffnungsnamen**. `tree_session.variation_outline(trees, side, misc_label, strip_family)`
  benennt jedes Kapitel über die ersten ~20 Halbzüge via `opening_id.opening_name_for_grouping`
  (= `identify_opening_name` + Eindeutigkeits-/Transpositions-Check gegen `identify_opening`-Familie).
  ECO hat Vorrang; nur wenn der ECO-Name nicht zur Familie passt (Transposition, z. B. London→„Old
  Benoni") oder nur die nackte Familie liefert → Rückfall auf den **gesäuberten PGN-Kapitelnamen**
  (`comments.clean_chapter_name`). Lehrmaterial (`is_instructional`) in EINE „Lehrmaterial"-Gruppe.
  Namen werden LIVE bei jedem Öffnen neu berechnet (kein Cache).
- **ECO-Datenbank:** `opening_trainer/data/eco_openings.tsv` (3 Spalten: eco⇥name⇥uci, ~3733
  Einträge, eingecheckt + via `.spec`/`build_app.sh` ins Bundle gepackt). Neu erzeugen mit
  `tools/build_eco_data.py` (lädt lichess-org/chess-openings, behält die Namen).
- **Übe-Modi:** Tagessitzung „Heute fällig" (Spaced Repetition, SM-2), **Schwächen-Radar**
  (offene Fehler, Dashboard-Kachel, `WEAK_SESSION_LIMIT`), **Blitz** (60-Sek-Sprint `BLITZ_SECONDS`,
  eigener `_blitz`-Modus, rührt Lernplan/Statistik NICHT an), Einzel-/Variantendrill.
- **Oberfläche/Design (Stand v1.4.1):** EIN Stylesheet via `build_style(UI_THEMES[...])` in
  `main_window.py` — **Hell/Dunkel** (Akzent **Blau (hell)/Grün (dunkel)**, Ansicht→Erscheinungsbild,
  QSettings `ui_theme`), feste **Navigations-Seitenleiste** links (`_build_sidebar`/`_nav_buttons`,
  aktive Seite via `_update_nav_active`, Bereichs-Überschriften in Akzentfarbe) statt „Gehe zu"-Menü;
  Startseite = Dashboard (`_build_home_page`). Schrift durchgängig **Lucida Grande**
  (`FONT_SANS`==`FONT_SERIF`); App-Standardschrift in `__init__` früh setzen, sonst schneiden
  Listen Unterlängen ab. Selbstgemalte Balken via `board_view.set_ui_palette`.
  **ACHTUNG: Offscreen-Render-/Vorschau-Skripte schreiben über `_set_ui_theme`/`_set_language` in
  die ECHTEN QSettings (nur `data_dir` ist monkeypatchbar) — danach `ui_theme`/`board_theme`/
  `language` zurücksetzen, sonst startet Achims App falsch.**
- Daten der echten App: `~/Library/Application Support/Opening Trainer/`. In Tests
  per `monkeypatch.setattr(mw, "data_dir", lambda: tmp)` umbiegen (nie die echten
  Daten beschreiben; für Read-only-Checks eine Kopie verwenden).

## Konventionen
- **Bauweise:** reine Logik (testbar, kein Qt) → Tests → UI verdrahten → Offscreen-Render
  als Beleg → volle Suite grün → committen. Pro Feature ein Commit.
- **Zweisprachig:** jeder UI-Text via `t("deutsch", "english")`. Im DE-Modus Schach-Notation
  germanisieren (N→S, B→L, R→T, Q→D).
- **Commits auf Englisch**, am Ende `Co-Authored-By: Claude <noreply@anthropic.com>`.
  Direkt auf `main`, dann `git push` (Achims Workflow; nicht branchen, außer er sagt es).
- **Release — NUR über `./tools/release.sh`** (eigener Schritt, nur auf Achims Wunsch).
  Das Skript hat **harte Tore** und bricht ab, wenn etwas fehlt — nie von Hand `gh release
  create` aufrufen. Ablauf: `APP_VERSION` bumpen + `CHANGELOG.md`-Eintrag ganz oben + bei
  **sichtbaren Änderungen IMMER README (DE+EN) + Handbuch mitziehen** (Screenshots
  `docs/screen-*.png` eigenes /tmp-Skript, `tools/render_manual_shots.py`; Handbuch-Text +
  PDF via `tools/make_manual_pdf.py`, `.md`+`.pdf` zusammen committen). **Render-Skripte
  schreiben in die ECHTEN QSettings (Sprache/Theme) → vorher sichern, nachher auf
  `en`/`light`/`green` zurücksetzen.** **Demo-GIFs `docs/tour-*.gif` haben KEINEN Generator
  (imageio fehlt).** Dann `./tools/release.sh` (validiert+baut+verifiziert, ohne zu
  veröffentlichen) → `./tools/release.sh --publish` (deploy+Release+Upload+Nachprüfung des
  Live-Assets). Tore u. a.: Version==CHANGELOG, Tests grün, Doku aktualisiert, **`codesign
  --verify` gültig** + **ZIP entpackt erneut verifiziert** (fängt den „beschädigt"-Bug:
  build_app.sh signiert nach dem Plist-Stempeln neu). Checkliste: `docs/RELEASE_CHECKLIST.md`
  + Memory [[opening-trainer-release-prozess]].

## Arbeitsweise mit Achim (wichtig)
- **Schritte einzeln quittieren** bei riskanter Arbeit: Diagnose → Vorschlag → sein OK →
  Änderung; Build/Deploy/Commit getrennt. Bei klar umrissenen Aufgaben darf ich einen
  Schwung autonom abarbeiten (mit Tests).
- **Alles auf Deutsch erklären, in Alltags-/Schachsprache**, kein Fachjargon. Sichtbar
  machen statt erklären.
- **Ehrlich bleiben**, was das Tool NICHT kann (z. B. Eröffnungs-Tiefe/Begründungen
  entstehen nur aus Achims eigenen Daten/Notizen, nicht „aus dem Nichts").
- Achim denkt in **benannten Repertoires** (gegen Sizilianisch, Caro-Kann, Grünfeld …),
  nicht in „Weiß/Schwarz". Funktionen daran ausrichten.
- Längere Texte/Beiträge als **Datei** liefern (Kopieren aus dem Chat ist für ihn hakelig).

## Fortlaufender Stand
**Stand 2026-11-30 spät — PRODUKTIONSFREIGABE ERTEILT UND INSTALLIERT:** main = `1cfdc09` (ff-merge, lokal,
**ungepusht**: origin/main = `58a39bd`); `/Applications` = Bundle aus `1cfdc09` (Version 1.6.3, Selbsttest 14/14);
Sicherung der alten App + Nutzerdaten: `~/Documents/OpeningTrainer-Produktionssicherung_2026-11-30/`;
Protokoll + Rückweg: `docs/Installationsprotokoll_2026-11-30.md`. Offen: `git push` (+ Tags) nur auf Achims Wort; Release nur auf Wunsch.

**Davor — Finale Restabnahme A6 umgesetzt (Commit `2fef2f8`):**
- Klasse D getrennt (relativ/absolut/Meisterpraxis/Gefährdung/Dringlichkeit, `revision.missing_move_assessment`,
  Grenzen 50 %/20 % zur Bestätigung durch Achim offen); verändertes Zielkapitel nur nach ausdrücklicher
  Neubestätigung (`rc.ReconfirmRequired`, `rc.reconfirm_chapter`, UI `_confirm_changed_chapter`).
- C-Befunde T30 bestätigt (7/7), Sichtweise 17/17, Alapin-Prüfpaket `docs/pruefpaket_alapin_restabnahme/`.
- Tests 881 + 6 skip, real 39/39; Test-Bundle aus `2fef2f8` (Selbsttest 14/14) läuft mit /tmp/ot-test.
- Korrekturbericht `docs/Korrekturbericht_Restabnahme_Auftrag_6.md/.pdf`; Prüfpaket-Nachtrag in
  `~/Documents/OpeningTrainer-Pruefpaket_2026-11-30/Nachtrag_Restabnahme/`. Testdaten-Sicherung vor dem Neubau:
  `~/Documents/OpeningTrainer-Testdaten/ot-test-sicherung-20261130-1929`.
- Offen: Achims Handabnahme + Freigabe (merge/push/install).

**Stand 2026-11-29 (Sitzungsende):**
- main + GitHub = `58a39bd` (Aufträge 1–4 abgenommen; `/Applications` = Bundle aus `027d6b3`, Nummer v1.6.3).
- NUR im Worktree-Zweig `claude/program-interface-overview-b4216c` (ungepusht, sauber committet bis `1f8389a`):
  Auftrag 5 (Meister-DB) + Auftrag 6 (Revision, Schema v3) + Abnahme-Änderungen (Fenstergröße, Seite neu geordnet:
  Schritte ①②③ farbig grün/blau/grau, Menüs „Bericht“/„Einstellungen“, Menü „Gewählte Stellung …“, Klartexte)
  + Handbuch Kap. 16 „Theorieanalyse“ (md+pdf) + `docs/Zusammenfassung_Auftrag_6.md`.
- Lokale Tags (ungepusht): `auftrag4-abgenommen` (58a39bd), `auftrag5-selbsttest` (139dfec).
- **2026-11-30:** Red-Team-Prüfpaket (Weiß-Repertoire, Dateien 1–4) in `docs/pruefpaket_2026-11-30/` (NICHT
  committet, enthält Achims echte Daten) + Kopie `~/Documents/OpeningTrainer-Pruefpaket_2026-11-30`. Ergänzende
  Red-Team-Prüfung A6 → Korrekturen in `2b4b323` (Kapitelzuordnung eindeutig + Fingerabdrücke, Zusammenführung über
  Zugübergänge/Kommentare/Gesamtabdeckung, Zugumstellung ohne 50-Züge-Zähler, Klasse A »gravierender
  Bewertungsverlust« + Materialbeleg, vier Abschlussstufen `rv.final_status`); Tests 858 + 6 skip.
  Offen (Freigabe nötig): Klasse-D-Text/Stufe; Test-Bundle NEU bauen (dist/ ist noch 246f744 = ohne Korrekturen).
- Test-Bundle `dist/` aus `246f744` (Selbsttest 14/14, OHNE die Korrekturen von 2b4b323). Start:
  `OPENING_TRAINER_DATA_DIR=/tmp/ot-test "dist/Opening Trainer.app/Contents/MacOS/Opening Trainer"`.
  **Testdaten gesichert** (wegen /tmp-Löschung beim Neustart): `~/Documents/OpeningTrainer-Testdaten/ot-test`
  (Weiß-Repertoire, 624 Engine-Analysen ≈ 2 h Rechenzeit, Meisterdaten-Cache). Falls /tmp/ot-test fehlt:
  `cp -R ~/Documents/OpeningTrainer-Testdaten/ot-test /tmp/ot-test`.
- **Nächste Schritte (Reihenfolge):**
  1. Achims Handabnahme im Test-Bundle fortsetzen (Testanleitung: ① ② ③, „Gewählte Stellung …“ → Status,
     Kommentar, Kandidaten vergleichen, Änderung vorschlagen; „Vorschläge & neue Fassung“; Referenzpartien;
     Zeiträume; Export). Ganzes Weiß-Repertoire ist bereits durch ① ② (alles grün).
  2. **Prüfpunkt offen:** viele „Dringende Revision“ der Klasse C (Stellung schlecht) bei Französisch-/Caro-Kann-
     Vorstoß (Weiß) wirken unplausibel → Achim schickt Bildschirmfoto des Detailtexts einer BCI-Zeile; Ursache klären
     (PGN-Fehler? Sichtweise? Schwelle?), bevor er dort Zeit investiert.
  3. Optional angeboten: Kriterium-Feld in der Revisionsansicht ausblenden; Notation in Analysetexten auf S/L/T/D.
  4. Nach Achims ausdrücklicher Freigabe: ff-merge nach main (Haupt-Checkout), `git push` inkl. beider Tags,
     /Applications ersetzen (vorher prüfen, dass keine Produktions-App läuft). Release nur auf Wunsch.
- jsonschema per pip --user installiert (nur Tests). Echte DB-Tests nur mit `OT_REAL_DB=1` (Token aus QSettings).
- Echter Fund aus Auftrag 3: Achims PGN Alapin `4...Bg4 5.Nf3` — 5.Qxg4 gewinnt eine Figur (Achim ändert selbst).

Neue Bausteine (nicht neu erfinden):
- `opening_trainer/pgn_errors.py` PGN-Fehlerprotokoll + eigener Leser (umgeht Fehler-Erholung von
  python-chess **1.11.2 — fixiert**, siehe `docs/ABHAENGIGKEITEN.md`), strenge Theorie-Freigabe.
- `opening_trainer/engine_eval.py` (Bewertung Weiß-Sicht, Matt als Typ, Urteil), `engine_config.py`
  (4 Profile inkl. „Referenz“, Engine-Fähigkeiten, `engine_settings.json`), `engine_analysis.py`
  (MultiPV, root_moves, SHA-256-Fingerabdruck, Hash leeren, Stellungs-/Historienmodus, unterbrechbare Suche),
  `analysis_cache.py` (Format 2, nur vollständige Ergebnisse), `theory.py` (Plan/Lauf/Ergebnisse).
- `qt_app/theory_page.py` = Seite 14 „Theorieanalyse“. Engine-Dialog: Datei → Engine-Einstellungen.
- Auftrag 4: `theory.py` `AbsThresholds`/`ThresholdSettings` (theory_settings.json), `reference_analysis`;
  `theory_export.py` (JSON-Schema 1 = Speicherformat, CSV, Kapitelzusammenfassung, nie überschreiben);
  `theory_pgn.py` (annotierte PGN + Rückimport-Vergleich). `build_app.sh` stempelt Git-Commit in `data/build_info.json`.
- Auftrag 5: `opening_trainer/opening_db.py` (Explorer-Client explorer.lichess.org, Profile, DbCache `opening_db_cache.json`,
  Status ok/empty/failed/not_queried), `theory_db.py` (DbRunner, Vergleich, fehlende Gegnerzüge, ergänzende root_moves-Analyse,
  `analysis_conflicts`), `qt_app/theory_db_ui.py` (DbPanelMixin der Theorieseite). Export-Schema Version 2 (+ v1 lesbar).
- Auftrag 6: `revision.py` (Befunde A–K, Prioritäten mit Regeln, Lücken, RevisionState `revision_state.json`,
  Kandidatenvergleich Referenzprofil), `revision_changes.py` (Vorschläge → neue PGN-Fassung), `revision_compare.py`,
  `selftest.py`; Export-Schema Version 3 (v1/v2 lesbar), `qt_app/theory_rev_ui.py` (RevisionPanelMixin).
- Handbuch: Kap. 16 Theorieanalyse; Bilder via `tools/render_theory_shots.py` (sicher: Sprache nur im Speicher,
  keine QSettings-Schreibzugriffe), PDF via `tools/make_manual_pdf.py`.
- Gebaute App mit Wegwerf-Daten prüfen: `OPENING_TRAINER_DATA_DIR=/tmp/x "dist/Opening Trainer.app/Contents/MacOS/Opening Trainer"`.
- Tests: ~830 (+6 echte DB-Tests opt-in), davon Integrationstests mit echtem Stockfish 18 (`tests/*_real.py`).

Davor zuletzt veröffentlicht: **v1.6.3** (Härtung). Details im Auto-Memory
(`opening-trainer-repertoire-training.md`) — vor Arbeitsbeginn lesen.
