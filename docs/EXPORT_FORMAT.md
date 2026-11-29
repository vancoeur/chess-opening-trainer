# Theorieanalyse – Exportformate (Auftrag 4)

Ein Export legt **immer einen neuen Ordner** an (`Theorieanalyse_<Farbe>_<Datum>_<Uhrzeit>`,
bei unvollständigen Läufen mit Zusatz `_UNVOLLSTAENDIG`; gibt es den Namen schon:
` (2)`, ` (3)` …). Vorhandene Dateien werden nie überschrieben. Inhalt:

| Datei | Zweck |
|---|---|
| `bericht.json` | **maßgebliches Austauschformat** (vollständig, versioniert); zugleich Speicherformat („Bericht öffnen …“) |
| `theory-export-v1.schema.json` | maschinenlesbares JSON-Schema (Draft 2020-12) zum Nachprüfen |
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

Maschinenlesbares Schema: `opening_trainer/data/theory-export-v1.schema.json` (liegt jedem Export bei).
Jeder Export und jedes Speichern wird automatisch geprüft (`opening_trainer/export_schema.py`):
1. **Schema** (Struktur, Typen, Aufzählungen, Muster für UCI/SHA-256/Analyse-ID, Matt mit Gewinner),
2. **Konsistenz**: `vollständig + unvollständig + ungeprüft = geplant = Anzahl positions`; Statuszähler =
   Anzahl Stellungen je Status; `cache_hits` = Stellungen aus dem Cache (nur vollständige);
   `occurrences` = Summe der Fundstellen; Zustand passt zu den Zählern (`complete` ⇒ nichts unvollständig/ungeprüft,
   `incomplete` ⇒ unvollständige, aber keine ungeprüften, `cancelled` ⇒ ungeprüfte vorhanden),
3. **referenzielle Integrität**: jede `position_key` in eigenen Zügen, Gegnerstellungen, Variantenenden und
   Referenzanalysen existiert in `positions`; keine Ergebnisse zu ungeprüften Stellungen; eigene Züge /
   Gegnerstellungen / Variantenenden entsprechen genau den Fundstellen der geprüften Stellungen; FEN und
   Fundstellen stimmen überein; Kapitelzusammenfassung stimmt mit der Stellungsliste überein;
   historienbezogen: `history_hash` passt zur Stellungskennung.
Das Ergebnis meldet der Export-/Speichern-Dialog („✓ Schema- und Konsistenzprüfung bestanden“).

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
  evaluation_basis_legend {…}             Erklärung der Werte von evaluation_basis / role
status
  state            "complete" | "incomplete" | "cancelled" | "failed"
  state_internal   interner Zustand (abgeschlossen / abgeschlossen_unvollständig / abgebrochen / fehlgeschlagen)
  is_complete      true nur bei "complete"
  positions_planned, positions_complete, positions_incomplete, positions_unchecked
  occurrences      Fundstellen vor dem Zusammenlegen identischer Stellungen
  cache_hits, runtime_s, pgn_validation {released, strict, …}, message
chapter_summary [..]                      siehe Abschnitt 5
positions [..]                            je EINDEUTIGE Stellung
  position_key, fen, to_move, root_fen, history_uci[], history_hash (SHA-256 über "root_fen|uci uci …"),
  kinds[own|opp|end], status complete|incomplete|unchecked, from_cache, reached_depth,
  occurrences[{chapter, path, move_number, kind, moves[uci], history_uci[]}]
  status complete = MultiPV-Suche UND alle Zusatzsuchen (root_moves) in voller Tiefe
