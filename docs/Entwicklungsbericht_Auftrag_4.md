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
| `e1eef4a`, `fbee642`, `d6e05ed` | Beispielexporte zur externen Abnahme + dieser Bericht (Teil 1) |
| `a6d765d` | **Ergänzende Red-Team-Abnahme**: JSON-Schema + Validator, Konsistenz-/Integritätsprüfung, Rollback bei Abbruch in Zusatzsuchen, Matt-Gewinner, Historie, Analysegrundlage, PGN-Annotationen |
| `6faaacb` | Git-Stand aus dem Quellcode ignoriert alten Build-Stempel; Formatbeschreibung nachgezogen |
| `027d6b3` | Beispielexporte neu, Bericht Teil 2 (Test-Bundle aus diesem Stand) |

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
* Test-Bundle (Teil 2): `dist/Opening Trainer.app`, gebaut aus `027d6b3` (Git-Stempel + JSON-Schema im Paket),
  `codesign --verify` gültig, Starttest mit Wegwerf-Datenordner ohne Fehler. **Nicht** nach `/Applications` kopiert.

## 12. Beispielexporte zur externen Abnahme

Ordner `docs/beispiel_export_auftrag4/`:
* `Testrepertoire_Weiss.pgn` — kleines Testrepertoire (4 Kapitel; verschachtelte Varianten, Kommentare vor
  Varianten, NAGs, Zugumstellung Italienisch über Lc4, Alapin-Nebenvariante 4…Lg4 5.Sf3 aus Achims Fund,
  Schäfermatt).
* `Theorieanalyse_Beispiel/` — echter Lauf mit Stockfish 18, Profil Theorie (d22, MultiPV 3, 4 Threads):
  `bericht.json`, 5 CSV-Tabellen, `Testrepertoire_Weiss_annotiert.pgn`, dazu eine Referenzanalyse
  (Referenzprofil, Tiefe 24) der Stellung nach 4…Lg4.

Ergebnis des Beispiel-Laufs (neu erzeugt für Teil 2; Testdatei enthält jetzt auch eine vorhandene
Lichess-Bewertung `[%eval 0.12] [%depth 28]` nach `2.c3`):
* Zustand vollständig: 36 eindeutige Stellungen (47 Fundstellen), 0 unvollständig, 0 ungeprüft, 361 s.
* Alapin `4…Bg4 5.Nf3`: bester Zug Qxg4 +4.51, Nf3 −0.21 → Verlust **472 cp**, Fehler, dringend,
  `evaluation_basis = root_moves` (Nf3 nicht unter den 3 MultiPV-Kandidaten); Kontrollsuche gleiche Bedingungen
  451 cp (`role = control_only`); Referenzanalyse (Tiefe 24, 1 Thread, Hash geleert): Qxg4 +4.58, Verlust
  **454 cp**, `role = supplementary`, `previous.loss_cp = 472` erhalten.
* Schäfermatt `2.Qh5`: +0.30 → −0.34, Verlust 64 cp, ungenau, hoch (bester Zug Nf3).
* Matt-Endstellung `4.Qxf7#`: `{"type":"mate","mate_white":0,"winner":"white"}`, CSV `eval_mate_winner = white`.
* Annotierte PGN: 47 Stellungen, Rückimport **identisch**, Quelle byte-gleich, 1 Kommentar mit vorhandener
  Lichess-Bewertung → dort `[%ot_eval 0.19] [%ot_depth 22]`, die Lichess-Angabe bleibt vorne;
  erneutes Annotieren der annotierten Datei ergibt eine **byte-gleiche** Datei (47 alte OT-Zeilen ersetzt, keine doppelt).
* Schema- und Konsistenzprüfung des `bericht.json`: **keine Befunde**. `metadata.program.git_commit = 6faaacb…`
  (Bericht aus dem gespeicherten JSON exakt wiederhergestellt und neu exportiert — Ergebnisse identisch).
* `bericht.json` ≈ 240 KB (≈ 6 KB je Stellung).

## 14. Ergänzende Red-Team-Abnahme (Teil 2)

