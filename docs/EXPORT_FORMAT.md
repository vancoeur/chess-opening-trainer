# Theorieanalyse – Exportformate (Auftrag 4)

Ein Export legt **immer einen neuen Ordner** an (`Theorieanalyse_<Farbe>_<Datum>_<Uhrzeit>`,
bei unvollständigen Läufen mit Zusatz `_UNVOLLSTAENDIG`; gibt es den Namen schon:
` (2)`, ` (3)` …). Vorhandene Dateien werden nie überschrieben. Inhalt:

| Datei | Zweck |
|---|---|
| `bericht.json` | **maßgebliches Austauschformat** (vollständig, versioniert); zugleich Speicherformat („Bericht öffnen …“) |
| `own_moves.csv` | eigene Repertoirezüge |
| `opponent_positions.csv` | gegnerische Stellungen / fehlende Untersuchungskandidaten |
| `endpoints.csv` | Variantenendstellungen |
| `chapter_summary.csv` | Kennzahlen je Kapitel |
| `metadata.csv` | Metadaten und Analysezustand (Schlüssel/Wert) |
| `<Quelldatei>_annotiert.pgn` | annotierte Kopie je PGN-Quelldatei (Quelle bleibt unverändert) |

Gemeinsame Regeln:

* **Bewertungen immer aus Weiß-Sicht.** Centibauern und Matt sind getrennte Typen.
* **Verlust (`loss_cp`)** ist aus Sicht der ziehenden Partei (immer ≥ 0 = schlechter als der beste Zug).
* **Nachteil (`disadvantage_cp`)** ist aus Sicht der Repertoirefarbe (positiv = Repertoirefarbe steht schlechter,
  negativ = sie steht besser). Bei Matt-Bewertungen `null`/leer.
* **Prioritäten** (`keine`, `untersuchen`, `hoch`, `dringend`, `matt`) ordnen die Durchsicht; sie lehnen
  keinen Zug und keine Variante ab.
  * relativ (Zugqualität, Verlust gegenüber dem besten Enginezug): Standard < 30 / 30–59 / 60–99 / ab 100 cp
  * absolut (Stellungsqualität, Nachteil der Repertoirefarbe): Standard < 50 / 50–99 / 100–149 / ab 150 cp;
    erzwungenes gegnerisches Matt = `matt`
  * Die tatsächlich verwendeten Schwellen stehen in `metadata.thresholds`.
* **Fehlende gegnerische Fortsetzungen** sind *Untersuchungskandidaten*, keine festgestellten Lücken.

## 1. `bericht.json` (Schema `opening-trainer-theory-export`, Version 1)

