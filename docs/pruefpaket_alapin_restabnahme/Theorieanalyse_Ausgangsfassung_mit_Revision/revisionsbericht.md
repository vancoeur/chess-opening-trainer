# Revisionsbericht — Repertoire Weiß

Analyse 019bdbd7 vom 2026-11-30 18:28 · Programm 1.6.3 (Restabnahme, Commit 2fef2f8) (2fef2f8) · Engine Stockfish 18 · Profil theorie (Tiefe 22, MultiPV 3)

## Vollständigkeit

- Engine-Analyse: complete — 36/36 Stellungen vollständig, 0 unvollständig, 0 ungeprüft
- Datenbank: complete — ok 33, empty 2, failed 0, not_queried 0, from_cache 0, stale 0, limited 0, planned 35

## Abschlussstatus (vier getrennte Stufen)

1. Analyse vollständig durchgeführt: **✓ erfüllt**
2. Schachtheoretische Befunde vollständig bearbeitet: **✗ offen** — 10 von 11 Befund(en) ab »untersuchen« noch nicht entschieden
3. Repertoireänderungen vollständig validiert: **✓ erfüllt**
4. Repertoire abschließend revidiert: **✗ offen** — Stufe »Schachtheoretische Befunde vollständig bearbeitet« nicht erfüllt; 10 Befund(e) in der neuen Fassung weiter offen (nicht bewusst beibehalten)

## Befunde (11 mit Priorität)

Priorität = höchste ausgelöste Regel; Klassen A–K siehe unten. Alles sind Untersuchungsanlässe, keine automatischen Entscheidungen.

### Dringende Revision — Italienisch ueber Lc4 · 1.e4 1…e5 2.Bc4
Klassen: D (Fehlende relevante gegnerische Fortsetzung) · Status: Offen
- [D · dringend] fehlende Fortsetzung Nf6: relativ: +24 cp für Schwarz gegenüber der vorbereiteten Antwort Nc6 · absolut nach Nf6: +0.00 aus Sicht von Weiß (nach Nc6: +0.24) · Meisterpraxis: 8013 von 9627 Partien (83.2 %) · theoretische Gefährdung: gering · praktische Dringlichkeit: dringend (sehr häufig)

### Dringende Revision — Schaefermatt-Falle · 1.e4 1…e5 2.Qh5 2…Nc6 3.Bc4
Klassen: D (Fehlende relevante gegnerische Fortsetzung) · Status: Offen
- [D · dringend] fehlende Fortsetzung g6: relativ: keine belastbare Vergleichsbasis · absolut nach g6: -0.33 aus Sicht von Weiß · Meisterpraxis: 42 von 45 Partien (93.3 %) · theoretische Gefährdung: gering · praktische Dringlichkeit: dringend (sehr häufig) — Hinweis: Mattbewertung — relativer Vergleich in cp nicht möglich

### Dringende Revision — Sizilianisch - Alapin · 1.e4 1…c5 2.c3 2…d5 3.exd5 3…Qxd5 4.d4 4…Bg4
Klassen: A (Gravierender Bewertungsverlust / Mattbefund), B (Relativer Bewertungsverlust des Repertoirezugs), I (Unzureichende Datenbasis) · Status: Änderung bestätigt
- [A · dringend] Nf3: gravierender Bewertungsverlust 470 cp ≥ 300 cp gegenüber Qxg4 — taktisch belegt: verpasster Materialgewinn (3 Bauerneinheiten; Qxg4 Nc6 Qf3 Qe6+ Qe2 Qxe2+ …)
- [B · dringend] Nf3: Zugqualität dringend (Verlust 470 cp, Grundlage root_moves)
- [I · keine] keine Meisterpartien mit dieser Stellung — kein Praxisvergleich möglich
- Entscheidung 2026-11-30 18:36: offen → in_untersuchung — Alapin 5.Sf3 prüfen
- Entscheidung 2026-11-30 18:40: in_untersuchung → aenderung_vorgeschlagen — 5.Sf3 -> 5.Dxg4
- Entscheidung 2026-11-30 18:40: aenderung_vorgeschlagen → aenderung_bestaetigt — 5.Dxg4 übernommen
- Kommentar 2026-11-30 18:40: Referenzvergleich: 5.Dxg4 gewinnt den ungedeckten Läufer g4.