| # | Prüfpunkt | Befund | Maßnahme / Beleg |
|---|---|---|---|
| 1 | Maschinenlesbares JSON-Schema? | **fehlte** | `opening_trainer/data/theory-export-v1.schema.json` (Draft 2020-12, `additionalProperties: false` auf allen Ergebnisebenen); eigener Validator `opening_trainer/export_schema.py` `validate_schema` (keine neue Abhängigkeit; unbekannte Schema-Schlüsselwörter → Fehler). Läuft bei **jedem** Export und Speichern; Schema liegt jedem Export bei. Tests: alle 5 Zustände gültig, 6 Manipulationen erkannt. Gegenprobe mit der Referenzbibliothek `jsonschema` vorbereitet, aber übersprungen (nicht installiert, siehe Risiken). |
| 2 | Zähler-Konsistenz, referenzielle Integrität | **Mangel nachgewiesen** an `d6e05ed`: Abbruch während der root_moves-Zusatzsuche eines Repertoirezugs ⇒ Stellung als »vollständig« gezählt, Zeile aber unvollständig (Konsistenzprüfung: `own_moves[0]: unvollständig, Stellung aber »complete«`). Ebenso blieben bei Engine-Fehler halbe Ergebnisse einer ungezählten Stellung stehen; eine durch Zeitlimit unvollständige Zusatzsuche zählte als vollständig. | `theory.py` `TheoryRunner.run`: Rollback (`_rollback`) bei Abbruch/Fehler während `_collect`; Stellung nur vollständig, wenn MultiPV **und** alle Zusatzsuchen vollständig. `export_schema.consistency_problems` prüft: Summenregel, Status je Stellung, Cache-Treffer, Fundstellen, Zustand⇔Zähler, eindeutige Kennungen, jede Kennung in `positions`, keine Ergebnisse zu ungeprüften Stellungen, Zeilen = Fundstellen, FEN/Fundstellen gleich, Kapitelzusammenfassung, `history_hash`. |
| 3 | Matt-Gewinner in CSV (Mattwert 0) | **fehlte** in CSV (JSON hatte `winner` nur bei 0) | `winner` bei **jeder** Matt-Bewertung im JSON; CSV-Spalte `<name>_mate_winner` (white/black) für alle Bewertungsspalten. |
| 4 | Reproduzierbarkeit historienbezogener Analysen | **unvollständig**: nur FEN und Pfadtext exportiert; Referenzanalyse rechnete immer ohne Zugverlauf | Je Stellung `root_fen`, `history_uci`, `history_hash`; je Fundstelle und Ergebniszeile `history_uci` (stellungsbezogen: Weg jeder Zugumstellung). Test: Stellung + Kennung aus den Feldern exakt nachgespielt, `hist:`-Teil = `history_hash[:16]`. Referenzanalyse rechnet historienbezogen mit Zugverlauf (`board_for`, `reference_analysis(board=…)`), Felder im Export. |
| 5 | Analysegrundlage der endgültigen Bewertung/Priorität | **nicht eindeutig** | `evaluation_basis` je Zeile (`multipv` / `root_moves` / `terminal`), je vorhandener Gegnerantwort; Kontrollsuche `role: control_only`, Referenzanalyse `role: supplementary`; Legende in `metadata.evaluation_basis_legend`; CSV-Spalte `evaluation_basis`. Festgelegt: Prioritäten stammen **immer** aus `evaluation_basis`; Kontrollsuche und Referenzanalyse ändern nichts. |
| 6 | Vorhandene `[%eval]`/`[%depth]` in der PGN | **Mangel nachgewiesen**: zweites `[%eval]` angehängt, Standard-Leser (python-chess `eval()`) lasen die **alte** Angabe — Zuordnung mehrdeutig | Vorhandene Angaben bleiben unverändert vorne; OT-Werte dort als `[%ot_eval]`/`[%ot_depth]`; nie zwei `[%eval]` in einem Kommentar; jede OT-Zeile trägt `Lauf <analysis_id[:8]>, <Engine>`. Test: fremdes `[%eval]`, `[%depth]`, `[%clk]` erhalten, `eval()` liefert die fremde Angabe. |
| 7 | Doppelte/widersprüchliche OT-Blöcke | **Mangel nachgewiesen**: annotierte Datei erneut annotiert ⇒ Blöcke verdoppelt (3 → 6) | Alte OT-Zeilen (auch altes Format) werden in der Kopie **ersetzt**; höchstens eine OT-Zeile je Kommentar (zusätzlich im Rückimport-Vergleich geprüft); erneuter Export byte-gleich (Beispiel: 47 ersetzt, Datei identisch). Quelle bleibt unverändert. |
| 8 | Vollständige Wiederherstellung inkl. Referenzanalysen | Ergebnisse waren gleich; Gegner-Zusatzfundstellen (`also_in`) wurden nur **rekonstruiert** (bei Stellungen, die zugleich Variantenende und Gegnerstellung sind, potenziell abweichend) | `also_in` explizit exportiert. Test: Feld-für-Feld-Gleichheit von own/opponent/endpoints/reference/positions/Metadaten/Fortschritt; erneuter Export eines wiederhergestellten Berichts = identisches Dokument, für alle Zustände; echter Lauf (Stockfish) historienbezogen inkl. Referenzanalyse. |
| 9 | Export abgebrochener/unvollständiger/fehlgeschlagener Analysen | korrekt gekennzeichnet; Konsistenz erst nach Punkt 2 sauber | Tests: cancelled/incomplete/failed → richtiger `state`, `is_complete=false`, Ordnername `_UNVOLLSTAENDIG`, Fehlermeldung bei `failed`, Schema + Konsistenz ohne Befund; echter Abbruch mit Stockfish ebenso. |
| 10 | Testsuite + Stockfish-18-Integration | — | siehe unten |
| + | (beim Erzeugen der Beispiele gefunden) | **Mangel**: aus dem Quellcode meldete der Export den Commit eines alten Build-Stempels (`fbee642` statt aktuell) | `git_commit`: Build-Stempel nur im App-Paket; aus dem Quellcode `git rev-parse HEAD` (+`+dirty` bei geänderten Programmdateien). Test. |