```text
schema, schema_version
metadata
  program {name, version, git_commit}     git_commit "+dirty" = mit ungespeicherten Änderungen gebaut
  analysis_id                             zufällige ID je Lauf
  exported_at, analysis_started_at, analysis_finished_at   ISO-8601 mit Zeitzone
  pgn_sources [{file, path, sha256}]      SHA-256 zum Startzeitpunkt der Analyse
  repertoire_color                        "white" | "black"
  chapters [..]                           ausgewählte Kapitel
  engine {name, author, version, path, binary_sha256, networks, options, fingerprint}
  nnue {EvalFile, EvalFileSmall}          "embedded:<netz>" oder "sha256:<hash>" externer Netze
  profile_key, profile {key, depth, multipv, threads, hash_mb, time_limit_s, clear_hash}
  search {depth_requested, multipv_requested, time_limit_s, threads, hash_mb, clear_hash, mode}
  compare_same_conditions                 Kontrollsuche für kritische Züge an/aus
  thresholds {relative{investigate,high,urgent}, absolute{investigate,high,urgent}}
  analysis_mode                           "position" (stellungsbezogen) | "history" (historienbezogen)
status
  state            "complete" | "incomplete" | "cancelled" | "failed"
  state_internal   interner Zustand (abgeschlossen / abgeschlossen_unvollständig / abgebrochen / fehlgeschlagen)
  is_complete      true nur bei "complete"
  positions_planned, positions_complete, positions_incomplete, positions_unchecked
  occurrences      Fundstellen vor dem Zusammenlegen identischer Stellungen
  cache_hits, runtime_s, pgn_validation {released, strict, …}, message
chapter_summary [..]                      siehe Abschnitt 5
positions [..]                            je EINDEUTIGE Stellung
  position_key, fen, to_move, kinds[own|opp|end], status complete|incomplete|unchecked,
  from_cache, reached_depth, occurrences[{chapter, path, move_number, kind, moves[uci]}]
own_moves [..]                            je Fundstelle eines eigenen Zuges
  position_key, fen (vor dem Zug), chapter, path, occurrences[..] (alle Fundstellen der Stellung),
  move_number, mover, repertoire_move{uci,san}, best_move{uci,san}, best_eval, repertoire_move_eval,
  candidates[{rank, move_uci, move_san, eval, pv_uci[], pv_san[], depth, seldepth}]
  relative_quality {loss_cp, verdict, priority}
  absolute_quality {eval_after_move, disadvantage_cp, priority}
  reached_depth, search{…, repertoire_move_in_same_search}
  control_search {best_move_eval, repertoire_move_eval, loss_cp, verdict, conditions} | null
  complete
opponent_positions [..]                   je eindeutige gegnerische Stellung
  …, strongest[candidates], existing_replies[{san, eval}],
  missing_candidates[{move_uci, move_san, eval, pv_san, diff_cp_for_opponent, forces_mate, priority, note}],
  relative_priority, absolute_quality{eval_best_play, disadvantage_cp, priority}, reached_depth, complete
endpoints [..]                            je Fundstelle eines Variantenendes
  …, to_move, eval, best_move_san, pv_san[], terminal (checkmate|stalemate|null),
  absolute_quality{disadvantage_cp, priority}, reached_depth, complete
reference_analyses [..]                   gezielte Nachanalysen (Referenzprofil)
  position_key, fen, chapter, path, repertoire_move{uci,san}|null, analysed_at, profile,
  engine_fingerprint, candidates[..], control_search{…}|null, previous{…früheres Ergebnis…}, complete
```

**Bewertung (`eval`)**: `{"type":"cp","cp_white":35}` oder `{"type":"mate","mate_white":-3}`
(positiv = Weiß setzt matt in N; `0` = Matt steht bereits auf dem Brett, dann zusätzlich `"winner"`).

`verdict`: `ok` · `ungenau` · `patzer` (= Fehler) · `matt_verpasst` · `ins_matt`.

## 2. CSV-Tabellen

UTF-8 **mit BOM** (damit Excel/Numbers Umlaute richtig zeigen), Trennzeichen **Komma**, Anführungszeichen
nach RFC 4180, erste Zeile = Spaltennamen. Wahrheitswerte `true`/`false`, fehlende Werte leer.
Jede Bewertung steht in drei Spalten: `<name>_type` (`cp`|`mate`), `<name>_cp_white`, `<name>_mate_white` –
genau eine der beiden Wertspalten ist gefüllt.

### `own_moves.csv`
`chapter, path, move_number, mover, position_key, fen, occurrences (Anzahl Fundstellen),
repertoire_move_san, repertoire_move_uci, best_move_san, best_move_uci,
best_eval_type, best_eval_cp_white, best_eval_mate_white,
move_eval_type, move_eval_cp_white, move_eval_mate_white,
relative_loss_cp, relative_verdict, relative_priority,
absolute_disadvantage_cp, absolute_priority, reached_depth,
same_search, control_loss_cp, control_verdict, best_pv_san, complete`

### `opponent_positions.csv`
`chapter, path, move_number, mover, position_key, fen, occurrences,
existing_replies ("Zug (Bewertung) | …"), missing_candidates ("Zug (Bewertung) | …"), missing_count,
relative_priority, strongest_san, best_play_eval_type, best_play_eval_cp_white, best_play_eval_mate_white,
absolute_disadvantage_cp, absolute_priority, reached_depth, complete`

