# OpeningTrainer — Projekt-Anweisungen für Claude

Persönlicher Schach-Eröffnungstrainer (macOS). Achim ist Nutzer/Auftraggeber,
kein Programmierer — er denkt in Schach- und Bedien-Begriffen, nicht in Code.

## Agentische Entwicklungsordnung
Bei jeder Entwicklungs-/Prüfaufgabe gilt ergänzend
`.claude/ot-agentenhandbuch.md`. Lies beim ersten Bedarf die Kurzordnung,
Aufrufmatrix und die relevanten Rollen-/Prüfregeln. Du koordinierst als
Hauptagent die Spezialagenten, vergibst abgegrenzte Aufträge und entscheidest
nach überprüfbaren Belegen. Nutze nur notwendige Agenten; höchstens zwei
gleichzeitig und nur einen Schreibenden. Schütze Nutzerdaten; beachte Freigaben,
unabhängige Prüfungen und Abnahmetore. Bei Konflikten oder fehlenden Nachweisen
stoppen und melden. Keine automatische Veröffentlichung oder Installation.
Prüfe, welche Agenten-/Hook-Version tatsächlich installiert ist.

## Stack
- **Python 3** · **PySide6** (Qt) · **python-chess** · **Stockfish** (im App-Bundle).
- Reine Fachlogik in `opening_trainer/`, Qt-Oberfläche in `qt_app/` (Hauptdatei:
  `qt_app/main_window.py`, eine `QStackedWidget` mit Seiten 0–13).
- Einstiegspunkt: `qt_main.py`.

## Schnell iterieren — NICHT bei jeder Änderung das Bundle bauen
- **Tests (Sekunden, immer zuerst):**
  `python3 .claude/hooks/ot_guard.py test tests/test_NAME.py` oder `… test --full`
  (in einer Testumgebung unter `.claude/worktrees/`: `../../hooks/ot_guard.py`). Läuft mit eigenem
  Benutzerverzeichnis; `pytest` nicht direkt aufrufen, weil dann Achims echtes Verzeichnis gilt.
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
- **Zweisprachig:** jeder UI-Text via `t("deutsch", "english")`. **Schach-Notation IMMER englisch**
  (N, B, R, Q) — auch im DE-Modus (Achims Entscheidung 2026-12-01; vorher wurde teilweise germanisiert).
  Eingaben in deutscher Schreibweise dürfen weiter verstanden werden.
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
- **PFLICHT — Wächter (Achim 2026-12-18: »unbedingt notwendig«):** Jede Arbeit im Hintergrund, die länger als
  ~2 Minuten dauern kann (Stockfish, Bilder, Bau, Analysen, Tests), startet NUR zusammen mit einem Wächter
  (Monitor): alle 2 Minuten ein Lebenszeichen mit Uhrzeit und echtem Fortschritt (gemessene Rechenzeit,
  Zwischenergebnis), Alarm nach spätestens 60 Sekunden Stillstand, Meldung bei Ende oder Absturz, feste
  Höchstdauer. Jede Meldung in einem Satz an Achim weitergeben; Stillstand selbst melden, bevor er fragt.
  Nie »du musst nichts tun« schreiben. Ohne Wächter kein langer Lauf.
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
**Stand 2026-12-19 Sitzungsende:** `/Applications` = Bundle aus `29f42b7` (Selbsttest ok, Signatur ok; Sicherungen
`~/Documents/OpeningTrainer-Produktionssicherung_2026-12-19_vor_*`). Zweig `claude/opening-trainer-work-items-5e0908`, NICHT auf main/GitHub
(beide `5307259`; Hochladen nur mit Achims OK). Heute: sechs schwere Mängel der Theorieanalyse (`e3cfd83`), »Done« blockiert (`8428a5f`),
Stockfish-Pfad wird vor dem Speichern geprüft (`29f42b7`); 1.279 Tests grün. PGN: zwei Modern-Kapitel aus der Pirc-Datei nach
`Schwarz - Moderne Verteidigung gegen 1.e4.pgn` verschoben (Farbe hängt am Dateinamen in `opening_sides.json` → mitziehen).
Offen: Mängel 7–19 (`~/Documents/OpeningTrainer-Befunde_2026-12-19_Redteam/`), F2–F5 (`Pruefer_A_bericht4.md`).
**Als Nächstes:** Prüfsystem gegen Nachlässigkeiten (Achims Auftrag). Entwurf + Klick-Roboter:
`~/Documents/OpeningTrainer-Befunde_2026-12-19_Pruefsystem/` → Redteam → Achims OK → bauen. Bis dahin keine Programmänderungen.

