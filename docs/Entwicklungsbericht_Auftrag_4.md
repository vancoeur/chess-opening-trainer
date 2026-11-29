# Entwicklungs- und Red-Team-Prüfbericht: Entwicklungsauftrag 4, Analyseexport und analytische Qualitätssicherung

Stand: 29.11.2026 · Zweig `claude/program-interface-overview-b4216c` (Worktree), Basis `35519f3` (main) ·
**nicht** auf main, **nicht** gepusht, Produktionsversion in `/Applications` **unverändert**.

## Commits

| Commit | Inhalt |
|---|---|
| `a417da3` | Abschnitt 1: Abnahmeprüfungen mit echtem Stockfish (Testrepertoire, getrennte Daten) |
| `c6517c0` | Abschnitte 2–8, Kern: absolute Stellungsqualität, Metadaten, JSON/CSV, Kapitelzusammenfassung, annotierte PGN, Speichern, Referenzanalyse |
| `31f9101` | Oberfläche: Spalten/Kriterium, Kapitelübersicht, Export/Speichern/Öffnen, Prüfschwellen, Referenzanalyse; Git-Stempel im Build |
| `2c75ef5` | Formatbeschreibung `docs/EXPORT_FORMAT.md`; Git-Stempel im App-Paket lesbar |
| `e1eef4a` | Beispielexporte zur externen Abnahme + dieser Bericht |

Vorher (Abnahme Auftrag 3, schon auf main): `5400711` Urteil nach Prioritäts-Maßstab, Gegenprobe im Detailtext.

## 1. Abschluss der praktischen Abnahme von Auftrag 3

**Von Hand, Test-Bundle, Wegwerf-Datenordner `/tmp/ot-test`, Achims Weiß-Repertoire (13 Kapitel, 624 Stellungen),
28./29.11.:**

| Prüfpunkt | Ergebnis |
|---|---|
| Vollständiger Lauf bis zum Abschluss | ✓ „vollständig abgeschlossen“, 624/624, 0 unvollständig, 1:58:04 h (Profil Theorie, d22) |
| Sofortiger Abbruch | ✓ „abgebrochen“ innerhalb ~1 s (Profil Tiefe) |
| Fortschrittsanzeige | ✓ Zähler gesamt/vollständig/Cache/unvollständig/ungeprüft/Zeit, Kapitel + Variante |
| Sperre fehlerhafter PGN | ✓ (Bericht 3: Schwarz-Datei mit 28 Problemen gesperrt) |
| Cache-Wiederverwendung | ✓ zweiter Lauf: 624 aus dem Cache, 0:00:00, gleiche Befunde |
| **Gefundener Fehler** | Urteil „in Ordnung“ bei 468 cp Verlust/„dringend“ → behoben in `5400711` (vor Auftrag 4) |

**Automatisiert, echtes Stockfish 18, kleines Testrepertoire (4 Kapitel: verschachtelte Varianten,
Zugumstellung, Figureneinsteller, Matt), getrennter Datenordner (`tmp_path`) —
`tests/test_acceptance_a4_real.py`, 4/4 grün:**

* Volllauf: Zustand abgeschlossen, Fortschritt streng steigend (1 … N), `vollständig + unvollständig + ungeprüft = gesamt` in jedem Schritt.
* Frische Analyse ⇔ Cache (gespeichert und **neu geladen** wie nach App-Neustart): Bericht inhaltlich identisch
  (alle Ergebnisse, Bewertungen, Prioritäten, Kontrollsuchen); nur Laufzeit/Cache-Zähler/IDs verschieden.
* Abbruch während einer Tiefe-30-Suche: < 4 s, Zustand „abgebrochen“, Rest ungeprüft; Wiederaufnahme vollständig.
* Wiederaufnahme nach Abbruch bei 5 Stellungen: diese 5 kommen aus dem Cache.
* Strenge PGN-Freigabe sperrt eine Datei mit illegalem Zug.

Dabei gefunden und behoben: die Engine-Metadaten zeigten den MultiPV-Wert der *letzten* Suche (je Suche
verschieden) — MultiPV steht jetzt nur im Profil (`engine_analysis.py` `engine_info`).

## 2. Relative und absolute Prüfpriorität (Abschnitt 2)

* **Relativ (Zugqualität)** unverändert: Verlust gegenüber dem besten Enginezug, `Thresholds` 30/60/100 cp,
  Urteil nach demselben Maßstab (`theory.py` `Thresholds.verdict`).
* **Absolut (Stellungsqualität)** neu: `theory.py` `AbsThresholds` — Nachteil der Repertoirefarbe
  (`disadvantage`), Standard < 50 keine Warnung · 50–99 untersuchen · 100–149 hoch · ab 150 dringend;
  erzwungenes gegnerisches Matt (auch Matt auf dem Brett) = eigene Stufe „MATT“; eigenes Matt = keine Warnung.