**Tests Teil 2:** neu `tests/test_theory_export_redteam.py` (28 Tests, davon 1 übersprungen: Gegenprobe mit
`jsonschema`), erweitert `tests/test_theory_export_real.py` (+2 mit echtem Stockfish: historienbezogener Export mit
Referenzanalyse, echter Abbruch + Export). Volle Suite: **736 bestanden, 1 übersprungen, 0 fehlgeschlagen** (vorher 707). Stockfish-18-Integrationstests
(`*_real.py`): 32/32 grün.

## 13. Verbleibende Risiken

* **Schema-Gegenprobe mit Referenzbibliothek fehlt**: der eigene Validator deckt genau die im Schema benutzten
  Schlüsselwörter ab (unbekannte → Fehler); eine Prüfung mit `jsonschema` (nicht installiert; Installation
  bräuchte deine Freigabe) ist als Test vorbereitet und wird dann automatisch mitlaufen.
* **Prioritäten aus der ersten Suche**: maßgeblich ist `evaluation_basis` (MultiPV bzw. root_moves). Weicht die
  Kontrollsuche stark ab, steht das nur daneben (Beispiel: 472 vs. 451 cp) — bewusst, damit nichts stillschweigend
  umbewertet wird.
* **OT-Zeilen früherer Exporte werden in der Kopie ersetzt** (die Quelle behält sie). Wer alte und neue
  Bewertung nebeneinander braucht, nutzt die beiden `bericht.json`.
* **`[%ot_eval]`/`[%ot_depth]`** sind keine Standardbefehle; andere Programme zeigen sie ggf. nur als Text.
* **Schwellen wirken auf neue Läufe**; geöffnete/fertige Berichte behalten die Prioritäten ihres Laufs (stehen im Bericht).
* **PGN-Kopfzeilen**: python-chess ergänzt fehlende Pflicht-Kopfzeilen (Site, Date … mit „?“) und formatiert
  den Zugtext neu (Zeilenumbrüche). Inhaltlich identisch (Rückimport-Prüfung), aber nicht byte-gleich zur Quelle.
* **Historienbezogene Referenzanalyse** braucht den Positionseintrag des Berichts (bei Berichten aus Teil 1
  ohne `root_fen` fällt sie auf die FEN zurück).
* **Annotierte PGN nutzt python-chess 1.11.2 zum Einlesen**; Dateien sind durch die strenge Freigabe vorher
  fehlerfrei — Einlesefehler würden in der Prüfung als `source_errors` gemeldet.
* **Untersuchungskandidaten in der PGN nur ab „untersuchen“** (sonst würde fast jede Gegnerstellung kommentiert);
  vollständige Liste in JSON/CSV.
* **CSV mit Komma**: deutsches Excel öffnet per Doppelklick evtl. alles in einer Spalte (Import-Assistent
  bzw. Numbers verwenden); BOM sorgt für korrekte Umlaute.
* **Berichtsgröße**: ≈ 6 KB je Stellung, also ~3–4 MB JSON für Achims 624 Stellungen (vollständige Hauptvarianten).
* **Git-Commit im Bundle** nur, wenn mit `build_app.sh` gebaut; sonst „unknown“.