**Stand 2026-12-10 (2):** main = GitHub = `4e47416` + diese Notiz. `/Applications` = Bundle aus `4e47416` (Selbsttest ok, Signatur ok,
Einstellungen-md5 unverändert; Sicherung `~/Documents/OpeningTrainer-Produktionssicherung_2026-12-10_vor_4e47416/`).
»Heute fällig«: Zeilenzahlen = genau die Runde des Zeilenknopfs; jede Stellung zählt/wird abgefragt in genau EINER Zeile
(`tree_session.owned_epds`); Tageslimit Neue (5 je Farbe) gilt auch für Zeilenknöpfe (`_new_allowance`); Erklärtext oben.
Danach `60a36f3` installiert (Sicherung `…_2026-12-10_vor_60a36f3`): »Ganzes Repertoire üben« und »Datei üben« halten sich
auch ans Tageslimit (`_limited_items`; sonst nur Gelerntes). Bewusst ohne Limit: »Variante/Stellung üben« (gezielte Wahl).
**Sitzungsende. Morgen:** Achims Eindruck von »Due today« → Name für 1.7 → 👤-Sätze → Release 1.7.

**Stand 2026-12-10:** main = GitHub = `e193fb2` + diese Notiz. `/Applications` = Bundle aus `e193fb2` (Selbsttest ok, Signatur ok,
Einstellungen-md5 `c609d3bf…` vor und nach der Installation gleich; Sicherung `~/Documents/OpeningTrainer-Produktionssicherung_2026-12-10_vor_e193fb2/`).
Neu in der Liste »Heute fällig«: Fällige zuerst, darin nach ECO; blaues Schildchen nur bei Fälligem; Zeilen mit gleichem Titel zeigen
die Züge bis zur Abweichung (`catalog.line_labels`). »Alle üben«-Reihenfolge unverändert. Name ab 1.7 noch offen (Memory).

**Stand 2026-12-09 Sitzungsende:** main = GitHub = `4f46a9f` + diese Notiz. `/Applications` = Bundle aus `4f46a9f` (Selbsttest
14/14, Signatur ok, Einstellungen-md5 `d85dff67…` unverändert; Sicherungen `~/Documents/OpeningTrainer-Produktionssicherung_2026-12-09_vor_*`).
Heute installiert: ECO-Sortierung + unterscheidbare Kapitel im freien Durchspielen, Engine-Thread-Fix, starke Beschleunigung (Start-
seite 4,7 s → 0,08 s), **»Heute fällig« = Zugfolgen ab Zug 1, alle eigenen Züge selbst** (`tree_session.group_into_lines`, `_line_*`
in `main_window.py`, nur über `_start_due_session` → `lines=True`; nur fällige Züge benotet, vergessener bekannter Zug = Fehler),
**Tagesstand über Neustart** (`opening_trainer/day_progress.py`, `day_progress.json`: ausgefallene Nachfragen gelernter Züge kommen
am selben Tag wieder, Startseite »Heute schon geübt: N«; bewusst KEIN Schnappschuss/Rückfrage), **London-Kapitel mit ECO-Code**.
Der abgebrochene Satz zu den 302 ist erledigt (Achim: »vergiss diesen Satz«) — nicht mehr nachfragen.
Berichte: `~/Documents/OpeningTrainer-Befunde_2026-12-03/` (Bewertung_Linien_ueben, Reaktionszeiten, Linien_Ueben_*.png).
Selbsttest immer MIT Ausgabeordner aufrufen (`--selftest <dir>`), sonst landet `selftest_out/` im Repo und der Bau wird »+dirty«.
Diese Sitzung lief im Worktree `weak-black-positions-8dc904`; main wurde per fast-forward nachgezogen.
**Als Nächstes (Kandidaten, je Achims OK):** Achims Eindruck vom Linien-Üben abwarten (zu lang? Texte klar?) → 👤-Sätze prüfen →
Release 1.7 via `./tools/release.sh` (CHANGELOG `[Unreleased]` umbenennen, Handbuch-PDF + Bilder neu, README) → Stufe 0 (ruhende
Eröffnungen), Frei durchspielen nach Repertoire, Leichtigkeit steigt nie, Nimzo-»?«-Kapitel benennen, ~100 verwaiste Karten.

