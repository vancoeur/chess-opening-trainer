# Entwicklungs- und Red-Team-Prüfbericht: Entwicklungsauftrag 6 – Integrierte schachtheoretische Revision

Stand: 29.11.2026 · Worktree-Zweig `claude/program-interface-overview-b4216c` (baut auf main `58a39bd` auf) ·
**nicht** auf main, **nicht** gepusht · Produktionsversion in `/Applications` **unverändert** (Stand `027d6b3`, Auftrag 4).

## Commits und Tags

| Commit / Tag | Inhalt |
|---|---|
| `55a42e8` | (Abnahmerückmeldung Auftrag 5) Fenster passt wieder auf den MacBook-Bildschirm |
| `139dfec` + Tag `auftrag5-selbsttest` | Selbsttest des gebauten Programms (`--selftest`) — Restabnahme Auftrag 5 |
| `d51c1a6` | Kern: Statistik, Abdeckung, Datenbankläufe, Befundklassen/Prioritäten/Lücken, Bearbeitungsstand, Kandidatenvergleich, Änderungsvorschläge, Fassungsvergleich, Export Version 3 |
| `f70c24b` | Revisionsarbeitsplatz (Oberfläche) |
| `171f5f3` | Red-Team-Korrekturen (Zeitraumvergleich, Klasse I), Selbsttest erweitert, echtes Beispiel |
| `367a77c` | Oberfläche: Sortierung nach Priorität, Filterbreite, »&« im Knopf |
| (dieser Commit) | Bericht |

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
`reasons`): A (Matt verpasst/ins Matt → matt; Verlust ≥ 300 cp → dringend), B/C/E aus den vorhandenen Prioritäten,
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
| Verschachtelte Nebenvarianten, andere Kapitel | Änderungsprüfung meldet Auswirkungen auf andere Kapitel |
| Mattbewertungen | Klasse A »Mattbefund« (Test) |
| Analyseabbrüche | nie »keine Beanstandung«, »NICHT abschließend geprüft« |
| Export/Wiederherstellung/Rückwärtskompatibilität | Schema 1/2/3, Feld-für-Feld, Originale byte-gleich |
| Schutz der PGN-Dateien und Benutzerdaten | Byte-Vergleiche, Bäume unverändert, neue Dateien nie überschrieben |

## Testergebnisse

* **Simuliert (volle Suite):** 828 bestanden, 6 übersprungen (= opt-in echte Datenbanktests). Neu: `test_revision.py`
  (29), `test_theory_rev_ui.py` (8), Statistik/Abdeckung in `test_opening_db.py`.
* **Real:** `OT_REAL_DB=1 … tests/*_real.py` → **39/39** (Stockfish 18 + Lichess-Datenbank), darunter neu
  `test_revision_real.py` (Kandidatenvergleich mit echter Engine).
* **Gebautes Programm:** Selbsttest 14/14 Schritte im Bundle `367a77c`.

## Beispiel (echt) — vom Befund zur bestätigten Änderung

`docs/beispiel_revision_auftrag6/`: `Ablauf.md` (Schritt für Schritt), Original- und revidierte PGN,
`Unterschied_zur_Ausgangsfassung.md`, `Theorieanalyse_Revision_Ausgangsfassung/` und `…_NeueFassung/` (je
`bericht.json` Schema 3, alle CSV, `revisionsbericht.md`, Schemadatei, annotierte PGN), `Fassungsvergleich.json`,
`revision_state.json`. Ergebnis: Befund Alapin 5.Sf3 (A+B, dringend) → Referenzvergleich → Vorschlag 5.Dxg4 →
bestätigt → neue Fassung (Original unverändert) → erneute Analyse (vollständig, Datenbank vollständig) →
Fassungsvergleich: Befund behoben, 10 andere Befunde weiter offen, »vollständig untersucht«.

## Verbleibende Risiken und Einschränkungen

* **Handabnahme der neuen Oberfläche steht aus** (Selbsttest prüft die Funktionen ohne Fenster).
* **Regelwerk der Prioritäten** ist bewusst einfach und dokumentiert; Schwellen (300 cp für »taktisch«, 5 Prozentpunkte,
  2 SE, 50 Wertungspunkte) sind Festlegungen, keine Naturgesetze.
* **Kandidatenvergleich bei Tiefe 30 mit 1 Thread** dauert je Stellung ~1–3 Minuten.
* **Zugreihenfolge/Zusammenführung** sind bewusst eng gefasst (gleiche Zielstellung bzw. vollständige Redundanz);
  komplexere Umbauten bleiben Handarbeit.
* **Kapitelzuordnung** eines Vorschlags erfolgt über Zugfolge und Kapitelnamen der Quelldatei; bei mehreren
  gleichnamigen Kapiteln mit identischer Zugfolge wird das erste genommen.
* **Popularitätsänderungen** brauchen getrennte Zeiträume; überlappende Läufe werden nur gekennzeichnet.
* **Statistik:** Normalnäherung; Auswahlverzerrung (Spielstärke, Turnierart) wird ausgewiesen, nicht herausgerechnet.
* Keine neue KI/LLM-Anbindung, kein eigenes Schachprogramm, keine eigenmächtige Repertoireänderung (Abgrenzung erfüllt).
