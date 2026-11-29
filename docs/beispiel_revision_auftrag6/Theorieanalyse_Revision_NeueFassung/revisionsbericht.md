# Revisionsbericht — Repertoire Weiß

Analyse 3437ec8c vom 2026-11-29 21:47 · Programm 1.6.3 (f70c24b) · Engine Stockfish 18 · Profil theorie (Tiefe 22, MultiPV 3)

## Vollständigkeit

- Engine-Analyse: complete — 36/36 Stellungen vollständig, 0 unvollständig, 0 ungeprüft
- Datenbank: complete — ok 32, empty 3, failed 0, not_queried 0, from_cache 0, stale 0, limited 0, planned 35

## Befunde (10 mit Priorität)

Priorität = höchste ausgelöste Regel; Klassen A–K siehe unten. Alles sind Untersuchungsanlässe, keine automatischen Entscheidungen.

### Hohe Priorität — Italienisch - Giuoco Pianissimo · 1.e4 1…e5
Klassen: B (Relativer Bewertungsverlust des Repertoirezugs), K (Mehrfach vorkommende Stellung / Zugumstellung) · Status: Offen
- [B · hoch] Qh5: Zugqualität hoch (Verlust 70 cp, Grundlage root_moves)
- [K · keine] Stellung kommt 3× vor (Kapitel: Italienisch - Giuoco Pianissimo, Italienisch ueber Lc4, Schaefermatt-Falle)

### Untersuchen — Italienisch - Giuoco Pianissimo · 1.e4
Klassen: D (Fehlende relevante gegnerische Fortsetzung), K (Mehrfach vorkommende Stellung / Zugumstellung) · Status: Offen
- [D · untersuchen] fehlende Fortsetzung e6: Meisterpraxis: frequent, 158336 Partien (11.6 %)
- [D · untersuchen] fehlende Fortsetzung c6: Meisterpraxis: frequent, 111624 Partien (8.2 %)
- [K · keine] Stellung kommt 4× vor (Kapitel: Italienisch - Giuoco Pianissimo, Italienisch ueber Lc4, Schaefermatt-Falle, Sizilianisch - Alapin)

### Untersuchen — Italienisch - Giuoco Pianissimo · 1.e4 1…e5 2.Nf3
Klassen: D (Fehlende relevante gegnerische Fortsetzung) · Status: Offen
- [D · untersuchen] fehlende Fortsetzung Nf6: Meisterpraxis: frequent, 36196 Partien (11.8 %)

### Untersuchen — Italienisch - Giuoco Pianissimo · 1.e4 1…e5 2.Nf3 2…Nc6 3.Bc4 3…Nf6 4.Ng5 4…d5 5.exd5
Klassen: D (Fehlende relevante gegnerische Fortsetzung) · Status: Offen
- [D · untersuchen] fehlende Fortsetzung b5: Meisterpraxis: frequent, 252 Partien (7.2 %)

### Untersuchen — Italienisch - Giuoco Pianissimo · 1.e4 1…e5 2.Nf3 2…Nc6 3.Bb5
Klassen: D (Fehlende relevante gegnerische Fortsetzung) · Status: Offen
- [D · untersuchen] fehlende Fortsetzung Nf6: Meisterpraxis: frequent, 35188 Partien (20.4 %)

### Untersuchen — Italienisch ueber Lc4 · 1.e4 1…e5 2.Bc4
Klassen: D (Fehlende relevante gegnerische Fortsetzung) · Status: Offen
- [D · untersuchen] fehlende Fortsetzung Nf6: Meisterpraxis: frequent, 8013 Partien (83.2 %)

### Untersuchen — Schaefermatt-Falle · 1.e4 1…e5 2.Qh5 2…Nc6 3.Bc4
Klassen: D (Fehlende relevante gegnerische Fortsetzung) · Status: Offen
- [D · untersuchen] fehlende Fortsetzung g6: Meisterpraxis: frequent, 42 Partien (93.3 %)

