# Abschließender Entwicklungsbericht: Entwicklungsauftrag 6 – Integrierte schachtheoretische Revision

**Endstand 30.11.2026** (ersetzt die Fassung vom 29.11.2026) · Worktree-Zweig `claude/program-interface-overview-b4216c`
(baut auf main `58a39bd` auf) · Programmstand **`e3be5c5`** · **nicht** auf main, **nicht** gepusht ·
Produktionsversion in `/Applications` **unverändert** (Stand `027d6b3`, Auftrag 4).

## Zusammenfassung des Endstands

| Punkt | Stand |
|---|---|
| Auftrag 6 (Abschnitte 1–12) | umgesetzt |
| Abnahme-Rückmeldungen (Oberfläche, Handbuch) | umgesetzt (Abschnitt 14) |
| Ergänzende Red-Team-Prüfung | 7 Mängel nachgewiesen und behoben, 1 Prüfpunkt ohne Mangel (Abschnitt 15) |
| Volle Testsuite | 858 bestanden, 6 übersprungen (opt-in), 0 fehlgeschlagen |
| Echte Integrationstests (Stockfish 18 + Lichess) | 39/39 bestanden |
| Test-Bundle | gebaut aus `e3be5c5`, Signatur gültig, Selbsttest 14/14 |
| Handabnahme durch Achim | **läuft** (Test-Bundle) |
| Übernahme nach main, Push, Installation, Release | **nicht erfolgt** — erst nach ausdrücklicher Freigabe |

## Abschlussdokumente

| Dokument | Ort | Inhalt |
|---|---|---|
| Dieser Bericht | `docs/Entwicklungsbericht_Auftrag_6.md` + `.pdf` | technischer Gesamtbericht |
| Zusammenfassung in Alltagssprache | `docs/Zusammenfassung_Auftrag_6.md` + `.pdf` | was jetzt möglich ist, was offen ist |
| Bedienungshandbuch Kap. 16 »Theorieanalyse« | `docs/Bedienungshandbuch.md` + `.pdf` | Bedienung |
| Exportformat | `docs/EXPORT_FORMAT.md` | Schema-Version 3, Felder, Migration |
| Prüfpaket Weiß-Repertoire | `~/Documents/OpeningTrainer-Pruefpaket_2026-11-30/` (nicht im Repository: enthält echte Repertoiredaten) | 1 `bericht.json` (v3) · 2 Schema · 3 `revisionsbericht.md` (+ `.pdf`) · 4 Red-Team-Prüfbericht (+ `.pdf`) · vollständiger Export |

## Commits und Tags

| Commit / Tag | Inhalt |
|---|---|
| `55a42e8` | (Abnahmerückmeldung Auftrag 5) Fenster passt wieder auf den MacBook-Bildschirm |
| `139dfec` + Tag `auftrag5-selbsttest` | Selbsttest des gebauten Programms (`--selftest`) — Restabnahme Auftrag 5 |
| `d51c1a6` | Kern: Statistik, Abdeckung, Datenbankläufe, Befundklassen/Prioritäten/Lücken, Bearbeitungsstand, Kandidatenvergleich, Änderungsvorschläge, Fassungsvergleich, Export Version 3 |
| `f70c24b` | Revisionsarbeitsplatz (Oberfläche) |
| `171f5f3` | Red-Team-Korrekturen (Zeitraumvergleich, Klasse I), Selbsttest erweitert, echtes Beispiel |
| `367a77c` | Oberfläche: Sortierung nach Priorität, Filterbreite, »&« im Knopf |
| `6bb50da` | erste Fassung dieses Berichts |
| `b29cba0` | Abnahme-Rückmeldung: Theorieseite um drei Arbeitsschritte geordnet, Menüs »Bericht«/»Einstellungen«, Menü »Gewählte Stellung …« |
| `5f1ff5b` | Arbeitsschritte farbig (grün = erledigt, blau = als Nächstes, grau = noch nicht) |
| `246f744` | Handbuch Kap. 16 »Theorieanalyse«, Zusammenfassung, verständlichere Texte |
| `2b4b323` | Korrekturen der ergänzenden Red-Team-Prüfung (Abschnitt 15) |
| `e3be5c5` | Stand in CLAUDE.md (Code identisch mit `2b4b323`) |
| (dieser Commit) | Abschlussdokumente |