### Hohe Priorität — Italienisch - Giuoco Pianissimo · 1.e4 1…e5
Klassen: B (Relativer Bewertungsverlust des Repertoirezugs), K (Mehrfach vorkommende Stellung / Zugumstellung) · Status: Offen
- [B · hoch] Qh5: Zugqualität hoch (Verlust 69 cp, Grundlage root_moves)
- [K · keine] Stellung kommt 3× vor (Kapitel: Italienisch - Giuoco Pianissimo, Italienisch ueber Lc4, Schaefermatt-Falle)

### Hohe Priorität — Italienisch - Giuoco Pianissimo · 1.e4 1…e5 2.Nf3 2…Nc6 3.Bb5
Klassen: D (Fehlende relevante gegnerische Fortsetzung) · Status: Offen
- [D · hoch] fehlende Fortsetzung Nf6: relativ: +9 cp für Schwarz gegenüber der vorbereiteten Antwort a6 · absolut nach Nf6: +0.28 aus Sicht von Weiß (nach a6: +0.37) · Meisterpraxis: 35188 von 172668 Partien (20.4 %) · theoretische Gefährdung: gering · praktische Dringlichkeit: hoch (häufig)

### Hohe Priorität — Sizilianisch - Alapin · 1.e4 1…c5 2.c3
Klassen: D (Fehlende relevante gegnerische Fortsetzung) · Status: Offen
- [D · hoch] fehlende Fortsetzung Nf6: relativ: -3 cp für Schwarz gegenüber der vorbereiteten Antwort d5 · absolut nach Nf6: +0.24 aus Sicht von Weiß (nach d5: +0.21) · Meisterpraxis: 17602 von 39207 Partien (44.9 %) · theoretische Gefährdung: gering · praktische Dringlichkeit: hoch (häufig)
- [D · untersuchen] fehlende Fortsetzung e6: relativ: keine belastbare Vergleichsbasis · absolut: keine Engine-Bewertung · Meisterpraxis: 3082 von 39207 Partien (7.9 %) · theoretische Gefährdung: gering · praktische Dringlichkeit: untersuchen (gelegentlich) — Hinweis: keine Engine-Bewertung des fehlenden Zugs
- [D · untersuchen] fehlende Fortsetzung d6: relativ: keine belastbare Vergleichsbasis · absolut: keine Engine-Bewertung · Meisterpraxis: 2765 von 39207 Partien (7.1 %) · theoretische Gefährdung: gering · praktische Dringlichkeit: untersuchen (gelegentlich) — Hinweis: keine Engine-Bewertung des fehlenden Zugs

### Hohe Priorität — Sizilianisch - Alapin · 1.e4 1…c5 2.c3 2…d5 3.exd5 3…Qxd5 4.d4 4…Nf6 5.Nf3
Klassen: D (Fehlende relevante gegnerische Fortsetzung) · Status: Offen
- [D · hoch] fehlende Fortsetzung Bg4: relativ: -1 cp für Schwarz gegenüber der vorbereiteten Antwort e6 · absolut nach Bg4: +0.33 aus Sicht von Weiß (nach e6: +0.32) · Meisterpraxis: 2507 von 6385 Partien (39.3 %) · theoretische Gefährdung: gering · praktische Dringlichkeit: hoch (häufig)
- [D · untersuchen] fehlende Fortsetzung Nc6: relativ: +4 cp für Schwarz gegenüber der vorbereiteten Antwort e6 · absolut nach Nc6: +0.28 aus Sicht von Weiß (nach e6: +0.32) · Meisterpraxis: 742 von 6385 Partien (11.6 %) · theoretische Gefährdung: gering · praktische Dringlichkeit: untersuchen (gelegentlich)

