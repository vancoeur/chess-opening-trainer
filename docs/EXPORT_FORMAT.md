# Theorieanalyse – Exportformate (Auftrag 4, erweitert in Auftrag 5 und 6)

Ein Export legt **immer einen neuen Ordner** an (`Theorieanalyse_<Farbe>_<Datum>_<Uhrzeit>`,
bei unvollständigen Läufen mit Zusatz `_UNVOLLSTAENDIG`; gibt es den Namen schon:
` (2)`, ` (3)` …). Vorhandene Dateien werden nie überschrieben. Inhalt:

| Datei | Zweck |
|---|---|
| `bericht.json` | **maßgebliches Austauschformat** (vollständig, versioniert); zugleich Speicherformat („Bericht öffnen …“) |
| `theory-export-v3.schema.json` | maschinenlesbares JSON-Schema (Draft 2020-12) zum Nachprüfen (aktuelle Version 3) |
| `revisionsbericht.md` | menschenlesbarer Revisionsbericht (Befunde, Begründungen, Entscheidungen, Lücken, Vorschläge) |
| `rev_*.csv`, `db_period_comparison.csv` | Revisionstabellen, siehe Abschnitt 7 |
| `db_*.csv` | Datenbanktabellen (nur wenn eine Datenbankabfrage zum Bericht gehört), siehe Abschnitt 6 |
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


## 6. Schema-Version 2 (Auftrag 5): Datenbank und Widersprüche

**Versionen.** Neue Exporte haben `schema_version: 2` (Schema `theory-export-v2.schema.json`). Berichte der
Version 1 (`theory-export-v1.schema.json`) werden weiterhin geöffnet und gegen ihr eigenes Schema geprüft.
**Migration 1 → 2:** beim Öffnen unverändert übernommen; `database` = `null`; `own_moves[].conflicts` wird
(abgeleitet) beim nächsten Export berechnet. Speichern/Exportieren schreibt immer eine NEUE Datei der Version 2 —
die Datei der Version 1 bleibt byte-gleich. Engine-Ergebnisse ändern sich durch die Migration nicht (Test).

**`own_moves[].conflicts`** — Kennzeichnung widersprüchlicher Ergebnisse, nichts wird verändert:
`{kind: "priority_mismatch" | "best_move_mismatch", between: ["original", "control_search" | "reference[i]"],
original, other, original_loss_cp?, other_loss_cp?}`.

**`database`** — `null` oder:
```text
source            "masters" (Meisterdatenbank, primär) | "lichess" (Lichess-Spielerdatenbank, getrennt)
source_label, api ("https://explorer.lichess.org"), api_doc
profile {key, source, since, until, moves, top_games, speeds[], ratings[]}   tatsächlich verwendete Abfrage
settings {modern_since, recent_years, practice_ratings, practice_speeds, moves, top_games,
          freq_threshold_pct, min_games, stale_days}
started_at, finished_at, message
state   "complete" | "incomplete" (einzelne Abfragen fehlgeschlagen) | "cancelled" | "stopped_rate_limit"
counts  {planned, ok, empty, failed, not_queried, from_cache, stale, limited}
positions[]  je eindeutige Stellung:
  position_key, fen, status "ok" | "empty" | "failed" | "not_queried", fetched_at, from_cache, stale,
  params (vollständige Abfrage), error {kind network|timeout|http|rate_limited|auth|invalid_response, message,
  http_status} | null, games_total, white, draws, black, score_white, score_black, returned_games,
  list_limited, opening {eco,name}|null,
  moves[] {uci, san, games, white, draws, black, frequency, score_white, score_black, average_rating,
           engine_eval, engine_basis}
  reference_games[] {id, source, uci, white{name,rating,title}, black{…}, year, month, winner, result,
           pgn_url, page_url: null, event: null, unavailable[]}
own_comparisons[]   Repertoirezug ⇔ Meisterpraxis ⇔ Engine (Häufigkeit, Erfolgsquote, Stichprobe, Flags)
opponent_missing[]  fehlende gegnerische Fortsetzungen mit classification
supplemental[]      ergänzende Stockfish-Bewertungen (basis "db_supplemental_root_moves")
```
Regeln:
* **Erfolgsquote** = (Siege + ½ Remis) / Partien, je Farbe; `frequency` = Partien des Zuges / Partien der Stellung.
* `games_total` (alle Partien der Stellung) ≠ `returned_games` (Summe der zurückgegebenen Fortsetzungen):
  `list_limited` = die API lieferte so viele Züge wie angefragt (`params.moves`), weitere können fehlen;
  `uncovered_games` = Partien ohne zurückgegebene Fortsetzung (den Grund nennt die API nicht).