Tags `auftrag4-abgenommen` (`58a39bd`) und `auftrag5-selbsttest` (`139dfec`) sind **nur lokal**; Hochladen und
Übernahme in main erst nach deiner Freigabe.

## 1. Restabnahme Auftrag 5 — im gebauten Programm

Neu: `"Opening Trainer.app/Contents/MacOS/Opening Trainer" --selftest <Ordner>` (`opening_trainer/selftest.py`,
Aufruf in `qt_main.py`) — läuft ohne Fenster im **echten App-Paket** (gebündeltes Python, Zertifikate, Stockfish),
schreibt nur in den Ausgabeordner, gibt den Token nie aus. Ergebnis Bundle `367a77c` (`frozen: true`), 18,7 s:

| Schritt | Ergebnis |
|---|---|
| Netzwerk/TLS + Meisterabfrage 1.e4 | ✓ 1.368.125 Partien |
| Vollständige Referenzpartie (`/masters/pgn/{id}`) | ✓ `[Event "Clutch Chess: Champions"]` |
| Theorieanalyse mit gebündeltem Stockfish | ✓ 13 Stellungen |
| Datenbanklauf + persistenter Cache | ✓ 12 mit Partien, 1 ohne, 0 Fehler; 2. Lauf 0 neue Anfragen |
| Export (Schema/Konsistenz, PGN-Rückimport) + Wiederherstellung | ✓ |
| Revision: Befund · Kandidatenvergleich · bestätigter Vorschlag · neue Fassung · Export v3 · Fassungsvergleich | ✓ (Befund ABI »dringend«; Qxg4 +4,64 / Nf3 +0,15; Befund behoben) |

Vollständige Testsuite grün (s. u.). Die **Handabnahme der Oberfläche durch dich** steht noch aus (Abschnitt 15).

## 2. Statistische Präzisierung

`opening_db.score_stats` / `diff_se`: Ergebniswerte 1 / ½ / 0; s = (W + ½R)/n; σ² = (W + ¼R)/n − s²;
SE = √(σ²/n); 95-%-Intervall s ± 1,96·SE; Differenz √(σ²₁/n₁ + σ²₂/n₂). Voraussetzungen (unabhängige Partien,
Normalnäherung, bei < 20 Partien nur grob) im Code und in `docs/EXPORT_FORMAT.md` Abschnitt 7 dokumentiert.
Getrennt ausgewiesen: Unsicherheit (`uncertainty`), Stichprobe (`games`, `small_sample`), Auswahl/Spielstärke
(`selection_bias.rating_differences` ab 50 Punkten Unterschied der Durchschnittswertung; Merkmal
`rating_gap_possible_selection_bias`). Test: Varianz exakt gegen die Einzelwerte nachgerechnet; nur Remis → σ² = 0.
»Praxis ⇔ Engine gegenläufig« erst ab ≥ 3 Prozentpunkten **und** ≥ 2 SE; Erfolgsquoten sind nirgends ein Beweis.

## 3. Datenbankabdeckung

Je Stellung `coverage` (zugeordneter Anteil), `uncovered_games` (nicht zugeordnet — ausdrücklich nicht als
ausgelassene Fortsetzungen gedeutet), `list_limited`, Status `empty` / `failed` / `not_queried`.
**Gezielte Nachabfrage** mit 100 Fortsetzungen (`requery_profile`, Knopf »Datenbank erneut (100 Züge)«); die API
dokumentiert kein Maximum für `moves`, das Programm erlaubt bis 100.

## 4. Vergleich historischer Zeiträume

