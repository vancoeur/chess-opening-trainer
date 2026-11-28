# Entwicklungs- und Prüfbericht: Entwicklungsauftrag 2, konfigurierbare Engine-Infrastruktur

Stand: 28.11.2026 · auf `main` und bei GitHub (`ae0119a`), Tag gepusht · **App noch nicht neu gebaut**

## Versionierung

| Stand | Commit | Inhalt |
|---|---|---|
| Ausgangspunkt | `c2feee5` | Entwicklungsauftrag 1 (PGN-Fehlerprotokoll, drei Prüfzustände) |
| **Phase A** | **`6bb8edb`**, Tag **`qs-auftrag2-phase-a`** (annotiert, auf GitHub) | QS-Abschluss: Integrationstests mit echter Engine, strenger PGN-Modus, python-chess fixiert |
| **Phase B** | **`b857dd1`** | Engine-Konfiguration, Profile, Bewertungslogik, MultiPV/root_moves, Cache-Härtung |
| Bericht | dieser Commit | nur Dokumentation |

Hinweis zum Ausgangspunkt: Der Analyse-Cache stammt aus `40a9d1a`, der vor den Aufträgen separat beauftragt wurde. Entwicklungsauftrag 2 verlangt ausdrücklich einen Red-Team-Test dieses Caches.

---

## Phase A: Abschluss der Qualitätssicherung

| Nr. | Anforderung | Ergebnis | Fundstelle |
|---|---|---|---|
| A1 | Auftrag 1 mit der mitgelieferten Stockfish-Engine prüfen | 8 Integrationstests gegen Stockfish 18. Sie prüfen Patzer, verpasstes Matt, Zug ins Matt und eine saubere Linie. Die drei Prüfzustände werden mit echter Engine durchgespielt; für „fehlgeschlagen“ wird der Engine-Prozess mitten im Lauf per `SIGKILL` beendet. Alle grün. | `tests/test_engine_real.py` |
| A2 | Gebaute App auf die Prüfzustände prüfen | Das Bundle wurde gebaut und mit einem Wegwerf-Datenordner gestartet; die Bedienung lief per Bildschirmsteuerung. Sichtbar bestätigt: **⏹ „Cancelled — 10 of 92 variations checked, 82 still unchecked …“**, **✗ „Check failed after 10 of 92 variations (82 unchecked): engine process died unexpectedly …“** (eigener Stockfish-Prozess beendet) und **✓ „Fully checked (2 of 2 variations) — 1 variations with findings …“**. Zusätzlich erschien der Import-Warnhinweis auf der Startseite (28 abgeschnittene Varianten in der Kopie eines echten Repertoires). | Datenordner-Umleitung `qt_app/paths.py:52` (`OPENING_TRAINER_DATA_DIR`) |
| A3 | Strenger PGN-Validierungsmodus ohne Freigabe zur Theorieanalyse bei Importfehlern | Die Freigabe wird je Datei bestimmt. **Streng (Standard):** Jedes Protokollproblem sperrt die Datei. **Tolerant:** Nur Probleme der ganzen Datei sperren (nicht lesbar, nicht gefunden). Gesamtfreigabe nur, wenn alle Dateien freigegeben sind und mindestens eine existiert. Der Schalter liegt unter Datei → „Strenge PGN-Prüfung“; der Status steht im Fehlerprotokoll-Fenster. | `opening_trainer/pgn_errors.py:263–298` (`theory_release`, `theory_analysis_allowed`); `qt_app/main_window.py:3186–3230` |
| A4 | python-chess-Version dokumentieren und fixieren | `chess==1.11.2` in `requirements.txt`, dazu ein Versionstest, der bei einem Update absichtlich fehlschlägt. Begründung und Update-Ablauf stehen in `docs/ABHAENGIGKEITEN.md`: Die PGN-Fehler-Erholung umgeht einen Fehler dieser Version. | `requirements.txt`, `tests/test_pgn_strict_and_pin.py`, `docs/ABHAENGIGKEITEN.md` |
| A5 | Separater Commit und Tag | `6bb8edb` + Tag `qs-auftrag2-phase-a` | — |

