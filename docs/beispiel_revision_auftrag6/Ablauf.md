# Beispiel-Revisionsvorgang (echte Engine, echte Meisterdaten)

Grundlage: Testrepertoire Weiß (`Testrepertoire_Weiss.pgn`), Theorieanalyse Stockfish 18 (Profil Theorie, Tiefe 22),
Lichess-Meisterdatenbank (gesamter Zeitraum). Alle Schritte unten wurden tatsächlich ausgeführt.

1. **Befund** — Sizilianisch - Alapin · 1.e4 1…c5 2.c3 2…d5 3.exd5 3…Qxd5 4.d4 4…Bg4: Klassen A, B, I,
   Priorität **Dringende Revision**. Begründungen:
   - [A · dringend] Nf3: Verlust 472 cp ≥ 300 cp gegenüber Qxg4
   - [B · dringend] Nf3: Zugqualität dringend (Verlust 472 cp, Grundlage root_moves)
   - [I · keine] keine Meisterpartien mit dieser Stellung — kein Praxisvergleich möglich
2. **Status** »In Untersuchung« (Zeitstempel im Bearbeitungsstand).
3. **Kandidatenvergleich** unter Referenzbedingungen (Tiefe 30, MultiPV 3,
   1 Thread, Hash 512 MB, Hash geleert, kein Zeitlimit,
   vollständig):
   - Qxg4: +4.63 (Tiefe 30; Herkunft engine_best, engine_multipv)
   - Ne2: +0.28 (Tiefe 30; Herkunft engine_multipv)
   - Nf3: +0.00 (Tiefe 30; Herkunft repertoire)
   Kommentar: Referenzvergleich bestätigt: 5.Dxg4 gewinnt den ungedeckten Läufer; 4…Lg4 kommt in der Meisterpraxis nicht vor (0 Partien).
4. **Vorschlag** »Repertoirezug ersetzen« 5.Sf3 → 5.Dxg4 (ohne alte Linie), Status »Änderung vorgeschlagen«;
   **bestätigt** (»Änderung bestätigt«).
5. **Datenbank-Zeiträume** nach 1.e4 c5 2.c3 (Gegner am Zug), Partien je Lauf: zeitraum_anfang-1999 11896 · historisch 39207 · historisch_moves100 39207 · zeitraum_2000-2009 12016 · zeitraum_2010-2019 8972 · zeitraum_2020-heute 6323
  - d5: 4257 (36 %) | 13023 (33 %) | 13023 (33 %) | 4046 (34 %) | 2780 (31 %) | 1940 (31 %)
  - Nf6: 4080 (34 %) | 17602 (45 %) | 17602 (45 %) | 5370 (45 %) | 4497 (50 %) | 3655 (58 %) → popularity_up 10.39, popularity_up 5.43, popularity_up 7.68
  - e6: 1425 (12 %) | 3082 (8 %) | 3082 (8 %) | 837 (7 %) | 535 (6 %) | 285 (5 %) → popularity_down -5.01
  - d6: 1172 (10 %) | 2765 (7 %) | 2765 (7 %) | 842 (7 %) | 599 (7 %) | 152 (2 %)
  - g6: 356 (3 %) | 1283 (3 %) | 1283 (3 %) | 466 (4 %) | 337 (4 %) | 124 (2 %)
   (überlappende Läufe »gesamt« und »100 Züge« werden gekennzeichnet, aber nicht für Veränderungen verglichen)
6. **Neue Fassung** `Testrepertoire_Weiss_revidiert_2026-11-29.pgn` (Original byte-gleich); Unterschied: `Unterschied_zur_Ausgangsfassung.md`.
7. **Erneute Analyse** der neuen Fassung: Stockfish (Profil Theorie) abgeschlossen, Datenbank complete.
8. **Fassungsvergleich**: vollständig untersucht, aber 10 Befund(e) weiter offen.
   Behoben: 1 · weiter offen: 10 · neue kritische Stellungen: 0 ·
   geänderte Repertoirezüge: [(['g1f3'], ['d1g4'])]

Integrierte Berichte (Schema 3, CSV, `revisionsbericht.md`): `Theorieanalyse_Revision_Ausgangsfassung/`,
`Theorieanalyse_Revision_NeueFassung/`; Fassungsvergleich: `Fassungsvergleich.json`; Bearbeitungsstand: `revision_state.json`.