Datenbankläufe werden **aufbewahrt** (`report.db_runs`; ein neuer Volllauf verschiebt den alten dorthin, nichts wird
überschrieben). `period_profiles([2000, 2010, 2020])` → disjunkte Zeiträume bis 1999 · 2000–2009 · 2010–2019 ·
ab 2020. `compare_runs`: Häufigkeit, Partien, Erfolgsquote ± SE, Stichprobe, Durchschnittswertung, neue
Fortsetzungen, Popularitätsänderungen (≥ 5 Prozentpunkte und ≥ 2 SE), überlappende Zeiträume gekennzeichnet.
**Red-Team-Befund (echte Daten):** Veränderungen wurden zunächst in Abfragereihenfolge berechnet und verglichen so
auch überlappende Läufe (»gesamt« mit »bis 1999«) → widersinnige Ausschläge. Jetzt wird jeder Zeitraum nur mit dem
unmittelbar vorangehenden, getrennten Zeitraum derselben Quelle verglichen (Test). Echtes Beispiel nach 1.e4 c5 2.c3:
2…Sf6 34 % → 45 % → 50 % → 58 % (bis 1999 … ab 2020), 2…e6 rückläufig.

## 5./8. Integrierte Befunde und Prioritäten

`opening_trainer/revision.py` `build_findings`: genau **ein Befund je Stellung**, Klassen A–K (mehrere möglich),
alle Einzelergebnisse bleiben unverändert und sind als `source` verlinkt. Prioritäten: keine · beobachten ·
unzureichende Datenbasis · untersuchen · hoch · dringend · Mattbefund. **Regelwerk** (jede Regel mit Text in
`reasons`): A (Matt verpasst/ins Matt → matt; Verlust ≥ 300 cp → dringend; seit `2b4b323` »gravierender Bewertungsverlust«, »taktisch belegt« nur mit Materialbeleg, Abschnitt 15), B/C/E aus den vorhandenen Prioritäten,
D aus Engine-Kandidaten und Datenbankklassen (häufig → untersuchen, häufig + Engine-kritisch → hoch), F → untersuchen,
G/H → beobachten, K/I → Information, J → »Unzureichende Datenbasis«. Keine Verrechnung von Engine- und
Statistikwerten. **Eine unvollständige Analyse erscheint nie als »keine Beanstandung«** (Test; Exportprüfung rechnet
jede Priorität aus ihren Begründungen nach). Red-Team-Korrektur: Klasse I (wenige/keine Meisterpartien) erzwang
zunächst »Datenbasis« und verdrängte so nichts, überschwemmte aber die Liste — jetzt Information; nur J erzwingt.

## 6. Repertoirelücken

`repertoire_gaps`: fehlender Gegnerzug in ausgearbeiteter Variante · durch Zugumstellung abgedeckt (Folgestellung
existiert MIT eigener Fortsetzung) · Zugumstellung ohne Fortsetzung · kritisches / bewusst abgeschlossenes /
»weiter untersuchen« / offenes Variantenende · nicht untersucht. Unmarkierte Enden sind keine automatische Lücke;
eine bewusst abgeschlossene, aber schlecht bewertete Endstellung bleibt kritisch (Test). Kennzeichnung per Knopf
»Variantenende kennzeichnen …« (mit Zeitstempel, Begründung).

## 7. Vergleichbare Engine-Nachanalysen

`revision.compare_candidates`: alle gewählten legalen Kandidaten (Repertoirezug, bester Zug, MultiPV-Kandidaten,
Meisterdatenbank, ergänzende root_moves-Analysen, manuell eingegebene Züge auch in deutscher Notation) in **einer**
Suche: root_moves, MultiPV = Kandidatenzahl, Referenzprofil Tiefe 30 · 1 Thread · Hash 512 MB · Hash leeren · kein
Zeitlimit. Dokumentiert: wirksame Optionen, Tiefe/Seltiefe je Kandidat, Vollständigkeit, abgelehnte Züge, Herkunft,
Hinweis »frühere Bewertungen aus anderen Suchen nur eingeschränkt vergleichbar«. Echt (Beispiel): Dxg4 +4,63 · Se2
+0,28 · Sf3 ±0,00, alle Tiefe 30, vollständig, Threads 1, Hash 512.

## 9. Revisionsarbeitsplatz