**Stand 2026-12-08 Sitzungsende:** main = GitHub = `1812101` + diese Notiz. `/Applications` = Bundle aus `1812101` (Selbsttest
14/14, Signatur ok; Sicherung `~/Documents/OpeningTrainer-Produktionssicherung_2026-12-08_vor_1812101_Neustart/`). Neu: Stufe 1
(keine Neuen bei > 60 fällig `NEW_PAUSE_BACKLOG`, Fehler nochmal am Rundenende, W/S abwechselnd, Idee bleibt mit »Weiter«),
Sprachschalter »Deutsch | English« unten in der Seitenleiste; `tests/conftest.py` isoliert QSettings. **Neustart ausgeführt:**
302 fällige Karten gelöscht (→ »neu«, Statistik bleibt). Petrow-Lexikon als Quelle entfernt. Berichte:
`~/Documents/OpeningTrainer-Befunde_2026-12-03/` (Redteam_Training, Bewertung_Neustart_Zaehler). Echte Sprache stand auf `en`.
**Als Nächstes:** Achims abgebrochener Satz »in den 302 Übungen sind ja auch Eröffnungen, …« klären (ggf. einzelne Eröffnungen
aus der Sicherung zurückholen) → 👤-Sätze → Release 1.7 → Stufe 0 (ruhende Eröffnungen), Nimzo-»?«-Kapitel benennen.

**Stand 2026-12-07 abends:** main = GitHub = `ae41563` + diese Notiz. `/Applications` = Bundle aus `ae41563` (Selbsttest 14/14,
Signatur ok; Sicherung `~/Documents/OpeningTrainer-Produktionssicherung_2026-12-07_vor_ae41563/`). Abnahme-Liste freigegeben
(`docs/ABNAHME_LISTE.md`, 5 neue/Tag `NEW_PER_DAY`); Satz 7 erledigt: Lernen = Zug BLAU zeigen + nachspielen (kein »Verstanden«),
kein Treffer, Nachfrage am Rundenende (`_due_recall`); richtig = kurz GRÜN (`DRILL_RIGHT_MS`, Tests via `tests/conftest.py` = 0).
**Als Nächstes:** Achim prüft 👤-Sätze 1, 4, 6, 7, 11, 12, 15, 18 → Release 1.7 (Handbuch-Bild `03_uebe_learn` + PDF neu,
CHANGELOG `[Unreleased]` umbenennen) → 2 Wochen nur üben → danach Petrow aus ChessBase-Datei vertiefen.