---

## Phase B: Engine-Konfiguration

### Ermittelte Fähigkeiten der tatsächlich verwendeten Engine

Ausgelesen über `probe_engine` (`opening_trainer/engine_config.py:110`):

- **Identität:** Stockfish 18 (arm64), Autor „the Stockfish developers“
- **Neuronale Netze:** `nn-c288c895ea92.nnue` (EvalFile) + `nn-37f18f62d772.nnue` (EvalFileSmall)
- **Grenzen:** MultiPV 1–256 · Threads 1–1024 · Hash 1–33 554 432 MB
- **Dieser Mac:** 8 Kerne, 16 GB RAM
- **Suchtiefe:** Stockfish rechnet höchstens bis Halbzug 246, die Grenze ist daher 1–245.
- **MultiPV:** wird von python-chess selbst verwaltet; ein direktes Setzen lehnt die Bibliothek ab. Deshalb wird es als Parameter von `analyse(…, multipv=n)` übergeben.

| Parameter | Umsetzung | Fundstelle |
|---|---|---|
| Stockfish-Pfad | Einstellbar und gespeichert. `find_stockfish` nimmt zuerst den eingestellten Pfad, fehlt die Datei, die mitgelieferte Engine. | `qt_app/engine.py:42–60`; Laden beim Start `qt_app/main_window.py:517` |
| Version und Identifikation | `EngineCapabilities` mit Name, Autor, Version, Netz und allen UCI-Optionen | `engine_config.py:61–107` |
| Depth, MultiPV, Threads, Hash, optionales Zeitlimit | `AnalysisProfile`, `limit()` und `engine_options()` | `engine_config.py:28–43` |
| Grenzen aus den Engine-Fähigkeiten | `bounds()` liest die Spannen aus den UCI-Optionen. `validate_profile` meldet harte Fehler (Engine-Grenzen) und Hinweise (mehr Threads als Kerne, mehr Hash als der halbe RAM). `clamp_profile` zieht Werte in die Grenzen. Die Eingabefelder im Dialog übernehmen diese Spannen. | `engine_config.py:84–165`; Dialog `main_window.py:3052–3184` |

### Analyseprofile

Bearbeitbar unter Datei → Engine-Einstellungen; gespeichert in der neuen Datei `engine_settings.json`.

| Parameter | Schnellprüfung | Theorieanalyse | Tiefenanalyse |
|---|---:|---:|---:|
| Depth | 16 | 22 | 30 |
| MultiPV | 1 | 3 | 5 |
| Threads | 2 | 4 | 4 |
| Hash | 128 MB | 256 MB | 512 MB |
| Zeitlimit | – | – | – |

Training, Sparring und Repertoire-Prüfung benutzen die Profile **nicht**: Sparring rechnet weiter mit Tiefe 10, die Prüfung mit Tiefe 12. Das ist per Test abgesichert (`test_training_and_sparring_do_not_use_profiles`).

### Bewertungslogik

| Nr. | Anforderung | Umsetzung | Fundstelle |
|---|---|---|---|
| 1 | Einheitlich aus Weiß-Sicht | `Evaluation.white`; gespeichert wird `{"cp": n}` bzw. `{"mate": n, "winning": b}`. | `engine_eval.py:30–86` |
| 2 | Verlust aus Sicht der ziehenden Partei | `cp_loss(best, played, mover)` | `engine_eval.py:105` |
| 3 | Matt als eigener Datentyp | Matt wird mit den python-chess-Typen `Mate` / `MateGiven` dargestellt; es gibt keine Ersatzzahl mehr in Urteil oder Speicher. | `engine_eval.py` |
| 4 | Verpasstes Matt und Zug ins Matt kennzeichnen | Eigene Urteilsarten `MISSED_MATE` und `INTO_MATE` | `engine_eval.py:114` (`judge`) |
| 5 | Kein künstlicher Verlust zwischen Matt und Normalbewertung | Sobald ein Matt beteiligt ist, ist der Verlust `None`; `MoveIssue.loss_cp` und `eval_after_cp` sind dann ebenfalls `None`. **Korrigiert:** Die Prüfung rechnete vorher mit ±10 000 Ersatzpunkten. | `engine_eval.py:105–140`, `qt_app/engine.py:128` (`review_line`) |
| 6 | MultiPV mit vollständiger Hauptvariante | `Candidate` enthält `pv_uci` und `pv_san` vollständig, dazu Tiefe und selektive Tiefe; `PositionAnalysis.complete` zeigt, ob die Analyse vollständig ist. | `engine_analysis.py:73–153` |
| 7 | Repertoirezug per `root_moves`, auch außerhalb der MultiPV | `analyse_move` und `evaluate_repertoire_move` (mit `from_multipv`-Kennzeichen) | `engine_analysis.py:156–200` |