* Angewandt auf: eigene Züge (Stellung **nach** dem Repertoirezug), gegnerische Stellungen (bei bestem
  Gegenspiel), **Variantenendstellungen** (`TheoryRunner._own/_opp/_collect`).
* Konfigurierbar: `ThresholdSettings` (beide Sätze) in `theory_settings.json` im Datenordner; Dialog
  „Prüfschwellen …“ (prüft aufsteigende Reihenfolge, „Standard“-Knopf). Die verwendeten Schwellen stehen im Bericht.
* Nur Priorisierung: keine Variante wird abgelehnt, nichts am Repertoire geändert (Test: Bäume vor/nach identisch).
* Oberfläche: getrennte Spalten „Zugqualität“/„Stellungsqualität“, Filter „nach Zugqualität / nach
  Stellungsqualität / nach höchster von beiden“, Detailtext mit eigener Zeile „Stellungsqualität …“.

## 3. JSON-Export (Abschnitt 3)

`opening_trainer/theory_export.py` `build_export` — Schema `opening-trainer-theory-export`, Version 1;
vollständige Beschreibung: `docs/EXPORT_FORMAT.md`.

* Metadaten: Schema-Version, Programmversion + Git-Commit (`git_commit`: im App-Paket aus
  `data/build_info.json`, vom Build-Skript gestempelt, `+dirty` bei ungespeicherten Änderungen), Analyse-ID,
  Start/Ende/Export (ISO-8601), PGN-Quellen **mit SHA-256 zum Analysezeitpunkt**, Farbe, Kapitel, Engine
  (Name, Version, Pfad, SHA-256 der Binärdatei, Optionen, Fingerabdruck), NNUE, vollständiges Profil,
  Suchparameter, beide Schwellen-Sätze, Analysemodus.
* Zustand: complete/incomplete/cancelled/failed, geplant/vollständig/unvollständig/ungeprüft, Fundstellen,
  Cache-Treffer, Laufzeit, PGN-Freigabestatus.
* Einzelanalysen: FEN + Stellungskennung, Kapitel + **alle** Fundstellen, Pfad, Zugnummer, ziehende Farbe,
  Repertoirezug, bester Zug, MultiPV-Kandidaten mit vollständiger Hauptvariante in SAN **und** UCI, Bewertungen
  aus Weiß-Sicht, Matt als eigener Typ, relative und absolute Qualität mit Prioritäten, erreichte Tiefe,
  Suchbedingungen (inkl. „gleiche Suche“), Kontrollsuche, fehlende Untersuchungskandidaten, Variantenenden,
  Vollständigkeit; dazu je **eindeutige** Stellung der Status complete/incomplete/unchecked.
* Das JSON ist zugleich das Speicherformat: `report_from_export` stellt den Bericht verlustfrei wieder her
  (Test: Export → JSON-Text → Laden → Export ergibt dasselbe Dokument).

## 4. CSV-Export (Abschnitt 4)

`write_csv_tables`: `own_moves.csv`, `opponent_positions.csv`, `endpoints.csv`, `chapter_summary.csv`,
`metadata.csv`. UTF-8 mit BOM, Komma, RFC 4180. Bewertung je drei Spalten (`_type` cp|mate, `_cp_white`,
`_mate_white`), getrennte Spalten für relative/absolute Priorität, `complete` true/false.
Spalten fest definiert (`OWN_COLUMNS` …) und in `docs/EXPORT_FORMAT.md` dokumentiert.

## 5. Annotierter PGN-Export (Abschnitt 5)

`opening_trainer/theory_pgn.py`:

* Neue Datei `<Quelle>_annotiert.pgn`; die Quelle wird nur gelesen (Byte-Vergleich vor/nach).
* Kapitel, Kopfzeilen, alle Haupt-/Nebenvarianten in Reihenfolge, Kommentare (auch vor Varianten), NAGs bleiben.
  **Keine** Züge/Varianten eingefügt, keine Repertoirezüge geändert.
* Ergänzt: am Kommentar hinter jedem Zug ein Block in eigener Zeile `OT-Analyse: … [%eval x] [%depth n]`
  (Stellungsbewertung Weiß-Sicht, erreichte Tiefe); Texte für kritische Repertoirezüge (Verlust, bester Zug,
  Kontrollsuche, Stellungsqualität), Untersuchungskandidaten des Gegners (ab „untersuchen“, ausdrücklich „keine
  festgestellte Lücke“), Variantenende, „Analyse unvollständig“.
* **Rückimport-Prüfung** (`compare_trees`): Datei mit python-chess neu einlesen, Kapitel für Kapitel Züge,
  Variantenreihenfolge, NAGs, Kommentare (ohne OT-Block) und Kopfzeilen vergleichen; Ergebnis im Export-Dialog.
  python-chess versteht die `[%eval]`-Angaben (Test liest `node.eval()`).