### Untersuchen — Italienisch - Giuoco Pianissimo · 1.e4
Klassen: D (Fehlende relevante gegnerische Fortsetzung), K (Mehrfach vorkommende Stellung / Zugumstellung) · Status: Offen
- [D · untersuchen] fehlende Fortsetzung e6: relativ: keine belastbare Vergleichsbasis · absolut: keine Engine-Bewertung · Meisterpraxis: 158336 von 1368125 Partien (11.6 %) · theoretische Gefährdung: gering · praktische Dringlichkeit: untersuchen (gelegentlich) — Hinweis: keine Engine-Bewertung des fehlenden Zugs
- [D · untersuchen] fehlende Fortsetzung c6: relativ: -1 cp für Schwarz gegenüber der vorbereiteten Antwort e5 · absolut nach c6: +0.29 aus Sicht von Weiß (nach e5: +0.28) · Meisterpraxis: 111624 von 1368125 Partien (8.2 %) · theoretische Gefährdung: gering · praktische Dringlichkeit: untersuchen (gelegentlich)
- [K · keine] Stellung kommt 4× vor (Kapitel: Italienisch - Giuoco Pianissimo, Italienisch ueber Lc4, Schaefermatt-Falle, Sizilianisch - Alapin)

### Untersuchen — Italienisch - Giuoco Pianissimo · 1.e4 1…e5 2.Nf3
Klassen: D (Fehlende relevante gegnerische Fortsetzung) · Status: Offen
- [D · untersuchen] fehlende Fortsetzung Nf6: relativ: -16 cp für Schwarz gegenüber der vorbereiteten Antwort Nc6 · absolut nach Nf6: +0.44 aus Sicht von Weiß (nach Nc6: +0.28) · Meisterpraxis: 36196 von 307183 Partien (11.8 %) · theoretische Gefährdung: gering · praktische Dringlichkeit: untersuchen (gelegentlich)

### Untersuchen — Italienisch - Giuoco Pianissimo · 1.e4 1…e5 2.Nf3 2…Nc6 3.Bc4 3…Nf6 4.Ng5 4…d5 5.exd5
Klassen: D (Fehlende relevante gegnerische Fortsetzung) · Status: Offen
- [D · untersuchen] fehlende Fortsetzung b5: relativ: -42 cp für Schwarz gegenüber der vorbereiteten Antwort Na5 · absolut nach b5: +0.60 aus Sicht von Weiß (nach Na5: +0.18) · Meisterpraxis: 252 von 3510 Partien (7.2 %) · theoretische Gefährdung: gering · praktische Dringlichkeit: untersuchen (gelegentlich)

### Untersuchen — Sizilianisch - Alapin · 1.e4 1…c5 2.c3 2…d5 3.exd5 3…Qxd5 4.d4
Klassen: D (Fehlende relevante gegnerische Fortsetzung) · Status: Offen
- [D · untersuchen] fehlende Fortsetzung Nc6: relativ: -1 cp für Schwarz gegenüber der vorbereiteten Antwort Nf6 · absolut nach Nc6: +0.19 aus Sicht von Weiß (nach Nf6: +0.18) · Meisterpraxis: 2071 von 11817 Partien (17.5 %) · theoretische Gefährdung: gering · praktische Dringlichkeit: untersuchen (gelegentlich)
- [D · untersuchen] fehlende Fortsetzung e6: relativ: keine belastbare Vergleichsbasis · absolut: keine Engine-Bewertung · Meisterpraxis: 1533 von 11817 Partien (13.0 %) · theoretische Gefährdung: gering · praktische Dringlichkeit: untersuchen (gelegentlich) — Hinweis: keine Engine-Bewertung des fehlenden Zugs
- [D · untersuchen] fehlende Fortsetzung g6: relativ: keine belastbare Vergleichsbasis · absolut: keine Engine-Bewertung · Meisterpraxis: 1146 von 11817 Partien (9.7 %) · theoretische Gefährdung: gering · praktische Dringlichkeit: untersuchen (gelegentlich) — Hinweis: keine Engine-Bewertung des fehlenden Zugs