own_moves [..]                            je Fundstelle eines eigenen Zuges
  position_key, fen (vor dem Zug), chapter, path, occurrences[..] (alle Fundstellen der Stellung),
  move_number, mover, repertoire_move{uci,san}, best_move{uci,san}, best_eval, repertoire_move_eval,
  candidates[{rank, move_uci, move_san, eval, pv_uci[], pv_san[], depth, seldepth}]
  relative_quality {loss_cp, verdict, priority}
  absolute_quality {eval_after_move, disadvantage_cp, priority}
  reached_depth, search{…, repertoire_move_in_same_search}
  evaluation_basis   "multipv" | "root_moves"  ← Grundlage der endgültigen Bewertung UND beider Prioritäten
  control_search {best_move_eval, repertoire_move_eval, loss_cp, verdict, role:"control_only", conditions} | null
  complete, root_fen, history_uci[] (Weg dieser Fundstelle)
opponent_positions [..]                   je eindeutige gegnerische Stellung
  …, strongest[candidates], existing_replies[{san, eval}],
  missing_candidates[{move_uci, move_san, eval, pv_san, diff_cp_for_opponent, forces_mate, priority, note}],
  existing_replies[].evaluation_basis "multipv" | "root_moves"
  relative_priority, absolute_quality{eval_best_play, disadvantage_cp, priority},
  evaluation_basis "multipv" | "terminal", also_in[] (weitere Gegner-Fundstellen), reached_depth, complete,
  root_fen, history_uci[]
endpoints [..]                            je Fundstelle eines Variantenendes
  …, to_move, eval, best_move_san, pv_san[], terminal (checkmate|stalemate|null),
  absolute_quality{disadvantage_cp, priority}, evaluation_basis "multipv" | "terminal",
  reached_depth, complete, root_fen, history_uci[]
reference_analyses [..]                   gezielte Nachanalysen (Referenzprofil)
  position_key, fen, chapter, path, repertoire_move{uci,san}|null, analysed_at, profile,
  engine_fingerprint, candidates[..], control_search{…}|null, previous{…früheres Ergebnis…}, complete,
  role:"supplementary", analysis_mode, root_fen, history_uci[]
