# Korrekturbericht: Finale Restabnahme Auftrag 6

Stand 30.11.2026 · Grundlage: Programmstand `e3be5c5`, Entwicklungsbericht Auftrag 6, Red-Team-Prüfbericht ·
**Programmstand nach der Korrektur: Commit `2fef2f8`** (Arbeitszweig `claude/program-interface-overview-b4216c`, lokal) ·
Test-Bundle aus `2fef2f8` gebaut · **nicht** auf main, **nicht** gepusht, `/Applications` **unverändert**.

Bearbeitet wurden ausschließlich die fünf Restpunkte. Die anerkannten Korrekturen (Kapitelidentifikation,
Zusammenführung, Zugumstellung, Klasse A, Abschlusslogik) wurden nicht neu implementiert.

## 1. Klasse D — fehlende gegnerische Fortsetzungen

Jeder fehlende Gegnerzug weist jetzt **getrennt** aus (Text und Export `revision.gaps[].assessment`):

| Angabe | Bedeutung |
|---|---|
| relativ | Bewertungsgewinn des fehlenden Zugs gegenüber der **stärksten vorbereiteten** gegnerischen Fortsetzung (Sicht des Gegners, cp) |
| absolut | Stellung nach dem fehlenden Zug **aus Sicht der Repertoirefarbe** (dazu der Wert nach der vorbereiteten Antwort) |
| Meisterpraxis | Partien mit dem Zug / Partien in der Stellung, Anteil |
| theoretische Gefährdung | höhere aus absoluter Stufe (50/100/150 cp) und relativer Stufe (30/60/100 cp, **höchstens »hoch«**) — »dringend« nur, wenn die Stellung danach auch **absolut** schlecht ist; Matt gegen die Repertoirefarbe = Mattbefund |
| praktische Dringlichkeit | sehr häufig (≥ 50 %) = dringend · häufig (≥ 20 %) = hoch · ab Häufigkeitsschwelle (5 %) = untersuchen; bei weniger als 20 Partien in der Stellung höchstens »untersuchen« |

Priorität = höhere von Gefährdung und Dringlichkeit (mindestens »untersuchen«). Ein sehr häufiger fehlender Zug ist
damit auch bei günstiger eigener Stellung eine **dringende Vorbereitungslücke**. Fehlt eine Grundlage (keine
Engine-Bewertung des Zugs, keine bewertete vorbereitete Antwort, Mattbewertung, keine Meisterdaten, zu kleine
Stichprobe), steht das ausdrücklich da (»relativ: keine belastbare Vergleichsbasis«, `basis_missing`).

Beispiel (echtes Weiß-Repertoire, Philidor): *dxe5 · relativ: +110 cp für Schwarz gegenüber der vorbereiteten Antwort
Nxe5 · absolut nach dxe5: +0.96 aus Sicht von Weiß (nach Nxe5: +2.06) · Meisterpraxis: 142 von 148 Partien (95.9 %) ·
theoretische Gefährdung: hoch · praktische Dringlichkeit: dringend (sehr häufig).*

**Wirkung auf das Weiß-Repertoire** (gleiche Analysedaten, nur neue Regel):

| Priorität | vorher | nachher |
|---|---|---|
| Dringende Revision | 13 | **33** |
| Hohe Priorität | 28 | 61 |
| Untersuchen | 124 | 71 |
| Keine Beanstandung | 459 | 459 |

Fast alle neuen »dringend« sind gegnerische Hauptzüge (≥ 50 % der Meisterpartien) ohne vorbereitete Antwort; 3 Befunde
sinken von »dringend« auf »hoch«, z. B. Französisch 11…Scxd4 (relativ +212 cp, absolut 0.00, nur 12 Partien). Von
223 fehlenden Gegnerzügen tragen 65 einen ausdrücklichen Hinweis auf fehlende Grundlage.

## 2. Sicherheit veränderter Quelldateien