* **Fehlgeschlagen / nicht abgefragt** haben **keine Zahlen** (`games_total = null`, `moves = []`) — sie sind nie
  „keine Meisterpraxis“. `empty` = erfolgreiche Abfrage ohne Partien.
* `stale` = älter als `settings.stale_days` (Abrufzeitpunkt `fetched_at`).
* `engine_basis`: `multipv` / `root_moves` (aus der Theorieanalyse) oder `db_supplemental_root_moves`
  (ergänzende Datenbank-Nachanalyse) oder `null` (keine Bewertung vorhanden).
* `classification`: `frequent` (≥ Häufigkeitsschwelle), `rare`, `engine_critical` (Engine-Kandidat mit
  Priorität ≥ untersuchen bzw. ≥ 30 cp besser für den Gegner als seine beste vorhandene Antwort),
  `frequent_and_engine_critical`, `insufficient_data` (< Mindestpartien). Engine-kritische Züge erscheinen
  auch dann, wenn die Datenbank sie nicht liefert (`in_database_list: false`). Alles sind
  Untersuchungskandidaten, keine bestätigten Lücken.
* Flags in `own_comparisons`: `position_not_in_database`, `repertoire_move_not_in_returned_list[_list_limited]`,
  `repertoire_move_small_sample`, `most_played_differs_from_engine_best`, `most_played_equals_engine_best`,
  `repertoire_move_is_most_played`, `practice_and_engine_disagree` (Erfolgsquote und Engine ordnen zwei Züge
  mit ausreichender Stichprobe gegenläufig, ab 30 cp Engine-Unterschied; der Unterschied der Erfolgsquote muss
  mindestens 3 Prozentpunkte UND etwa zwei Standardfehler betragen — kleine Stichproben lösen ihn nicht aus). Sie beschreiben, sie bewerten nicht.
* Referenzpartien: genau die API-Angaben. `event` und `page_url` liefert die API nicht (`null`, in
  `unavailable` begründet); das Turnier steht nur in der PGN über `pgn_url` (nur Meisterpartien dokumentiert).
* Prüfung (`export_schema.database_problems`): Zähler je Status, Partien = W+R+S, Erfolgsquoten nachgerechnet,
  Status-Logik (ok ⇒ Partien, leer ⇒ keine, fehlgeschlagen ⇒ Fehlerangabe, keine Zahlen ohne Erfolg),
  Summe der Fortsetzungen ≤ Partien, Abrufzeitpunkt, bekannte Stellungskennungen, **keine Vermischung der Quellen**.

### CSV-Tabellen der Datenbank (UTF-8 mit BOM, Komma; Prozentangaben 0–100)