```

**Analysegrundlage.** Die endgültige Bewertung und BEIDE Prüfprioritäten einer Zeile stammen immer aus
`evaluation_basis`: `multipv` (Kandidat der MultiPV-Suche der Stellung) oder `root_moves` (Repertoirezug lag
außerhalb der MultiPV-Kandidaten und wurde gesondert bewertet). Die **gemeinsame Kontrollsuche**
(`control_search.role = "control_only"`) ist nur Gegenprobe; die **Referenzanalyse** (`role = "supplementary"`)
ist eine spätere Ergänzung. Beide ändern keine Priorität des Laufs.

**Historienbezogene Reproduzierbarkeit.** Jede Stellung lässt sich aus `root_fen` + `history_uci`
nachspielen; historienbezogen ist die Stellungskennung `<EPD> hmc<n> hist:<erste 16 Zeichen von history_hash>`.

**Bewertung (`eval`)**: `{"type":"cp","cp_white":35}` oder `{"type":"mate","mate_white":-3,"winner":"black"}`
(positiv = Weiß setzt matt in N; `0` = Matt steht bereits auf dem Brett). `winner` steht bei Matt **immer** dabei.

`verdict`: `ok` · `ungenau` · `patzer` (= Fehler) · `matt_verpasst` · `ins_matt`.

## 2. CSV-Tabellen

UTF-8 **mit BOM** (damit Excel/Numbers Umlaute richtig zeigen), Trennzeichen **Komma**, Anführungszeichen
nach RFC 4180, erste Zeile = Spaltennamen. Wahrheitswerte `true`/`false`, fehlende Werte leer.
Jede Bewertung steht in vier Spalten: `<name>_type` (`cp`|`mate`), `<name>_cp_white`, `<name>_mate_white`,
`<name>_mate_winner` (`white`|`black`, nur bei Matt – eindeutig auch bei `mate_white = 0`). Genau eine der
beiden Wertspalten ist gefüllt. Zusätzlich: `evaluation_basis`, `history_uci` (Weg der Fundstelle, Leerzeichen-getrennt).

### `own_moves.csv`
`chapter, path, move_number, mover, position_key, fen, occurrences (Anzahl Fundstellen),
repertoire_move_san, repertoire_move_uci, best_move_san, best_move_uci,
best_eval_type, best_eval_cp_white, best_eval_mate_white, best_eval_mate_winner,
move_eval_type, move_eval_cp_white, move_eval_mate_white, move_eval_mate_winner,
relative_loss_cp, relative_verdict, relative_priority,
absolute_disadvantage_cp, absolute_priority, reached_depth,
evaluation_basis, same_search, control_loss_cp, control_verdict, best_pv_san, complete, history_uci`

### `opponent_positions.csv`
`chapter, path, move_number, mover, position_key, fen, occurrences,
existing_replies ("Zug (Bewertung) | …"), missing_candidates ("Zug (Bewertung) | …"), missing_count,
relative_priority, strongest_san, best_play_eval_type, best_play_eval_cp_white, best_play_eval_mate_white,
best_play_eval_mate_winner, absolute_disadvantage_cp, absolute_priority, evaluation_basis, reached_depth,
complete, history_uci`

### `endpoints.csv`
`chapter, path, move_number, to_move, position_key, fen, occurrences,
eval_type, eval_cp_white, eval_mate_white, eval_mate_winner, terminal, best_move_san, pv_san,
absolute_disadvantage_cp, absolute_priority, evaluation_basis, reached_depth, complete, history_uci`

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
* Je analysierter Stellung wird an den Kommentar hinter dem Zug, der zu ihr führt, **eine** Zeile angehängt,
  die immer mit `OT-Analyse [Lauf <erste 8 Zeichen der analysis_id>, <Engine>]:` beginnt:
  `{ vorhandener Kommentar`↵`OT-Analyse [Lauf 1a2b3c4d, Stockfish 18]: <Aussagen> [%eval 0.35] [%depth 22] }`
  Über die Lauf-ID ist jede Bewertung eindeutig dem `bericht.json` (`metadata.analysis_id`) zuzuordnen.
* **Vorhandene Annotationen** (z. B. `[%eval]`, `[%depth]`, `[%clk]` aus Lichess/ChessBase) bleiben unverändert
  und vorne im Kommentar. Enthält ein Kommentar bereits `[%eval]` oder `[%depth]`, schreibt OT seine Werte
  dort als `[%ot_eval …]` / `[%ot_depth …]` — Standard-Leser lesen weiterhin die vorhandene Angabe, es gibt
  nie zwei konkurrierende `[%eval]` in einem Kommentar.
* **Erneuter Export / mehrfache Analyse:** OT-Zeilen früherer Exporte (auch im alten Format `OT-Analyse:`)
  werden in der Kopie **ersetzt**, nie verdoppelt; je Kommentar höchstens eine OT-Zeile. Dieselbe Analyse
  zweimal exportiert ergibt byte-gleiche Dateien. Die Quelldatei mit den alten Zeilen bleibt unverändert.
  * `[%eval]` = Stellungsbewertung aus Weiß-Sicht in Bauern (Matt `#3` / `#-3`; Matt auf dem Brett `#0`/`#-0`),
    `[%depth]` = tatsächlich erreichte Suchtiefe.
  * Aussagen (nur bei Befund ab „untersuchen“): kritischer Repertoirezug (Verlust, bester Zug,
    Kontrollsuche, Stellungsqualität danach), Untersuchungskandidaten des Gegners, Stellungsqualität bei
    bestem Gegenspiel, Variantenende mit Fortsetzung, „Analyse unvollständig / nicht durchgeführt“.
  * Die Bewertung der Startstellung steht im Kommentar vor dem ersten Zug.
* Nach dem Schreiben wird die Datei mit python-chess neu eingelesen und Kapitel für Kapitel mit dem
  Original verglichen (Züge, Variantenreihenfolge, NAGs, Kommentare ohne OT-Zeilen, Kommentare vor Varianten,
  Kopfzeilen) und geprüft, dass kein Kommentar mehr als eine OT-Zeile hat. Das Ergebnis meldet der Export-Dialog.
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