* Wurde die PGN seit der Analyse geändert (SHA-256), wird keine annotierte Kopie erzeugt (Hinweis).

## 6. Kapitelzusammenfassung (Abschnitt 6)

`chapter_summary`: eindeutige Stellungen **und** Fundstellen getrennt, vollständige Stellungen + Prozent,
zu prüfende eigene Züge, relativ hoch/dringend, absolute Stellungsprobleme hoch/dringend, Matt-Befunde,
Gegnerstellungen mit fehlenden Kandidaten + Anzahl Kandidaten, bis zu 3 kritischste Variantenenden.
Neue Ansicht „Kapitelübersicht“ auf der Seite; im JSON und als `chapter_summary.csv`.

## 7. Dauerhafte Speicherung (Abschnitt 7)

* „Bericht speichern …“ (vollständig und unvollständig), „Bericht öffnen …“; Export in einen **neuen** Ordner.
* Nie überschreiben: `unique_path` hängt ` (2)`, ` (3)` an; Export-Ordner ebenso; Speicherdialog ohne
  Überschreib-Rückfrage, weil ohnehin nie überschrieben wird (Hinweis, wenn umbenannt).
* Unvollständig: `status.state`/`is_complete`, Dateiname `_UNVOLLSTAENDIG`, Hinweis im Dialog.
* PGN-Dateien, Repertoirebäume, Trainingsdaten, Lernstatistik: unverändert (Tests: Quelldatei byte-gleich,
  Bäume vor/nach gleich).

## 8. Referenzanalyse kritischer Stellungen (Abschnitt 8)

`theory.py` `reference_analysis` / `ReferenceResult`; Knopf „Referenzanalyse der gewählten Stellung“
(eigener Hintergrund-Thread, abbrechbar, Profil „Referenz“: 1 Thread, Hash je Stellung leeren, d30).

1. **Uneingeschränkte Kandidatensuche** (MultiPV des Profils) ab der FEN.
2. Bei eigenen Zügen zusätzlich **gezielter Vergleich** bester Kandidat ⇔ Repertoirezug in EINER Suche
   (root_moves, MultiPV 2), Urteil nach dem Prioritäts-Maßstab.
3. Frühere Ergebnisse bleiben: Momentaufnahme in `previous`; die Ursprungszeile wird nicht geändert; jede
   Nachanalyse wird **angehängt** (`report.reference`), mehrere je Stellung möglich; Detailtext zeigt „jetzt“ vs.
   „früher“; Export/Speichern enthalten alles.

## 9. Abgrenzung

Nicht umgesetzt (wie verlangt): Lichess Masters / andere Datenbanken, automatische Repertoireentscheidungen,
-korrekturen, neue Variantenbäume. Die PGN-Annotation fügt nur Kommentare hinzu.

## 10. Red-Team-Prüfung (eigene Gegenprüfung)

| Angriff / Frage | Ergebnis |
|---|---|
| Kann der Export die Quell-PGN verändern? | Nein — nur gelesen; Byte-Vergleich in Test und Exportprüfung |
| Geht beim Export etwas aus dem Variantenbaum verloren / kommt etwas hinzu? | Rückimport-Vergleich je Kapitel; Test zählt Knoten; Test mit verschachtelten Varianten, Kommentaren vor Varianten, NAGs |
| Überschreibt ein zweiter Export / Speichern etwas? | Nein (Tests: zweiter Ordner/zweite Datei) |
| Unvollständiger/abgebrochener Lauf als „fertig“ exportiert? | Nein: `state=cancelled`, `is_complete=false`, `positions_unchecked>0`, Stellungen `unchecked`, Dateiname |
| Matt als Zahl verwechselt? | Eigener Typ in JSON (`type: mate`), getrennte CSV-Spalten, `#n` in PGN |
| Absolute Priorität mit falscher Farbe? | Tests Weiß- und Schwarz-Sicht, Matt für/gegen uns |
| Referenzanalyse überschreibt alte Ergebnisse? | Nein: angehängt; Ursprungszeile unverändert (Test); zwei Nachanalysen → zwei Einträge |
| PGN nach der Analyse geändert → falsche Annotation? | SHA-256-Abgleich, dann keine annotierte Kopie |
| Fremde/zu neue JSON-Datei geöffnet? | Abgelehnt mit Meldung (Schema/Version geprüft) |
| Unsinnige Schwellen (dringend < untersuchen)? | Dialog lehnt ab; Datei mit unsinnigen Werten → Standard |
| Gleiches Ergebnis frisch vs. Cache? | Ja (echte Engine, Cache neu geladen) |
| Zugumstellungen | Eine Stellung, alle Fundstellen in `occurrences`; Kapitelzusammenfassung zählt je Kapitel |
| Test `test_explorer_shows_friendly_429` „wackelig“ | Ursache gefunden: erwartete nur englischen Text, andere Tests stellen die Sprache um → Test sprachunabhängig |