* `db_positions.csv`: `source, position_key, fen, status, error_kind, error_message, fetched_at, from_cache, stale, games_total, white, draws, black, score_white, score_black, returned_games, list_limited, moves_returned, reference_games, opening_eco, opening_name, since, until, moves_param, top_games_param, speeds, ratings`
* `db_moves.csv`: `source, position_key, fen, uci, san, games, frequency, white, draws, black, score_white, score_black, average_rating, engine_eval_type, engine_eval_cp_white, engine_eval_mate_white, engine_eval_mate_winner, engine_basis`
* `db_comparisons.csv`: `source, chapter, path, position_key, repertoire_move, db_status, position_games, repertoire_games, repertoire_frequency, repertoire_score_mover, repertoire_small_sample, most_played, most_played_games, alternatives, flags, list_limited`
* `db_missing.csv`: `source, chapter, path, position_key, db_status, position_games, san, uci, classification, games, frequency, score_opponent, in_database_list, small_sample, engine_diff_cp_for_opponent, engine_basis, engine_eval_type, engine_eval_cp_white, engine_eval_mate_white, engine_eval_mate_winner, note`
* `db_reference_games.csv`: `source, position_key, game_id, uci, white_name, white_title, white_rating, black_name, black_title, black_rating, year, month, result, pgn_url, page_url, event, unavailable`
* `db_supplemental.csv`: `position_key, fen, move_uci, san, eval_type, eval_cp_white, eval_mate_white, eval_mate_winner, depth, complete, basis, reason, analysed_at, profile_key, engine_fingerprint`

In `db_reference_games.csv` stehen `event` und `page_url` immer als „nicht verfügbar“.


## 7. Schema-Version 3 (Auftrag 6): Revision, Datenbankläufe, Statistik

**Versionen und Migration.** Neue Exporte: `schema_version: 3` (`theory-export-v3.schema.json`). Versionen 1 und 2
werden weiterhin gelesen und gegen ihr eigenes Schema geprüft. Migration 2 → 3: `database_runs = []`,
`revision` wird aus den (unveränderten) Ergebnissen abgeleitet, ohne Bearbeitungsstand. Alte Dateien bleiben
byte-gleich; Speichern/Export schreibt neue Dateien.

**Statistik (Abschnitt 2 des Auftrags).** Ergebniswerte je Partie x ∈ {1, ½, 0} aus Sicht der ziehenden Seite.
Erfolgsquote s = (Siege + ½·Remis)/n · Varianz σ² = (Siege + ¼·Remis)/n − s² · Standardfehler SE = √(σ²/n) ·
95-%-Intervall s ± 1,96·SE · SE einer Differenz zweier Züge √(σ²₁/n₁ + σ²₂/n₂). Voraussetzungen: unabhängige
Partien, Normalnäherung (bei < 20 Partien nur grob). Getrennt ausgewiesen: **Unsicherheit** (`uncertainty`
{se, ci95, variance}), **Stichprobe** (`games`, `small_sample`), **Auswahl/Spielstärke**
(`selection_bias.rating_differences` ab 50 Punkten Unterschied der Durchschnittswertung). Keine Erfolgsquote wird als
Beweis für Zugqualität verwendet.

**Abdeckung.** Je Datenbankstellung `coverage` (Anteil der Partien mit zurückgegebener Fortsetzung, 0–1),
`uncovered_games` (nicht zugeordnete Partien — NICHT als ausgelassene Fortsetzungen gedeutet), `list_limited`.

**`database_runs`** — weitere Läufe in derselben Form wie `database`, zusätzlich `run_id`, `scope` (null = alle
Stellungen, sonst die gezielt abgefragten), `purpose` (`full` | `requery_limit` | `period_comparison`). Ein neuer
Volllauf ersetzt `database`; der vorherige wandert unverändert nach `database_runs`.