Theorieanalyse-Seite, Ansicht **»Revision (alle Befunde)«** (nach Priorität sortiert), Filter Kapitel/Stellung
(Textfilter), Befundklasse, Priorität, Status; Detail mit allen Analysegrundlagen (Engine, Kontrolle, Referenz,
Datenbank, Zeiträume), Brett, Knöpfe: Status setzen (7 Stufen, Begründung, Zeitstempel), Kommentar, Kandidaten
vergleichen, Änderung vorschlagen, Variantenende kennzeichnen, Zeiträume vergleichen, Datenbank erneut (100 Züge),
Vorschläge & neue Fassung, Fassungen vergleichen; Referenzpartien und Engine-Nachanalyse aus Auftrag 5.
Bearbeitungsstand: `revision_state.json` im Datenordner (beim Öffnen fremder Berichte nur ergänzt, nie überschrieben).

## 10. Repertoireänderungen

`revision_changes.py`: Ersetzen (alter Zug wahlweise als Nebenvariante), Gegnerzug ergänzen, Variantenende
erweitern, redundante Variante zusammenführen (nur wenn jede Stellung anderswo vorkommt), Zugreihenfolge ändern
(nur bei gleicher Zielstellung; Fortsetzungen werden umgehängt), Kommentar. Nur **bestätigte** Vorschläge, alles
oder nichts, auf einer **Kopie**: Legalität, Rückimport, beabsichtigte vs. unbeabsichtigte Variantenverluste,
neue Zugumstellungen und Auswirkungen auf andere Kapitel; neue Datei `<Quelle>_revidiert_<Datum>.pgn` +
`.unterschied.md`; Original byte-gleich; die App-Repertoirebäume bleiben unberührt (Tests).
**Red-Team-Befunde:** (a) eine verlängerte Variante galt als »unbeabsichtigt verloren« — jetzt als »verlängert«
ausgewiesen; (b) neue Vorkommen bereits bekannter Stellungen wurden nicht als Zugumstellung erkannt — behoben.
**Nachgeschärft in `2b4b323`** (Abschnitt 15): eindeutige Kapitelzuordnung mit Prüfsummen statt »erstes passendes
Kapitel«; Zusammenführung prüft Zugübergänge und Anmerkungen statt nur Stellungen; abschließende Prüfung der
Gesamtabdeckung der ganzen Datei.

## 11. Export

Schema-Version **3** (`theory-export-v3.schema.json`): + `database_runs`, + `revision` (Befunde, Klassen, Prioritäten
mit Begründungen, Lücken, kritische Enden, Bearbeitungsstand/Entscheidungen/Kommentare, Kandidatenvergleiche,
Vorschläge, bestätigte Änderungen, Zeitraumvergleiche, Vollständigkeit). Versionen 1 und 2 werden gelesen und gegen
ihr Schema geprüft; Migration dokumentiert (Tests mit den echten Berichten aus Auftrag 4 und 5, Originale
byte-gleich). Neue CSV: `rev_findings`, `rev_reasons`, `rev_gaps`, `rev_log`, `rev_proposals`,
`rev_candidate_comparisons`, `db_period_comparison`. Menschenlesbar: `revisionsbericht.md` in jedem Export.
Prüfung (`export_schema.revision_problems`): ein Befund je Stellung, Priorität nachrechenbar, Klassen = Begründungen,
keine »keine Beanstandung« ohne Grundlage, bestätigte Änderungen = bestätigte Vorschläge, MultiPV = Kandidatenzahl.

## 12. Abschlussprüfung revidierter Fassungen

`revision_compare.compare_versions`: hinzugefügte/entfernte Varianten, geänderte Repertoirezüge, behobene/offene
Befunde, neue kritische Stellungen, Abdeckung vorher/nachher, Vollständigkeit. »Vollständig untersucht« nur bei
vollständiger Engine- UND Datenbankanalyse ohne J-Befunde; sonst »NICHT abschließend geprüft: …« (Tests mit
fehlender Datenbank und abgebrochener Analyse). Offene Befunde werden getrennt genannt.

## 13. Red-Team — Übersicht