---

## Red-Team-Prüfung des Analyse-Caches

| Kriterium | Befund vorher (`40a9d1a`) | Jetzt | Beleg (Test) |
|---|---|---|---|
| Vollständiger Stellungszustand | **Fehler:** Der Schlüssel war nur die EPD. Der 50-Züge-Zähler fehlte, obwohl Stockfish ihn in die Bewertung einrechnet. | Schlüssel = EPD + 50-Züge-Zähler (`position_key`, `engine_analysis.py:36`) | `test_position_key_includes_fifty_move_counter`, `test_same_epd_with_different_fifty_move_counter_is_not_shared` |
| Stellungshistorie | **Fehler:** Die Engine bekam den Zugverlauf (Wiederholungen) mit, der Cache ignorierte ihn. | Analysiert wird die reine Stellung ohne Verlauf (`position_only`, `engine_analysis.py:31`); das Ergebnis hängt damit nur noch vom Schlüssel ab. | `test_analysis_never_sends_move_history` |
| Engine-Identität und Version | **Teilweise:** nur der Name („Stockfish 18“); verschiedene Builds gleichen Namens wurden nicht unterschieden. | Fingerabdruck aus Name, Autor und Binärdatei (Größe, Änderungszeit) (`engine_fingerprint`, `engine_analysis.py:42`) | `test_fingerprint_covers_identity_network_options_multipv_binary` |
| Neuronales Netz | **Fehler:** nicht berücksichtigt | `EvalFile` und `EvalFileSmall` gehen in den Fingerabdruck ein. | ebenda |
| Suchtiefe und Suchlimit | Korrekt: Tiefe war im Schlüssel, Zeit- oder Knotenlimits wurden nicht gespeichert. | Unverändert | `test_time_limited_search_is_not_cached` |
| MultiPV | **Fehler:** nicht berücksichtigt, obwohl MultiPV die Suche beeinflusst | MultiPV ist im Fingerabdruck. | Fingerabdruck-Test |
| Erzwungene Kandidatenzüge (`root_moves`) | Korrekt: eigener Eintrag je Zug | Unverändert | `test_cache_shares_common_stem_across_variations` |
| Relevante Engine-Optionen | **Fehler:** nicht berücksichtigt (Threads, Hash, Skill Level, Syzygy …) | Alle wirksamen Optionen außer ergebnisneutralen (Protokoll, Zeitpuffer, Anzeige) | Fingerabdruck-Test |
| Vollständigkeit | **Fehler:** Jede Antwort wurde gespeichert, auch ohne erreichte Tiefe. | Gespeichert wird nur, wenn die verlangte Tiefe erreicht ist oder ein Matt gefunden wurde (`_info_complete`). | `test_incomplete_results_are_not_cached`, `test_incomplete_search_is_flagged` |
| Alte Einträge | — | Neues Format 2; Einträge im alten Format werden nicht wiederverwendet. | `test_old_format_cache_file_is_not_reused` |
| Abgebrochene Läufe | Ein Abbruch wirkt nur zwischen zwei Varianten; einzelne Engine-Antworten sind entweder vollständig oder nicht gespeichert. | Unverändert | `tests/test_engine_real.py` |

Gegenprobe mit echter Engine: Frische, zwischengespeicherte und neu geladene Prüfung liefern dieselben Funde (`test_cached_review_matches_fresh_review`).