**`revision`**:
```text
rules {tactical_loss_cp, priorities[], classes[], note}
findings[]   je Stellung genau einer:
  id (= position_key), fen, to_move, occurrences[], classes [A…K], class_labels[], priority, priority_label,
  insufficient_data, analysis_complete, reasons[{cls, priority, text, source{kind, chapter, path, move…}}],
  status, status_label, decisions[{at, from, to, reason}], comments[{at, text}]
gaps[] / remaining_gaps[] / critical_ends[]   (fehlende Gegnerzüge: gaps[].assessment = Klasse-D-Einzelangaben: relative_gain_cp_for_opponent,
          prepared_best, eval_after_for_repertoire_cp, eval_after_mate_for_repertoire, eval_after_prepared_for_repertoire_cp,
          repertoire_color, engine_basis, master_games, master_position_games, master_frequency, master_db_status,
          small_sample, theoretical_risk, practical_urgency, basis_missing[])
  kind missing_in_variation | covered_by_transposition | transposition_without_continuation |
       critical_end | deliberate_end | end_needs_work | open_end | not_examined
end_marks {"<position_key>|<Kapitel>|<Pfad>": {mark bewusst_abgeschlossen|weiter_untersuchen, at, reason}}
candidate_comparisons[]  {id, position_key, fen, analysed_at, profile, effective_options, multipv, root_moves[],
                          rejected_moves[], history, engine_fingerprint, results[{uci, san, eval, depth, seldepth,
                          pv_san, complete, sources[]}], missing_results[], complete, comparability}
proposals[] / confirmed_changes[]  {id, kind, file, chapter_index, chapter, path_uci[], params, reason, finding_id,
                          status vorgeschlagen|bestaetigt|abgelehnt, created_at, decided_at, decision_reason}
db_period_comparisons[]  {position_key, fen, periods[], overlapping_periods[], mixed_sources, moves[{uci, san,
                          per_run[{run_id, games, frequency, score_mover, se, average_rating, listed}], changes[]}], note}
completeness {engine_state, engine_complete, database_present, database_counts, database_complete}
validations[{kind: new_version|version_comparison, at, …}]        (Nachweise für Stufe 3)
final_status {analysis_complete, findings_processed, changes_validated, finally_revised}
            je {state: erfuellt|offen|entfaellt, reasons[], label}
proposals[…, source_sha256?, chapter_sha256?, chapter_base?]     (Fingerabdrücke zur Kapitelzuordnung)
          chapter_reconfirmed_sha256?, chapter_reconfirmed_name?, chapter_reconfirmed_at?
                                       (ausdrückliche erneute Bestätigung für ein inhaltlich verändertes Zielkapitel)
```

**Abschlussstatus (`final_status`)** — vier getrennte Stufen, keine folgt aus einer anderen: (1) Analyse vollständig
(Engine + Datenbank, keine Klasse J) · (2) alle Befunde ab `untersuchen` entschieden, kein Vorschlag unentschieden ·
(3) jede bestätigte Änderung in einer erzeugten neuen Fassung UND Fassungsvergleich vollständig untersucht (`entfaellt`
ohne bestätigte Änderung) · (4) 1–3 erfüllt, nichts zurückgestellt, im letzten Fassungsvergleich nur bewusst
beibehaltene Befunde offen, keine neuen kritischen Stellungen.

**Kapitelzuordnung von Vorschlägen:** gespeichert werden App-Kapitelname (gleichnamige Kapitel »X«, »X (2)«),
Index und SHA-256 von Quelldatei und Kapitel. Unveränderte Datei: Index + Name + Zugfolge müssen passen. Veränderte
Datei: inhaltsgleiches Kapitel (Kapitel-Prüfsumme) oder eindeutiger Name — sonst blockiert. Nie »erstes passendes«.

**Befundklassen:** A gravierender Bewertungsverlust (≥ 300 cp) oder Mattbefund — als »taktisch belegt« nur mit
Materialbeleg in den Hauptvarianten (≥ 2 Bauerneinheiten am letzten ruhigen Punkt der ersten 12 Halbzüge;
`source.tactical`, `source.tactical_kind` = material_loss|missed_win), sonst ausdrücklich »keine taktische Ursache
nachgewiesen« · B relativer
Bewertungsverlust · C absolut problematische Stellung · D fehlende relevante gegnerische Fortsetzung · E kritische
Variantenendstellung · F widersprüchliche Engine-Bewertungen · G Abweichung Meisterpraxis ⇔ Engine · H veränderte
Popularität · I unzureichende Datenbasis · J unvollständige/fehlgeschlagene Analyse · K Mehrfachstellung/Zugumstellung.