| Lage | Verhalten |
|---|---|
| Datei unverändert | wie bisher (Index + Name + Zugfolge müssen passen) |
| Datei verändert, Kapitel **inhaltlich unverändert** (nur verschoben) | wird über die Kapitel-Prüfsumme gefunden — **unverändert beibehalten** |
| Datei verändert, **Zielkapitel inhaltlich verändert**, Name eindeutig | **blockiert, bis ausdrücklich erneut bestätigt**; die App fragt beim Erzeugen der neuen Fassung (»Ja, auf verändertes Kapitel anwenden« / »Nein, blockiert lassen«, vorgewählt Nein) |
| erneut bestätigt | gilt nur für genau diesen Kapitelinhalt (`chapter_reconfirmed_sha256`, Zeitpunkt, Name); ändert sich das Kapitel wieder, wird erneut gefragt |
| alter Vorschlag ohne Fingerabdruck | ebenfalls nur nach erneuter Bestätigung |

Nebenbefund dabei: Der eingebaute Selbsttest legte seinen Vorschlag ohne Fingerabdruck an und wäre mit der neuen Regel
im gebauten Programm gescheitert — er legt ihn jetzt wie die App mit Fingerabdruck an.

## 3. Abschließende Referenzanalyse

**C-Befunde** (Stockfish 18 aus dem Bundle · Tiefe 30 · MultiPV 3 · Threads 1 · Hash 512 MB · Clear Hash vor jeder
Suche · kein Cache): **alle 7 C-Befunde mit gleicher Stufe bestätigt**, alle Suchen vollständig, Abweichung zum
Bericht höchstens 0,10 Bauern, Vorzeichen überall gleich.

| Stellung | Bericht | Referenz (T30) | Stufe |
|---|---|---|---|
| Französisch 9.O-O | −1.35 | −1.42 | hoch ✓ |
| Französisch nach 9.O-O (bestes Gegenspiel 9…c4) | −1.38 | −1.46 | hoch ✓ |
| Französisch 10.Te1 | −1.26 | −1.31 | hoch ✓ |
| Caro-Kann 9.Sxf5 | −1.02 | −1.00 | hoch ✓ |
| Caro-Kann nach 9.Sxf5 (bestes Gegenspiel) | −0.99 | −0.92 | untersuchen ✓ |
| Caro-Kann 10.Ld3 | −2.27 | −2.25 | dringend ✓ |
| Skandinavisch 11.Se5 | −1.72 | −1.82 | dringend ✓ |

**Sichtweise** (echter TheoryRunner, echter Stockfish 18, Referenzbedingungen, Tiefe 18 als reine Logikprüfung):
Weiß- und Schwarz-Repertoire, jeweils mit Weiß **und** Schwarz am Zug — **17 von 17 Stellungen stimmig**; schlechte
eigene Züge (Schwarz 2…f6?, 3…fxe5?; Weiß 4.Sxe5?) werden aus Sicht der jeweiligen Repertoirefarbe erkannt.
Zusätzlich automatische Tests: beide Farben × beide Seiten am Zug × fünf Bewertungen.

**Schwellenwerte:** Der Red-Team-Prüfbericht nannte fälschlich »relativ 30/100/300« — korrigiert auf **30/60/100 cp**,
wie im Analyseexport (`metadata.thresholds`); 300 cp ist nur die Grenze der Klasse A. Das Handbuch nennt die
Standardwerte jetzt ausdrücklich (relativ 30/60/100, absolut 50/100/150, Klasse A ab 300 cp). Ein Test sichert ab,
dass die dokumentierten Werte den Programmwerten entsprechen.

## 4. Externe Abschlussnachweise — Alapin-Prüfpaket

`docs/pruefpaket_alapin_restabnahme/` (Testrepertoire, keine privaten Daten), erzeugt mit **echtem Stockfish 18 und
echter Lichess-Meisterdatenbank**:

* ursprüngliche PGN (byte-gleich, nach dem Lauf unverändert) · revidierte PGN (5.Sf3 → 5.Dxg4) · Unterschied
* `Fassungsvergleich.json`: Befund behoben, keine neuen kritischen Stellungen, vollständig untersucht
* `Theorieanalyse_Ausgangsfassung_mit_Revision/bericht.json`: bestätigte Änderung, Nachweise `new_version` +
  `version_comparison`, Abschlussstufe **»Änderungen validiert« erfüllt**
* `theory-export-v3.schema.json` (identisch mit dem Programm); beide Exporte mit `jsonschema` gültig
* Kandidatenvergleich (Tiefe 30, vollständig): 5.Dxg4 +4.63 · 5.Se2 +0.28 · 5.Sf3 ±0.00

**Wiederherstellung nach Neustart:** Bearbeitungsstand neu geladen und Bericht neu geöffnet → Bearbeitungsstand,
bestätigte Änderung, Nachweise und Abschlussstufen **identisch**; zusätzlich automatischer Test mit zwei getrennten
Programmfenstern (`test_revision_state_with_validation_survives_program_restart`).

## 5. Abschluss

| Prüfung | Ergebnis |
|---|---|
| Volle Testsuite | **881 bestanden**, 6 übersprungen (opt-in echte Datenbanktests), 0 fehlgeschlagen |
| Echte Integrationstests (Stockfish 18 + Lichess) | **39/39** bestanden |
| Neue Tests | `tests/test_restabnahme_a6.py` (20), in `tests/test_redteam_a6.py` +3 |
| Test-Bundle | gebaut aus `2fef2f8`, `codesign --verify --deep --strict` gültig, Schema im Bundle identisch, neue Funktionen im Bundle nachgewiesen |
| Selbsttest im gebauten Programm | **14/14** (18,7 s) |
| Lichess-Token | in keiner erzeugten Datei |

Bauvermerk `2fef2f8…+dirty`: nur wegen nicht eingecheckter Dokumente zum Bauzeitpunkt (Handbuch-PDF, Prüfpakete);
Programmcode = `2fef2f8`.

Geänderte Dateien (Code): `opening_trainer/revision.py`, `revision_changes.py`, `selftest.py`,
`data/theory-export-v3.schema.json` (nur optionale Felder), `qt_app/theory_rev_ui.py`; Doku: Handbuch (md + pdf),
`EXPORT_FORMAT.md`.

## Verbleibende Einschränkungen

* **Häufigkeitsgrenzen 50 % / 20 %** für die praktische Dringlichkeit sind eine Festlegung, keine Naturgröße; sie
  erhöhen die Zahl »dringender« Befunde im Weiß-Repertoire von 13 auf 33. Bitte bei der Abnahme bestätigen oder
  andere Grenzen nennen.
* **Taktik-Nachweis** (Klasse A) bleibt eine untere Schranke; beim Alapin-Fund schwankt die belegte Materialdifferenz
  je nach Suche zwischen 3 und 4 Bauerneinheiten (Engine nicht deterministisch über Läufe), das Urteil bleibt gleich.
* **Sichtweisen-Prüfung** mit echter Engine bei Tiefe 18 (Logik), nicht 30; die C-Befunde selbst bei Tiefe 30.
* **Handbuch-Bilder** wurden nicht neu erzeugt (sie zeigen den Alapin-Befund, keinen Klasse-D-Text); der Handbuchtext ist aktualisiert.
* Klassen-D-Angaben stehen im Text in englischer Kurznotation (N, B, Q), wie alle Analysetexte.
* Handabnahme der Oberfläche im Test-Bundle durch Achim steht aus.

## Freigabe — nur durch Achim

Übernahme nach main · `git push` (inkl. Tags `auftrag4-abgenommen`, `auftrag5-selbsttest`) · Ersetzen der
installierten App in `/Applications` · Veröffentlichung (nur über `tools/release.sh`).