**Stand 2026-12-06 Sitzungsende:** main = GitHub = `25f97dd` + diese Notiz. `/Applications` = Bundle aus `25f97dd` (Selbsttest 14/14,
Signatur ok; Sicherung `~/Documents/OpeningTrainer-Produktionssicherung_2026-12-06_vor_25f97dd/`). Teil A (14 Korrekturen) + Teil B
(B1–B9) fertig, u. a. B6: Editor schreibt geänderte Datei-Kapitel in ihre PGN zurück (`opening_trainer/pgn_writeback.py`, Sicherung
nach `<Datenordner>/PGN-Sicherungen`). Quellen in Produktion nur noch `~/Schach-Repertoire` (288 Kapitel nach B3/B4).
**Einstellungen-Domain BERICHTIGT:** echte App-Einstellungen (Sprache, Theme, Brett, Balken, Lichess-Token) liegen in
`com.openingtrainer.OpeningTrainer`; `com.local.openingtrainer` = nur Dateidialog. Bei Installation BEIDE per `defaults export`
sichern; Prüfwert = `defaults export com.openingtrainer.OpeningTrainer - | md5`.
**Pfade verschoben:** Befunde_2026-12-02, Prüfpakete, Design-Review, Testdaten (inkl. `werkzeuge/`) liegen jetzt in
`~/Documents/OpeningTrainer-Archiv/` (ältere Notizen unten nennen noch die alten Pfade).
**Als Nächstes:** Achim gibt die Abnahme-Liste frei (`~/Documents/OpeningTrainer-Befunde_2026-12-03/Abnahme-Liste_Entwurf_2026-12-06.md`)
→ 🤖-Sätze als Tests → Achim prüft 👤-Sätze → Release 1.7 via `./tools/release.sh` → 2 Wochen nur üben. Die 11 alten
Produktionssicherungen erst danach (mit OK) in den Papierkorb.

**Stand 2026-12-05 abends:** main = GitHub = Doku-Commit „screenshots and manual show the evaluation bar" + diese Notiz
(kein Programmcode geändert; `/Applications` unverändert = Bundle aus `b2fbfa3`). Alle Doku-Bilder (README + Handbuch inkl.
Kap. 16) zeigen jetzt den Bewertungsbalken; Render-Werkzeuge warten auf den Hintergrund-Stockfish. **Repertoire (Schwarz) fertig:**
Caro-Kann-Kapitel „White's Perspective #8" + Schmetterlingsindisch entfernt; Gruppe C + KID (Nimzo 5…d5, KID 9…Ng4, Pirc A3 8…e5,
A1 8…Qa5); 15 Lücken hinter den 28 Korrekturen geschlossen (eine Runde — Grundsatz: NICHT endlos Lücken nachschließen).
**Zwischenspeicher in Produktion** (6497 Analysen, 6309 Meisterabfragen; Sicherung
`~/Documents/OpeningTrainer-Produktionssicherung_2026-12-05_vor_Zwischenspeicher/`). Unterlagen:
`~/Documents/OpeningTrainer-Befunde_2026-12-03/` (Fassung 8 = aktuell). Offen: Editor-Auswahlliste kürzt lange Namen; Grünfeld in der
Bibliothek doppelt gruppiert; CHANGELOG `[Unreleased]` beim nächsten Release umbenennen.

**Stand 2026-12-04 abends:** main = GitHub = `b2fbfa3` + diese Notiz. `/Applications` = Bundle aus `b2fbfa3` (Selbsttest
14/14, Signatur ok; Sicherung `~/Documents/OpeningTrainer-Produktionssicherung_2026-12-04_vor_b2fbfa3/`).
Heute: Schwarz-Lücken (673) geschlossen + eingesetzt; ECO-Code + Name überall (`067f4a5` Bibliothek, `b62e340` alle Seiten,
`MainWindow._tname/_tname_unique`, `opening_id.eco_group_title`); **Drehknopf + Bewertungsbalken an allen 7 Brettern**
(`qt_app/board_panel.py`: `BoardPanel` + gemeinsamer `EvalService` — rechnet nur sichtbare Bretter/letzte Stellung, nutzt
`analysis_cache.json`; reine Logik `opening_trainer/eval_lookup.py`; Üben: Balken grau bis Antwort feststeht, Blitz aus;
Ansicht → »Bewertungsbalken zeigen«; Editor-/Explorer-Brett Feldgröße 62 wegen MacBook-Breite).
Offen/Kandidaten: Editor-Auswahlliste kürzt sehr lange Namen mit »…«; 66 schwache Schwarz-Stellungen (Bewertung < −1)
durchsehen; Grünfeld in der Bibliothek doppelt gruppiert; Handbuch/README-Bilder zeigen noch keine Balken (beim nächsten
Release mitziehen).