**Prioritäten** (`keine` < `beobachten` < `datenbasis` < `untersuchen` < `hoch` < `dringend` < `matt`): die
Priorität ist die höchste Stufe der ausgelösten Regeln (jede mit Begründung in `reasons`). Regeln: B/C/E/D aus den
vorhandenen Prioritäten der Theorieanalyse bzw. Datenbankklassen (häufig → untersuchen, häufig + Engine-kritisch →
hoch), A → dringend/matt, F → untersuchen, G/H → beobachten, K und I → keine eigene Stufe (Information:
Zugumstellung bzw. wenige/keine Meisterpartien), J → `datenbasis`. Fehlt eine Analysegrundlage (J: Engine-Analyse
unvollständig/abgebrochen, Datenbankabfrage fehlgeschlagen/nicht durchgeführt), ist das Ergebnis nie »keine
Beanstandung«. `insufficient_data` = Klasse I oder J vorhanden. Es gibt keinen verrechneten Gesamtscore. Die
Exportprüfung rechnet jede Priorität aus ihren Begründungen nach.

**Lücken:** fehlende Gegnerzüge (Engine-Kandidaten ≥ untersuchen, Datenbankklassen häufig/Engine-kritisch/beides)
werden auf Zugumstellung geprüft: führt der Zug in eine Stellung, in der das Repertoire an anderer Stelle eine
EIGENE Fortsetzung hat → `covered_by_transposition`; existiert die Stellung nur ohne Fortsetzung →
`transposition_without_continuation`. Unmarkierte Variantenenden sind `open_end` (keine automatische Lücke).

**Änderungsvorschläge** werden nur bestätigt und nur auf eine KOPIE angewendet (neue Datei
`<Quelle>_revidiert_<Datum>.pgn` + `.unterschied.md`); alles-oder-nichts; geprüft werden Legalität, Rückimport,
beabsichtigte vs. unbeabsichtigte Variantenverluste (verlängerte Linien gelten nicht als Verlust), neue
Zugumstellungen und Auswirkungen auf andere Kapitel.

**Fassungsvergleich** (`revision_compare.compare_versions`): hinzugefügte/entfernte Varianten, geänderte
Repertoirezüge, behobene/offene Befunde, neue kritische Stellungen, Abdeckung vorher/nachher, Vollständigkeit;
`fully_examined` nur bei vollständiger Engine- UND Datenbankanalyse ohne J-Befunde.

### CSV-Tabellen der Revision

* `rev_findings.csv`: `id, fen, to_move, chapters, paths, occurrences, classes, class_labels, priority, priority_label, insufficient_data, analysis_complete, status, status_label, reasons, last_decision_at, last_decision_reason, comments`
* `rev_reasons.csv`: `finding_id, class, priority, text, source_kind, source_chapter, source_path, source_move`
* `rev_gaps.csv`: `kind, position_key, san, uci, priority, reason, covered_in, chapter, path, mark`
* `rev_log.csv`: `finding_id, type, at, from, to, text`
* `rev_proposals.csv`: `id, kind, status, file, chapter, path_uci, params, reason, finding_id, created_at, decided_at, decision_reason`
* `rev_candidate_comparisons.csv`: `comparison_id, position_key, fen, analysed_at, depth_requested, multipv, threads, hash_mb, clear_hash, complete, move_uci, san, sources, eval_type, eval_cp_white, eval_mate_white, eval_mate_winner, depth, seldepth, pv_san, move_complete`
* `db_period_comparison.csv`: `position_key, move_uci, san, run_id, profile_key, since, until, games, frequency, score_mover, se, average_rating, listed, changes, overlapping_periods`