## 11. Testergebnisse

* Volle Suite: **707 bestanden, 0 fehlgeschlagen (2× voll gelaufen)** (vorher 663). Neu: `test_acceptance_a4_real.py` (4, echte Engine),
  `test_theory_export.py` (28), `test_theory_export_real.py` (2, echte Engine), `test_theory_ui_a4.py` (10);
  angepasst `test_theory_ui.py` (neue Spalten), `test_explorer_ui.py` (sprachunabhängig).
* Offscreen-Bildschirmfotos der Seite (Eigene Züge mit beiden Qualitätsspalten, Kapitelübersicht) geprüft.
* Test-Bundle: `dist/Opening Trainer.app`, gebaut aus `fbee642` (Git-Stempel im Paket), `codesign --verify` gültig,
  Starttest mit Wegwerf-Datenordner ohne Fehler. **Nicht** nach `/Applications` kopiert.

## 12. Beispielexporte zur externen Abnahme

Ordner `docs/beispiel_export_auftrag4/`:
* `Testrepertoire_Weiss.pgn` — kleines Testrepertoire (4 Kapitel; verschachtelte Varianten, Kommentare vor
  Varianten, NAGs, Zugumstellung Italienisch über Lc4, Alapin-Nebenvariante 4…Lg4 5.Sf3 aus Achims Fund,
  Schäfermatt).
* `Theorieanalyse_Beispiel/` — echter Lauf mit Stockfish 18, Profil Theorie (d22, MultiPV 3, 4 Threads):
  `bericht.json`, 5 CSV-Tabellen, `Testrepertoire_Weiss_annotiert.pgn`, dazu eine Referenzanalyse
  (Referenzprofil, Tiefe 24) der Stellung nach 4…Lg4.

Ergebnis des Beispiel-Laufs (zur Kontrolle der Exporte):
* Zustand vollständig: 36 eindeutige Stellungen (47 Fundstellen), 0 unvollständig, 409 s.
* Befunde: Alapin `4…Bg4 5.Nf3` — Verlust **469 cp**, dringend, bester Zug Qxg4 +4.52 gegenüber Nf3 −0.17 (Kontrollsuche
  gleiche Bedingungen: 460 cp); Referenzanalyse (Tiefe 24, 1 Thread, Hash geleert): Qxg4 +4.58, Verlust **454 cp**, Fehler,
  frühere 469 cp bleiben als „previous“ erhalten. Schäfermatt `2.Qh5` — 62 cp (+0.24 → −0.38), hoch (bester Zug Nf3).
  Matt-Endstellung `4.Qxf7#` als `{"type":"mate","mate_white":0,"winner":"white"}`.
* Keine absoluten Stellungsprobleme (alle Variantenenden zwischen −0.36 und +0.31 aus Weiß-Sicht).
* Annotierte PGN: 47 Stellungen annotiert, Rückimport **identisch**, Quelldatei byte-gleich.
* `bericht.json` 210 KB (≈ 6 KB je Stellung).

## 13. Verbleibende Risiken

* **Referenzanalyse rein stellungsbezogen** (FEN, ohne Zugverlauf), auch bei historienbezogenen Läufen.
* **Schwellen wirken auf neue Läufe**; geöffnete/fertige Berichte behalten die Prioritäten ihres Laufs (stehen im Bericht).
* **PGN-Kopfzeilen**: python-chess ergänzt fehlende Pflicht-Kopfzeilen (Site, Date … mit „?“) und formatiert
  den Zugtext neu (Zeilenumbrüche). Inhaltlich identisch (Rückimport-Prüfung), aber nicht byte-gleich zur Quelle.
* **Annotierte PGN nutzt python-chess 1.11.2 zum Einlesen**; Dateien sind durch die strenge Freigabe vorher
  fehlerfrei — Einlesefehler würden in der Prüfung als `source_errors` gemeldet.
* **Untersuchungskandidaten in der PGN nur ab „untersuchen“** (sonst würde fast jede Gegnerstellung kommentiert);
  vollständige Liste in JSON/CSV.
* **CSV mit Komma**: deutsches Excel öffnet per Doppelklick evtl. alles in einer Spalte (Import-Assistent
  bzw. Numbers verwenden); BOM sorgt für korrekte Umlaute.
* **Berichtsgröße**: ≈ 6 KB je Stellung, also ~3–4 MB JSON für Achims 624 Stellungen (vollständige Hauptvarianten).
* **Git-Commit im Bundle** nur, wenn mit `build_app.sh` gebaut; sonst „unknown“.