**Stand 2026-12-03 abends (Repertoire-Arbeit, kein Programmcode geändert):** main = GitHub = `8efa4f4` + diese Notiz
(CHANGELOG hat oben `## [Unreleased]` mit allem seit 1.6.3 — beim nächsten Release in die neue Versionsnummer umbenennen,
sonst bricht `release.sh` Tor 2 ab). `/Applications` unverändert (Bundle aus `2511ac3`).
**Weiß fertig:** in allen 5 Weiß-Dateien (`~/Schach-Repertoire`: 1.e4, London, Katalanisch, Englisch, ALTERNATIVE Offener
Sizilianer) alle Lücken »dringend« (50) + »hoch« (163) geschlossen — Antwort = meistgespielter Meisterzug (≥ 10 %, ≤ 0,30 schlechter
als Stockfish-Bestzug), Kommentar »Lücke geschlossen 2026-12-03 (…)«; Katalanisch 6.cxd5? → 6.Bg2 e5 7.Nf3 d4 8.O-O Nc6.
Unterlagen, Originale, Fassungsvergleiche, Werkzeuge (`luecken_vorschlag.py`, `luecken_eintragen2.py`, `schwarz_zusammenfuehren.py`):
`~/Documents/OpeningTrainer-Befunde_2026-12-03/`. App muss nach Dateiänderung ⌘Q + neu öffnen.
**Schwarz:** alte Quellen (Revision 2, Pirc-Studie, Nimzo annotiert, Schreibtisch-Datei) + 12 Juli-Dateien + 2 fremde Studien
(nur Hauptlinie bis Zug 12) zu 15 Dateien je Eröffnung zusammengeführt (Vorrang eigene Arbeit; verdrängter Zug als Kommentar) →
`…/Befunde_2026-12-03/Schwarz_zusammengefuehrt/` — noch NICHT in `~/Schach-Repertoire` und NICHT in der App (alte Schwarz-Quellen
sind dort noch geladen). Theorieanalyse dazu läuft über Nacht (3880 Stellungen, Ende ≈ 04.12. 1 Uhr; Exporte im Sitzungs-Scratchpad
`ana/Export_Schwarz*`, Caches nach jeder Datei nach `…/Befunde_2026-12-03/` kopiert).
**Als Nächstes (je Achims OK):** Schwarz-Befunde mit aktuellem Code auswerten, echte Fehler von Lücken trennen, Fehler mit Stockfish
nachrechnen, Übersicht als Datei → Korrekturen → zusammengeführte Dateien nach `~/Schach-Repertoire` (alte Juli-Schwarz-Dateien dort
ersetzen) → in der App alte Schwarz-Quellen entfernen, neue laden → Schwarz-Lücken schließen. Danach Caches in Produktion (App zu,
Sicherung vorher).