---

## Testergebnisse

| Lauf | Ergebnis |
|---|---|
| Volle Suite nach Phase A | 557 bestanden |
| Volle Suite nach Phase B, dreimal hintereinander | **596 bestanden, 0 fehlgeschlagen** |
| davon neu in Auftrag 2 | `test_engine_real.py` (8), `test_pgn_strict_and_pin.py` (8), `test_engine_infra.py` (30), `test_engine_infra_real.py` (8) |
| Integrationstests mit echter Engine | 16 (beide `*_real.py`-Dateien); werden übersprungen, wenn keine Engine mitgeliefert ist |
| Bedienung der gebauten App | Alle drei Prüfzustände und der Import-Hinweis sichtbar korrekt (siehe A2) |
| Offscreen-Abbildung | Engine-Dialog mit echter Engine: Identität, Netz und Grenzen werden angezeigt, Profile sind vorbelegt. |

Die bestehenden Tests in `tests/test_analysis_cache.py` wurden an das neue Cache-Format angepasst (Schnittstelle `put_best`/`put_move` mit Bewertung als dict; Zugumstellungs-Test mit gleichem 50-Züge-Zähler). Sonst wurde kein bestehender Test geändert.

## Sicherheitsanforderungen

- **Nutzerdaten:** nicht verändert. Neu sind nur `engine_settings.json` (erst beim Speichern im Dialog) und der QSettings-Schlüssel `strict_pgn_validation` (erst beim Umschalten). Der alte Analyse-Cache wird nicht gelöscht, aber nicht mehr verwendet und beim nächsten Speichern ersetzt; er ist abgeleitete Rechenarbeit, keine Nutzerdaten. Die App-Prüfung lief in Wegwerf-Ordnern.
- **Training und Sparring:** unverändert. Die Profile werden nicht benutzt; die Matt- und Verlustdarstellung der Prüfung ist nur genauer geworden.
- **Nicht umgesetzt (wie verlangt):** keine Eröffnungsdatenbank, kein Theorieanalyse-Modus. Es gibt nur die Bausteine `analyse_position` und `evaluate_repertoire_move` sowie die Freigabe-Logik.

## Verbleibende Risiken

1. **Zustand der Hash-Tabelle.** Stockfish behält zwischen zwei Suchen im selben Prozess seine Hash-Tabelle. Ergebnisse gleicher Tiefe können deshalb geringfügig davon abhängen, was vorher gerechnet wurde, und mit `Threads > 1` ist die Suche ohnehin nicht deterministisch. Der Cache speichert das erste vollständige Ergebnis. Für die Theorieanalyse wäre „Hash leeren je Stellung“ eine Option (genauer, aber langsamer).
2. **Syzygy-Tabellen.** Nur der Pfad geht in den Fingerabdruck ein, nicht der Inhalt der Tabellen. Derzeit ist kein Pfad gesetzt.
3. **Weniger Wiederverwendung im Cache.** Durch den 50-Züge-Zähler im Schlüssel werden Zugumstellungen mit unterschiedlichem Zählerstand jetzt getrennt gerechnet. Das ist korrekt, aber langsamer.
4. **`judge_user_move` (`qt_app/engine.py:80`)** ist weiterhin ungenutzter Altcode und rechnet noch mit Matt-Ersatzzahlen. Empfehlung: entfernen oder auf `engine_eval.judge` umstellen.
5. **Unbestätigter eigener Stockfish-Pfad.** Ein selbst gewählter Pfad wird beim Speichern geprüft. Wird die Datei später gelöscht, fällt die App still auf die mitgelieferte Engine zurück; im Dialog ist das sichtbar, sonst nicht.
6. **Bundle-Version:** Die gebaute App trägt weiter die Nummer 1.6.3. In `/Applications` ist noch der Stand von `40a9d1a` installiert; Auftrag 1 und 2 sind dort **nicht** enthalten.
7. **Kein Release.** Code und Tag sind auf `main` und bei GitHub. Es gibt aber weder eine neue Versionsnummer noch ein GitHub-Release, und das App-Bundle ist noch nicht neu gebaut.