## Verbleibende Repertoirelücken (15)

- missing_in_variation: e6 relativ: keine belastbare Vergleichsbasis · absolut: keine Engine-Bewertung · Meisterpraxis: 158336 von 1368125 Partien (11.6 %) · theoretische Gefährdung: gering · praktische Dringlichkeit: untersuchen (gelegentlich) — Hinweis: keine Engine-Bewertung des fehlenden Zugs
- missing_in_variation: c6 relativ: -1 cp für Schwarz gegenüber der vorbereiteten Antwort e5 · absolut nach c6: +0.29 aus Sicht von Weiß (nach e5: +0.28) · Meisterpraxis: 111624 von 1368125 Partien (8.2 %) · theoretische Gefährdung: gering · praktische Dringlichkeit: untersuchen (gelegentlich)
- missing_in_variation: Nf6 relativ: -16 cp für Schwarz gegenüber der vorbereiteten Antwort Nc6 · absolut nach Nf6: +0.44 aus Sicht von Weiß (nach Nc6: +0.28) · Meisterpraxis: 36196 von 307183 Partien (11.8 %) · theoretische Gefährdung: gering · praktische Dringlichkeit: untersuchen (gelegentlich)
- missing_in_variation: b5 relativ: -42 cp für Schwarz gegenüber der vorbereiteten Antwort Na5 · absolut nach b5: +0.60 aus Sicht von Weiß (nach Na5: +0.18) · Meisterpraxis: 252 von 3510 Partien (7.2 %) · theoretische Gefährdung: gering · praktische Dringlichkeit: untersuchen (gelegentlich)
- missing_in_variation: Nf6 relativ: +9 cp für Schwarz gegenüber der vorbereiteten Antwort a6 · absolut nach Nf6: +0.28 aus Sicht von Weiß (nach a6: +0.37) · Meisterpraxis: 35188 von 172668 Partien (20.4 %) · theoretische Gefährdung: gering · praktische Dringlichkeit: hoch (häufig)
- missing_in_variation: Nf6 relativ: +24 cp für Schwarz gegenüber der vorbereiteten Antwort Nc6 · absolut nach Nf6: +0.00 aus Sicht von Weiß (nach Nc6: +0.24) · Meisterpraxis: 8013 von 9627 Partien (83.2 %) · theoretische Gefährdung: gering · praktische Dringlichkeit: dringend (sehr häufig)
- missing_in_variation: Nf6 relativ: -3 cp für Schwarz gegenüber der vorbereiteten Antwort d5 · absolut nach Nf6: +0.24 aus Sicht von Weiß (nach d5: +0.21) · Meisterpraxis: 17602 von 39207 Partien (44.9 %) · theoretische Gefährdung: gering · praktische Dringlichkeit: hoch (häufig)
- missing_in_variation: e6 relativ: keine belastbare Vergleichsbasis · absolut: keine Engine-Bewertung · Meisterpraxis: 3082 von 39207 Partien (7.9 %) · theoretische Gefährdung: gering · praktische Dringlichkeit: untersuchen (gelegentlich) — Hinweis: keine Engine-Bewertung des fehlenden Zugs
- missing_in_variation: d6 relativ: keine belastbare Vergleichsbasis · absolut: keine Engine-Bewertung · Meisterpraxis: 2765 von 39207 Partien (7.1 %) · theoretische Gefährdung: gering · praktische Dringlichkeit: untersuchen (gelegentlich) — Hinweis: keine Engine-Bewertung des fehlenden Zugs
- missing_in_variation: Nc6 relativ: -1 cp für Schwarz gegenüber der vorbereiteten Antwort Nf6 · absolut nach Nc6: +0.19 aus Sicht von Weiß (nach Nf6: +0.18) · Meisterpraxis: 2071 von 11817 Partien (17.5 %) · theoretische Gefährdung: gering · praktische Dringlichkeit: untersuchen (gelegentlich)
- missing_in_variation: e6 relativ: keine belastbare Vergleichsbasis · absolut: keine Engine-Bewertung · Meisterpraxis: 1533 von 11817 Partien (13.0 %) · theoretische Gefährdung: gering · praktische Dringlichkeit: untersuchen (gelegentlich) — Hinweis: keine Engine-Bewertung des fehlenden Zugs
- missing_in_variation: g6 relativ: keine belastbare Vergleichsbasis · absolut: keine Engine-Bewertung · Meisterpraxis: 1146 von 11817 Partien (9.7 %) · theoretische Gefährdung: gering · praktische Dringlichkeit: untersuchen (gelegentlich) — Hinweis: keine Engine-Bewertung des fehlenden Zugs
- missing_in_variation: Bg4 relativ: -1 cp für Schwarz gegenüber der vorbereiteten Antwort e6 · absolut nach Bg4: +0.33 aus Sicht von Weiß (nach e6: +0.32) · Meisterpraxis: 2507 von 6385 Partien (39.3 %) · theoretische Gefährdung: gering · praktische Dringlichkeit: hoch (häufig)
- missing_in_variation: Nc6 relativ: +4 cp für Schwarz gegenüber der vorbereiteten Antwort e6 · absolut nach Nc6: +0.28 aus Sicht von Weiß (nach e6: +0.32) · Meisterpraxis: 742 von 6385 Partien (11.6 %) · theoretische Gefährdung: gering · praktische Dringlichkeit: untersuchen (gelegentlich)
- missing_in_variation: g6 relativ: keine belastbare Vergleichsbasis · absolut nach g6: -0.33 aus Sicht von Weiß · Meisterpraxis: 42 von 45 Partien (93.3 %) · theoretische Gefährdung: gering · praktische Dringlichkeit: dringend (sehr häufig) — Hinweis: Mattbewertung — relativer Vergleich in cp nicht möglich