**Stand 2026-12-02 Sitzungsende (Repertoire-Arbeit, kein Programmcode geändert):** GitHub = `138906a` (gepusht, CI grün),
`/Applications` = Bundle aus `2511ac3`. Ganzes Weiß-Repertoire per Theorieanalyse geprüft — Übersicht
`~/Documents/OpeningTrainer-Befunde_2026-12-02/Gesamtuebersicht_Weiss_2026-12-02.md`. 1.e4 neue Fassung + Englisch/London
korrigiert und in `~/Schach-Repertoire` eingesetzt (Originale + Fassungsvergleiche in den Unterordnern dort). London,
Katalanisch, Englisch, ALTERNATIVE Offener Sizilianer jetzt in der App geladen (Weiß, 57 Eröffnungen). Neuester
Analyse-/Meister-Zwischenspeicher: `…/Befunde_2026-12-02/Korrektur_Englisch_London/{analysis_cache,opening_db_cache}.json`
(NICHT in Produktionsdaten). **Morgen (gleiche Sitzung):** 1) Achim entscheidet, welche Schwarz-Sammlung gilt
(`~/Schach-Repertoire` 13 Dateien, in der App NICHT geladen — Empfehlung — vs. alte iCloud/Desktop/Downloads, geladen) →
Analyse im Hintergrund. 2) Parallel dringende Weiß-Lücken (Klasse D, Grenzen 50/20 % belassen) kapitelweise schließen:
1.e4 23, London 18, Katalanisch 7, Englisch 3, Sizilianer 2. 3) Zwischenspeicher in Produktion (App zu, Sicherung).
Analyse-Skripte: `…/Befunde_2026-12-02/werkzeuge/` (run2.py ARGS: Arbeitsordner PGN Exportname; mit
`QT_QPA_PLATFORM=offscreen PYTHONPATH=<repo>` aus dem Repo starten).

**Stand 2026-12-02:** main = `2511ac3` + diese Notiz (NICHT gepusht; GitHub = `300ddfc`). `/Applications` = Bundle aus
`2511ac3` (Selbsttest ok, Signatur ok; Sicherung `~/Documents/OpeningTrainer-Produktionssicherung_2026-12-02_vor_2511ac3/`).
Neu: Theorie-Ergebnistabelle ohne seitliches Scrollen (`opening_trainer/theory_table.py`; je Ansicht ≤ 5 Spalten,
Kapitel als fette Zwischenzeilen, Zugfolgen wie im Buch vorne gekürzt, alle übrigen Spalten rechts in den Details,
`page.result_rows()`/`page.sort_by()`), Editor-Zugliste wie im Buch (`editor_moves` = `MoveTextView(show_heads=False)`,
`select_node`). Hinweis: Diese Sitzung lief im Worktree `dreamy-darwin-fc7ccb` (Schreibsperre auf den Haupt-Ordner),
main wurde per fast-forward nachgezogen. Handbuch-Bild der Theorietabelle zeigt noch die alte Tabelle (beim nächsten
Release `tools/render_theory_shots.py`). Nächste Kandidaten: Systemschrift, Startseite, Brett-Seiten-Raster,
Editor-Hinweis »eigene Fassung«, Hochladen zu GitHub.

**Davor — Stand 2026-12-01 Sitzungsende:** main = GitHub = `300ddfc` (gepusht, GitHub-Tests GRÜN 875/0). `/Applications` =
weiterhin Bundle aus `5b8c261` — NOCH NICHT installiert: `d5e401d` (Seitenleiste markiert laufende Übung: Heute fällig /
Blitz statt »Frei durchspielen«) + CI-Fix Seitenspalten (`SideColumn` in `main_window.py`, misst Knopfbreite nach dem
Stylesheet — Linux-Schriften sind breiter). Alle 27 Doku-Bilder (README `docs/screen-*.png` + Handbuch) + Handbuch-PDF neu
(Kap. 6 Text »wie im Buch«). Render-Werkzeuge `tools/render_manual_shots.py`/`render_theory_shots.py` sind jetzt SICHER
(`QSettings.setValue` stillgelegt, warten aufs Layout, melden Überläufe, erfundene Beispielpartien statt Achims Partien-Datei);
`ui_audit` prüft jetzt auch die Höhe umbrechender Beschriftungen.
**Nächste Schritte (je Achims OK):** 1) Theorie-Ergebnistabelle ohne seitliches Scrollen — 11 Spalten brauchen ~1740 px,
Platz ~760 px; bloßes Kürzen macht alles unlesbar (verworfen) → weniger Spalten/Details rechts, Teil von »Theorieseite
geführt«. 2) Editor-Zugliste »wie im Buch« (steht noch Zeile für Zeile). 3) Danach bauen + installieren (bringt auch die
Seitenleisten-Korrektur). Weitere: Systemschrift, Startseite, Brett-Seiten-Raster, Editor-Hinweis »eigene Fassung«.
Echte Einstellungen gesichert: `~/Documents/OpeningTrainer-Einstellungen-Sicherung_2026-12-01_vor_Bildern/` (unverändert).