| Prüfpunkt | Beleg |
|---|---|
| Gute relative Zugqualität bei schlechter Stellung | nur Klasse C, nicht B (Test) |
| Schlechte Erfolgsquote bei guter Engine / kleine Stichproben | 2-SE-Regel, Klasse I als Information, 20-Partien-Artefakt (1.Sa3) unterdrückt |
| Spielstärke-Verzerrung | Wertungsunterschiede getrennt ausgewiesen |
| Widersprüchliche Engine-Ergebnisse / Suchbedingungen | Klasse F; Kandidatenvergleich unter einheitlichen Bedingungen, Vergleichbarkeitshinweis |
| Unvollständige Datenbankantworten | Abdeckung, nicht zugeordnete Partien, Nachabfrage 100 |
| Bewusst abgeschlossene / kritische Enden | eigene Lückenarten, kritisch bleibt kritisch |
| Zugumstellungen / Mehrfachstellungen | Klasse K, Abdeckung durch Zugumstellung nur MIT eigener Fortsetzung |
| Verschachtelte Nebenvarianten, andere Kapitel | Änderungsprüfung meldet Auswirkungen auf andere Kapitel; seit `2b4b323` zusätzlich Zugübergangs- und Gesamtabdeckungsprüfung (Abschnitt 15) |
| Mattbewertungen | Klasse A »Mattbefund« (Test); J verdeckt nie dringend/matt (Abschnitt 15) |
| Gleichnamige Kapitel / veränderte Quelldatei | eindeutige Zuordnung oder Blockade (Abschnitt 15) |
| »Erledigt« vs. »angesehen« | vier getrennte Abschlussstufen (Abschnitt 15) |
| Analyseabbrüche | nie »keine Beanstandung«, »NICHT abschließend geprüft« |
| Export/Wiederherstellung/Rückwärtskompatibilität | Schema 1/2/3, Feld-für-Feld, Originale byte-gleich |
| Schutz der PGN-Dateien und Benutzerdaten | Byte-Vergleiche, Bäume unverändert, neue Dateien nie überschrieben |

## 14. Änderungen aus der Abnahme (29.–30.11.)

* **Theorieseite neu geordnet** (`b29cba0`): statt ~20 Knöpfen in vier Reihen eine Zeile mit den Arbeitsschritten
  ① Engine-Analyse · ② Meisterpraxis · ③ Befunde durchgehen, dazu Menüs »Bericht« (Export, Speichern, Öffnen,
  Fassungen vergleichen) und »Einstellungen« (Schwellen, Engine-Profile, Datenbank, Lichess-Token); alle Aktionen
  für die gewählte Stellung im Menü »Gewählte Stellung …« (auch per Rechtsklick). Keine Funktion entfernt.
* **Schritte farbig** (`5f1ff5b`): grün mit ✓ = erledigt, blau = als Nächstes, grau = noch nicht dran.
* **Handbuch Kap. 16 »Theorieanalyse«** (`246f744`, md + pdf, Bilder aus dem echten Revisionsbeispiel) und
  verständlichere Texte (Vorschläge in Klartext mit Zügen, Hinweis-Regeln als »Hinweis«, deutsche Quellenbezeichnungen).
* **Fenstergröße** passt auf den MacBook-Bildschirm (`55a42e8`).

## 15. Ergänzende Red-Team-Prüfung (30.11.) — Ergebnis

Vorgabe: nur nachgewiesene Mängel beheben, keine neuen Funktionen außerhalb der Korrekturen, volle Testsuite,
keine Produktionsfreigabe. Jeder Mangel wurde am **alten Stand** (`e7847cc` = Test-Bundle `246f744`) mit einem
konkreten Beispiel vorgeführt, dann in `2b4b323` korrigiert und als Regressionstest in `tests/test_redteam_a6.py`
(28 Tests) festgehalten. Ausführlich: Prüfpaket, Datei 4 (Red-Team-Prüfbericht, Teil 2).