## Kritische Variantenenden (0)

- keine

## Kandidatenvergleiche (1)

- rn2kbnr/pp2pppp/8/2pq4/3P2b1/2P5/PP3PPP/RNBQKBNR w KQkq - 1 5 · Tiefe 30, MultiPV 3, 1 Thread, Hash 512 MB, Hash geleert True · vollständig
  - Qxg4: +4.63 (Tiefe 30; Herkunft —)
  - Ne2: +0.28 (Tiefe 30; Herkunft —)
  - Nf3: +0.00 (Tiefe 30; Herkunft —)

## Änderungsvorschläge (1)

- [bestätigt] Sizilianisch - Alapin: nach 3…Qxd5 4.d4 4…Bg4: 5.Nf3 → 5.Qxg4 (alter Zug wird entfernt) — Referenzvergleich: 5.Dxg4 gewinnt eine Figur

## Klassen

- A: Gravierender Bewertungsverlust / Mattbefund
- B: Relativer Bewertungsverlust des Repertoirezugs
- C: Absolut problematische Stellung
- D: Fehlende relevante gegnerische Fortsetzung
- E: Kritische Variantenendstellung
- F: Widersprüchliche Engine-Bewertungen
- G: Abweichung Meisterpraxis ⇔ Engine
- H: Veränderte Popularität
- I: Unzureichende Datenbasis
- J: Unvollständige oder fehlgeschlagene Analyse
- K: Mehrfach vorkommende Stellung / Zugumstellung

_Hinweis: Statistische Erfolgsquoten sind kein Beweis für Zugqualität; Prioritäten ordnen die Durchsicht. Das Programm ändert das Repertoire nicht selbst._