**Davor — Stand 2026-12-01 spät:** `/Applications` = Bundle aus `5b8c261` — Design Schritt 3: Farben »Modern macOS«
(EINE Akzentfarbe Blau für Hell/Dunkel; `UI_THEMES` in `main_window.py`; Kontrast ≥ 4,5:1 und »keine festen Farben«
per Test), Notation IMMER englisch (Test). Nächste Design-Schritte: Editor-Zugliste »wie im Buch«, Schrift
(Systemschrift), Startseite, Brett-Seiten, Theorieseite geführt, Editor-Hinweis »eigene Fassung«.

**Davor — Stand 2026-12-01 abends:** `/Applications` = Bundle aus `14af742` (Design Schritt 1 runde Form überall +
Prüfwerkzeug `qt_app/ui_audit.py`, Schritt 2 Repertoire-Baum »wie im Buch« `qt_app/move_text.py`, Listenzeilen-Fix).
Nächste Design-Schritte: Editor-Zugliste »wie im Buch«, Farbrichtung (Team: »Modern macOS«), deutsche Notation überall,
Editor-Hinweis »eigene Fassung«, Theorieseite geführt. Unterlagen: `~/Documents/OpeningTrainer-Design-Review_2026-12-01/`.

**Davor — Stand 2026-12-01:** `/Applications` = Bundle aus `b03a445` (Korrektur Sprachwechsel: Rückfrage bei laufender Arbeit,
Zustand aller Seiten bleibt, Hinweis am gesperrten Datei-Feld; Tests schreiben keine echten QSettings mehr). Produktionsdaten
haben jetzt den Analyse- (624) + Meister-Zwischenspeicher (übernommen aus Testdaten, Engine-Kennung passt) → Theorieanalyse
mit Umfang »Eine PGN-Datei« = »Weiss - Repertoire 1.e4.pgn« sofort fertig. Sicherungen: `~/Documents/OpeningTrainer-
Produktionssicherung_2026-12-01_vor_Cache` und `…_2026-12-01_vor_b03a445`. Nächster Schritt: Achim geht die Befunde ③ durch.

**Davor — Stand 2026-11-30 Sitzungsende — Aufträge 5 + 6 PRODUKTIV, alles auf GitHub.**
- main = GitHub = Stand dieses Commits (Programmcode `1cfdc09`); Tags `auftrag4-abgenommen`, `auftrag5-selbsttest`
  auf GitHub. `/Applications/Opening Trainer.app` = Bundle aus `1cfdc09` (Nummer weiterhin **v1.6.3**, keine
  Veröffentlichung). Installationsprotokoll + Rückweg: `docs/Installationsprotokoll_2026-11-30.md`;
  Sicherung alte App/Nutzerdaten/Einstellungen: `~/Documents/OpeningTrainer-Produktionssicherung_2026-11-30/`.
- **Ab jetzt im Haupt-Checkout `~/Documents/OpeningTrainer` arbeiten** (direkt auf main). Der Worktree-Zweig
  `claude/program-interface-overview-b4216c` ist vollständig in main enthalten (nur noch aufräumen).
- Abnahmedokumente: `docs/Entwicklungsbericht_Auftrag_6.*`, `docs/Zusammenfassung_Auftrag_6.*`,
  `docs/Korrekturbericht_Restabnahme_Auftrag_6.*`, Alapin-Prüfpaket `docs/pruefpaket_alapin_restabnahme/`
  (inkl. Prüfnotiz 5.Sf3: zwei O-O-O = 11…O-O-O Schwarz + 15.O-O-O Weiß, kein Fehler). Prüfpakete mit Achims
  ECHTEN Daten nur außerhalb des Repos: `~/Documents/OpeningTrainer-Pruefpaket_2026-11-30/` (+ `Nachtrag_Restabnahme/`),
  `~/Documents/OpeningTrainer-Alapin-Pruefpaket_2026-11-30/` (5 Dateien für die externe Prüfung).