| Nr. | Prüfpunkt | Ergebnis | Korrektur |
|---|---|---|---|
| 1 | Gleichnamige Kapitel (»Italienisch«, »Italienisch (2)«) | **Mangel:** Vorschlag landete im ersten Kapitel | Namen wie beim Import; nur eindeutige Zuordnung, sonst ausdrückliche Auswahl; keine automatische »erstes Kapitel«-Wahl |
| 2 | Zuordnung nach Änderung der Quelldatei | **Mangel:** eingefügtes Kapitel → Änderung im falschen Kapitel, trotzdem »ok« | Prüfsummen (SHA-256) von Datei und Kapitel; verschoben → gefunden; mehrdeutig/gelöscht → blockiert |
| 3 | Beabsichtigte Variantenverluste kapitelübergreifend | **Mangel:** nur Zugfolge, nicht Kapitel geprüft | auf das betroffene Kapitel beschränkt |
| 4 | Zusammenführung: Zugübergänge | **Mangel:** 2…e5 verschwand (Abdeckungsverlust) | Prüfung über (Stellung, Zug) inkl. Zug in die Variante |
| 5 | Zusammenführung: Kommentare/NAGs | **Mangel:** Anmerkung ging verloren | nur in der Variante vorhandene Anmerkungen blockieren |
| 6 | Wechselwirkung mehrerer Vorschläge | **Mangel:** 3.Lc4 nirgends mehr | Prüfung der Gesamtabdeckung der ganzen Datei; Verlust → keine neue Fassung |
| 7 | Zugumstellung mit anderem 50-Züge-Zähler | **Mangel:** 5 Gegnerzüge fälschlich »fehlend« | Abgleich ohne 50-Züge-Zähler; Cache unverändert |
| 8 | Klasse A »Taktischer Fehler« ab 300 cp | **Mangel:** »taktisch« ohne Nachweis | »Gravierender Bewertungsverlust / Mattbefund«; »taktisch belegt« nur mit Materialbeleg (≥ 2 Bauerneinheiten, letzter ruhiger Punkt der ersten 12 Halbzüge), sonst »keine taktische Ursache nachgewiesen« |
| 9 | Verdeckt Klasse J dringende/Mattbefunde? | **kein Mangel** (Test) | — |
| 10 | Abschlussstatus | **Mangel:** Schritt ③ grün schon beim Ansehen | vier getrennte Stufen (App, Export `revision.final_status`, Revisionsbericht); Nachweise `validations` |

**Wirkung auf das echte Weiß-Repertoire:** Prioritäten unverändert (13 dringend, 28 hoch, 124 untersuchen);
fehlende Gegnerzüge 228 → 223, durch Zugumstellung abgedeckt 21 → 26; der einzige A-Befund (Alapin 4…Lg4 5.Sf3)
lautet jetzt »taktisch belegt: verpasster Materialgewinn (4 Bauerneinheiten …)«. Abschlussstatus: ✓ Analyse
vollständig · ✗ 165 von 165 Befunden unentschieden · – Änderungen validiert (entfällt) · ✗ abschließend revidiert.

**C-Problematik (Prüfpunkt vom 29.11.):** geklärt — die vielen »dringenden« C-Befunde im Französisch- und
Caro-Kann-Vorstoß sind **echte Schwächen der PGN-Datei**, kein Programmfehler; Sichtweise Weiß/Schwarz unabhängig
nachgerechnet (Prüfbericht Teil 1, Abschnitt 2).

**Schema:** `theory-export-v3.schema.json` nur um **optionale** Felder ergänzt (`final_status`, `validations`,
Prüfsummen in Vorschlägen); bestehende v3-Exporte bleiben gültig.

## 16. Test-Bundle

`./build_app.sh` aus `e3be5c5` (Code identisch mit `2b4b323`): `codesign --verify --deep --strict` gültig;
Schema im Bundle identisch mit der Quelle; `--selftest` 14/14 Schritte bestanden (≈ 19 s). Bauvermerk
`e3be5c5…+dirty` — der Zusatz kommt nur vom absichtlich nicht eingecheckten Prüfpaket-Ordner (echte Daten),
nicht von Programmcode. Start mit Testdaten:
`OPENING_TRAINER_DATA_DIR=/tmp/ot-test "dist/Opening Trainer.app/Contents/MacOS/Opening Trainer"`.

## Testergebnisse

* **Simuliert (volle Suite, Endstand):** **858 bestanden**, 6 übersprungen (= opt-in echte Datenbanktests),
  0 fehlgeschlagen; zweimal vollständig gelaufen. Neu seit der ersten Fassung: `tests/test_redteam_a6.py` (28).