### `endpoints.csv`
`chapter, path, move_number, to_move, position_key, fen, occurrences,
eval_type, eval_cp_white, eval_mate_white, terminal, best_move_san, pv_san,
absolute_disadvantage_cp, absolute_priority, reached_depth, complete`

### `chapter_summary.csv`
siehe Abschnitt 5; `critical_endpoints` als „Pfad (Bewertung, Priorität) | …“.

### `metadata.csv`
Spalten `key, value`; die Schlüssel sind die Pfade aus `bericht.json` (`metadata.engine.version`,
`status.state` …); Listen als JSON-Text.

## 3. Annotierte PGN

* Neue Datei je Quelldatei; die Quelle wird nur gelesen (geprüft per Byte-Vergleich).
* Erhalten: alle Kapitel (Partien) und Kopfzeilen, alle Haupt- und Nebenvarianten in ihrer Reihenfolge,
  vorhandene Kommentare (auch vor Varianten) und NAGs. Es werden **keine Züge oder Varianten eingefügt**
  und keine Repertoirezüge geändert. Fehlende Kopfzeilen der Pflicht-Sieben (Site, Date …) ergänzt
  python-chess beim Schreiben normgerecht mit `?`.
* Je analysierter Stellung wird an den Kommentar hinter dem Zug, der zu ihr führt, ein Block angehängt,
  der immer in einer eigenen Zeile mit `OT-Analyse:` beginnt:
  `{ vorhandener Kommentar`↵`OT-Analyse: <Aussagen> [%eval 0.35] [%depth 22] }`
  * `[%eval]` = Stellungsbewertung aus Weiß-Sicht in Bauern (Matt `#3` / `#-3`; Matt auf dem Brett `#0`/`#-0`),
    `[%depth]` = tatsächlich erreichte Suchtiefe.
  * Aussagen (nur bei Befund ab „untersuchen“): kritischer Repertoirezug (Verlust, bester Zug,
    Kontrollsuche, Stellungsqualität danach), Untersuchungskandidaten des Gegners, Stellungsqualität bei
    bestem Gegenspiel, Variantenende mit Fortsetzung, „Analyse unvollständig / nicht durchgeführt“.
  * Die Bewertung der Startstellung steht im Kommentar vor dem ersten Zug.
* Nach dem Schreiben wird die Datei mit python-chess neu eingelesen und Kapitel für Kapitel mit dem
  Original verglichen (Züge, Variantenreihenfolge, NAGs, Kommentare ohne `OT-Analyse`-Block, Kopfzeilen).
  Das Ergebnis meldet der Export-Dialog.
* Wurde die Quelldatei seit der Analyse verändert (SHA-256 abweichend), wird **keine** annotierte PGN
  erzeugt (Hinweis im Dialog).

## 4. Speicherung

„Bericht speichern …“ schreibt `bericht.json`-Format in eine frei gewählte Datei; existiert sie, wird unter
` (2)` usw. gespeichert. Unvollständige Berichte sind über `status.state` / `is_complete` und den Dateinamen
gekennzeichnet. „Bericht öffnen …“ lädt einen gespeicherten Bericht (auch für Export und Referenzanalyse).
PGN-Dateien, Repertoirebäume, Trainingsdaten und Lernstatistiken werden dabei nicht angefasst.

## 5. Kapitelzusammenfassung

`chapter, positions_unique (eindeutige Stellungen im Kapitel), occurrences (Fundstellen inkl. Wiederholungen),
positions_complete, completeness_pct, own_moves, own_moves_investigate (relativ ≥ untersuchen),
relative_high, relative_urgent, absolute_problems (absolut ≥ untersuchen über eigene Züge,
Gegnerstellungen, Variantenenden), absolute_high, absolute_urgent, mate_findings,
opponent_positions_with_missing, missing_opponent_candidates, critical_endpoints (bis zu 3)`.
Eine Stellung, die in mehreren Kapiteln vorkommt, zählt in jedem dieser Kapitel; die Summe der
`positions_unique` kann daher größer sein als die Zahl eindeutiger Stellungen des Laufs.