- Tests: 883 + 6 skip; echte Integrationstests 39/39 (`OT_REAL_DB=1`). Selbsttest installierte App 14/14.
- (Überholt am 01.12.: Produktionsdaten haben jetzt beide Zwischenspeicher.) Die 624 Engine-Analysen (≈ 2 h) +
  Meisterdaten liegen nur in Testdaten: `~/Documents/OpeningTrainer-Testdaten/ot-test-stand-20261130-abend`
  (/tmp/ot-test verschwindet beim Neustart). `repertoire_trees.json` wird bei JEDEM Start aus den PGN neu gebaut
  (neue interne IDs, Inhalt gleich) — normal.
- Hilfsskripte der Sitzung (PDF aus Markdown, Export/Referenzanalyse/Alapin-Paket):
  `~/Documents/OpeningTrainer-Testdaten/werkzeuge/` (LIESMICH beachten: Pfade auf Haupt-Checkout umstellen).

**Morgen zu tun (Reihenfolge, jeweils Achims OK abwarten):**
1. Theorieanalyse in der ECHTEN App nutzbar machen — Achim entscheidet:
   a) **Übernehmen** (Vorschlag): `analysis_cache.json` + `opening_db_cache.json` aus
      `ot-test-stand-20261130-abend` in die Produktionsdaten kopieren — vorher Produktionsdaten sichern, App beenden,
      prüfen, dass der Engine-Fingerabdruck (Stockfish-Binary-SHA im Cache) zur installierten App passt; danach in der
      App ① ② starten → müssen aus dem Cache sofort grün werden (0 neue Rechnungen). ODER
   b) **Neu rechnen** in der App (① ≈ 2 h, ② Meisterdaten).
2. Achim arbeitet die Befunde durch (③): 33 dringend / 61 hoch. Schachliche Baustellen (verifiziert T30):
   Alapin 4…Lg4 5.Sf3? (5.Dxg4 gewinnt Figur) · Französisch 6.a3 a5 7.Ld3 … 9.O-O? (9…c4!) und 10.Te1 ·
   Caro-Kann Kurzsystem 9.Sxf5? / 10.Ld3 · Skandinavisch 10.g4 Lg6 11.Se5? · fehlende Hauptzug-Antworten
   (Philidor 6…dxe5 96 %, Italienisch-/Seltene-Züge-Kapitel). Hilfe anbieten: Kapitel für Kapitel, Vorschlag →
   neue Fassung → Fassungsvergleich.
3. Offene Entscheidungen Achims (nichts davon ungefragt umsetzen):
   - Klasse-D-Grenzen 50 % (dringend) / 20 % (hoch) bestätigen oder ändern (`revision.D_VERY_FREQUENT/D_FREQUENT`).
   - Notation in Analysetexten auf S/L/T/D (aktuell englische SAN in Befund-Texten).
   - Handbuch-Bilder Kap. 16 neu (zeigen noch keinen Klasse-D-Text).
   - Neue Versionsnummer (z. B. 1.7.0) nur über `./tools/release.sh` (CHANGELOG, README DE+EN, Handbuch).
4. Aufräumen: Worktree `loving-wilson-dec808` + Zweig `claude/program-interface-overview-b4216c` entfernen
   (der unversionierte Ordner `docs/pruefpaket_2026-11-30/` darin ist nach `~/Documents/OpeningTrainer-Pruefpaket_2026-11-30/`
   kopiert — vor dem Löschen Vollständigkeit vergleichen); `dist/` im Worktree ist nur Test-Bundle.
- jsonschema per pip --user installiert (nur Tests). Echte DB-Tests nur mit `OT_REAL_DB=1` (Token aus QSettings).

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
