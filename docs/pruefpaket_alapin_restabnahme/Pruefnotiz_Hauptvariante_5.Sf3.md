# Prüfnotiz: Hauptvariante 5.Sf3 (g1f3) — zweimal O-O-O

Stand 30.11.2026 · Gegenstand: `4_bericht.json`, `revision.candidate_comparisons[0].results`, Kandidat 5.Sf3.

## Ergebnis

**Kein Fehler.** Die Hauptvariante ist ab der Ausgangs-FEN vollständig legal nachspielbar (25 Halbzüge). Die beiden
O-O-O stammen von **verschiedenen Seiten**: der erste von **Schwarz** (11…O-O-O), der zweite von **Weiß** (15.O-O-O).
`pv_san` ist eine reine Halbzug-Liste ohne Zugnummern, abwechselnd beginnend mit Weiß; deshalb ist die Zuordnung
zur Seite dort nicht unmittelbar sichtbar.

Ausgangs-FEN: `rn2kbnr/pp2pppp/8/2pq4/3P2b1/2P5/PP3PPP/RNBQKBNR w KQkq - 1 5`

Mit Zugnummern:

> 5.Sf3 Lxf3 6.Dxf3 Dxf3 7.gxf3 cxd4 8.cxd4 Sc6 9.Sc3 e6 10.d5 exd5 11.Sxd5 **O-O-O** 12.Lh3+ Kb8 13.Lf4+ Ld6
> 14.Le3 Lxh2 15.**O-O-O** Ld6 16.Sc3 Lc7 17.Sd5

| Halbzug | Zug | Seite | König | Voraussetzungen erfüllt |
|---|---|---|---|---|
| 14 | 11…O-O-O | Schwarz | e8 → c8 | König/Ta8 unbewegt; b8 (Sc6), c8 (Lg4…f3), d8 (Dd5…f3) frei; kein Schach, kein bedrohtes Durchgangsfeld |
| 21 | 15.O-O-O | Weiß | e1 → c1 | König/Ta1 unbewegt; b1 (Sc3), c1 (Lf4…e3), d1 (Dxf3) frei; kein Schach, kein bedrohtes Durchgangsfeld |

UCI (wie die Engine sie liefert): `… c3d5 e8c8 f1h3 c8b8 c1f4 f8d6 f4e3 d6h2 e1c1 h2d6 d5c3 d6c7 c3d5`

## Untersuchte Stellen

| Stelle | Befund |
|---|---|
| Engine-Rohdaten | Stockfish liefert UCI; die Rochaden sind `e8c8` (Schwarz) und `e1c1` (Weiß) — aus der SAN eindeutig zurückgewonnen |
| SAN-Konvertierung (`engine_analysis._pv_san`) | spielt jeden Zug auf einem Brett nach und übernimmt nur legale Züge; jeder SAN-Zug stimmt mit der Neuberechnung überein |
| Speicherung (`revision_state.json`) | Zugfolge identisch mit dem Export |
| Exporterzeugung (`bericht.json`) | Zugfolge identisch mit dem Bearbeitungsstand; alle drei Kandidaten (5.Dxg4, 5.Se2, 5.Sf3) vollständig legal |

## Regressionstest

Kein Programmcode geändert. Die konkrete Linie ist als Regressionstest festgehalten
(`tests/test_restabnahme_a6.py`):

* `test_castling_in_pv_is_converted_for_the_side_to_move`: Engine-UCI → SAN; 11…O-O-O Schwarz, 15.O-O-O Weiß;
* `test_exported_candidate_pvs_of_the_alapin_package_replay_legally`: jede exportierte Hauptvariante im Prüfpaket
  ist legal nachspielbar und identisch mit dem gespeicherten Bearbeitungsstand.

Volle Testsuite danach: 883 bestanden, 6 übersprungen, 0 fehlgeschlagen.