* **Real:** `OT_REAL_DB=1 … tests/*_real.py` (Stockfish 18 + Lichess-Datenbank) → **39/39 bestanden** (Endstand, erneut gelaufen am 30.11.; 7 Testdateien, u. a. `test_revision_real.py`).
* **Gebautes Programm:** Selbsttest 14/14 Schritte im Test-Bundle `e3be5c5`.

## Beispiel (echt) — vom Befund zur bestätigten Änderung

`docs/beispiel_revision_auftrag6/`: `Ablauf.md` (Schritt für Schritt), Original- und revidierte PGN,
`Unterschied_zur_Ausgangsfassung.md`, `Theorieanalyse_Revision_Ausgangsfassung/` und `…_NeueFassung/` (je
`bericht.json` Schema 3, alle CSV, `revisionsbericht.md`, Schemadatei, annotierte PGN), `Fassungsvergleich.json`,
`revision_state.json`. Ergebnis: Befund Alapin 5.Sf3 (A+B, dringend) → Referenzvergleich → Vorschlag 5.Dxg4 →
bestätigt → neue Fassung (Original unverändert) → erneute Analyse (vollständig, Datenbank vollständig) →
Fassungsvergleich: Befund behoben, 10 andere Befunde weiter offen, »vollständig untersucht«.
(Erzeugt am 29.11. mit dem Stand vor der ergänzenden Red-Team-Prüfung; der Ablauf gilt unverändert, seit `2b4b323`
kommen Prüfsummen im Vorschlag und die Abschlussstufen hinzu.)

## Verbleibende Risiken und Einschränkungen

* **Handabnahme der Oberfläche durch Achim steht aus** (Selbsttest prüft die Funktionen ohne Fenster).
* **Klasse D (fehlender Gegnerzug):** Text (»+110 cp für den Gegner« = Unterschied zur vorbereiteten Antwort, nicht
  Stellungsbewertung) und Stufe »dringend« teils überzeichnet. Verbesserungsvorschlag liegt vor, ist **kein
  nachgewiesener Fehler** und wartet auf Freigabe.
* **Taktik-Nachweis** ist bewusst konservativ (Material in den ersten 12 Halbzügen): eine **untere** Schranke, kein
  Gegenbeweis — spätere oder positionelle Folgen heißen »keine taktische Ursache nachgewiesen«.
* **Doppelte Engine-Analyse** von 26 Stellungspaaren (gleiche Stellung, anderer 50-Züge-Zähler): korrekt, nur
  doppelt; Cache-Schlüssel absichtlich unverändert.
* **Revisionsbericht (lesbar)** nennt in der Überschrift je Befund nur das erste Kapitel; alle Vorkommen stehen im
  K-Hinweis und vollständig im JSON. Kapitelzusammenfassung (Auftrag 4) und Revisionsprioritäten zählen Verschiedenes.
* **Regelwerk der Prioritäten** ist bewusst einfach und dokumentiert; Schwellen (300 cp, 2 Bauerneinheiten,
  5 Prozentpunkte, 2 SE, 50 Wertungspunkte) sind Festlegungen, keine Naturgesetze.
* **Kandidatenvergleich bei Tiefe 30 mit 1 Thread** dauert je Stellung ~1–3 Minuten.
* **Zugreihenfolge/Zusammenführung** bleiben bewusst eng gefasst; komplexere Umbauten bleiben Handarbeit.
* **Statistik:** Normalnäherung; Auswahlverzerrung wird ausgewiesen, nicht herausgerechnet.
* Keine neue KI/LLM-Anbindung, kein eigenes Schachprogramm, keine eigenmächtige Repertoireänderung (Abgrenzung erfüllt).

## Freigabestatus — was nur du entscheidest

1. Handabnahme im Test-Bundle (Testanleitung: Handbuch Kap. 16; neu prüfen: Zeile »Abschluss:«, Schritt ③ bleibt
   blau bis zur Entscheidung, ausdrückliche Kapitel-/Fundstellenwahl, Text des Alapin-A-Befunds).
2. Klasse D: Text/Stufe nachbessern — ja/nein.
3. Übernahme nach main, `git push` inkl. Tags `auftrag4-abgenommen` und `auftrag5-selbsttest`.
4. Ersetzen der installierten App in `/Applications`.
5. Veröffentlichung einer neuen Version (nur über `tools/release.sh`).