### Untersuchen — Sizilianisch - Alapin · 1.e4 1…c5 2.c3
Klassen: D (Fehlende relevante gegnerische Fortsetzung) · Status: Offen
- [D · untersuchen] fehlende Fortsetzung Nf6: Meisterpraxis: frequent, 17602 Partien (44.9 %)
- [D · untersuchen] fehlende Fortsetzung e6: Meisterpraxis: frequent, 3082 Partien (7.9 %)
- [D · untersuchen] fehlende Fortsetzung d6: Meisterpraxis: frequent, 2765 Partien (7.1 %)

### Untersuchen — Sizilianisch - Alapin · 1.e4 1…c5 2.c3 2…d5 3.exd5 3…Qxd5 4.d4
Klassen: D (Fehlende relevante gegnerische Fortsetzung) · Status: Offen
- [D · untersuchen] fehlende Fortsetzung Nc6: Meisterpraxis: frequent, 2071 Partien (17.5 %)
- [D · untersuchen] fehlende Fortsetzung e6: Meisterpraxis: frequent, 1533 Partien (13.0 %)
- [D · untersuchen] fehlende Fortsetzung g6: Meisterpraxis: frequent, 1146 Partien (9.7 %)

### Untersuchen — Sizilianisch - Alapin · 1.e4 1…c5 2.c3 2…d5 3.exd5 3…Qxd5 4.d4 4…Nf6 5.Nf3
Klassen: D (Fehlende relevante gegnerische Fortsetzung) · Status: Offen
- [D · untersuchen] fehlende Fortsetzung Bg4: Meisterpraxis: frequent, 2507 Partien (39.3 %)
- [D · untersuchen] fehlende Fortsetzung Nc6: Meisterpraxis: frequent, 742 Partien (11.6 %)

## Verbleibende Repertoirelücken (15)

- missing_in_variation: e6 Meisterpraxis: frequent, 158336 Partien (11.6 %)
- missing_in_variation: c6 Meisterpraxis: frequent, 111624 Partien (8.2 %)
- missing_in_variation: Nf6 Meisterpraxis: frequent, 36196 Partien (11.8 %)
- missing_in_variation: b5 Meisterpraxis: frequent, 252 Partien (7.2 %)
- missing_in_variation: Nf6 Meisterpraxis: frequent, 35188 Partien (20.4 %)
- missing_in_variation: Nf6 Meisterpraxis: frequent, 8013 Partien (83.2 %)
- missing_in_variation: Nf6 Meisterpraxis: frequent, 17602 Partien (44.9 %)
- missing_in_variation: e6 Meisterpraxis: frequent, 3082 Partien (7.9 %)
- missing_in_variation: d6 Meisterpraxis: frequent, 2765 Partien (7.1 %)
- missing_in_variation: Nc6 Meisterpraxis: frequent, 2071 Partien (17.5 %)
- missing_in_variation: e6 Meisterpraxis: frequent, 1533 Partien (13.0 %)
- missing_in_variation: g6 Meisterpraxis: frequent, 1146 Partien (9.7 %)
- missing_in_variation: Bg4 Meisterpraxis: frequent, 2507 Partien (39.3 %)
- missing_in_variation: Nc6 Meisterpraxis: frequent, 742 Partien (11.6 %)
- missing_in_variation: g6 Meisterpraxis: frequent, 42 Partien (93.3 %)

## Kritische Variantenenden (0)

- keine

## Kandidatenvergleiche (1)

- rn2kbnr/pp2pppp/8/2pq4/3P2b1/2P5/PP3PPP/RNBQKBNR w KQkq - 1 5 · Tiefe 30, MultiPV 3, 1 Thread, Hash 512 MB, Hash geleert True · vollständig
  - Qxg4: +4.63 (Tiefe 30; Herkunft engine_best, engine_multipv)
  - Ne2: +0.28 (Tiefe 30; Herkunft engine_multipv)
  - Nf3: +0.00 (Tiefe 30; Herkunft repertoire)

## Änderungsvorschläge (1)

- [bestaetigt] replace_move · Sizilianisch - Alapin · e2e4 c7c5 c2c3 d7d5 e4d5 d8d5 d2d4 c8g4 · {"old_uci": "g1f3", "new_uci": "d1g4", "line_uci": [], "keep_old": false} — 5.Dxg4 gewinnt eine Figur (Referenzvergleich)

## Klassen

- A: Taktischer Fehler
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
