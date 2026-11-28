# Entwicklungs- und Red-Team-Prüfbericht: Entwicklungsauftrag 3, Theorieanalyse-Modus

Stand: 28.11.2026 · Ausgangspunkt `ae0119a` / `6c53398` · Arbeitszweig, **nicht auf `main`, nicht gepusht** · Test-Bundle gebaut, **installierte App nicht ersetzt**

## Commits

| Commit | Inhalt |
|---|---|
| `19d6991` | Abschnitt 2: Red-Team-Nachprüfung der Engine-Infrastruktur, Referenzprofil |
| `77529b1` | Theorie-Kern: Plan, Lauf, Ergebnisse, Prioritäten |
| `8da2549` | Theorie-Modus als eigene Seite (Auswahl, Pflicht-Freigabe, Fortschritt, Ergebnisliste, Brett) |
| `5a67c8f` | Exportfähige Datenstruktur (`report_to_dict`) |
| `169eea6` | Abbruch unterbricht die laufende Suche (Befund aus dem Test-Bundle), Farbvorschlag |
| (dieser Bericht) | Dokumentation |

---

## 1. Red-Team-Nachprüfung der Engine-Infrastruktur (Abschnitt 2)

| Prüfpunkt | Befund vorher | Behebung | Fundstelle | Beleg |
|---|---|---|---|---|
| Vollständigkeit der MultiPV-Kandidaten, besonders bei Matt | **Fehler:** Eine Mattlinie galt auch unterhalb der verlangten Tiefe als vollständig. **Fehler:** Matt- und Pattstellungen ohne legale Züge (also Variantenenden) blieben für immer „unvollständig“. Doppelte Kandidaten wurden nicht erkannt. | Vollständig nur bei tatsächlich erreichter Tiefe, auch bei Matt. Endstellungen sind vollständig und bekommen eine eigene Bewertung (`terminal`, `terminal_eval`). Doppelte Kandidaten machen das Ergebnis unvollständig. Stockfish 18 rechnet Mattlinien mit MultiPV nachweislich bis zur vollen Tiefe (Probe: Matt in 1, MultiPV 3, Tiefe 12/20 → alle Linien in voller Tiefe). | `opening_trainer/engine_analysis.py:241` (`_info_complete`), `:291` (`analyse_position`), `:182` (`PositionAnalysis`) | `test_mate_line_below_requested_depth_is_incomplete`, `test_terminal_positions_are_complete_with_their_own_evaluation`, `test_duplicate_multipv_candidates_mark_result_incomplete`, `test_real_multipv_with_mate_is_complete_at_full_depth` |
| Cache-Sicherheit bei unvollständigen MultiPV-Ergebnissen | MultiPV-Ergebnisse wurden bisher nicht zwischengespeichert, daher bestand kein akutes Risiko. Für den Theorie-Modus war ein solcher Speicher aber nötig. | Neuer Speicher für vollständige Analysen und `root_moves`-Ergebnisse. Unvollständiges wird beim Schreiben abgewiesen und beim Laden verworfen; abgebrochene Suchen werden nie gespeichert. | `opening_trainer/analysis_cache.py:85–120` | `test_cache_refuses_incomplete_multipv_analysis`, `test_incomplete_entries_in_a_file_are_dropped`, `test_real_cancel_interrupts_the_running_search_quickly` |
| SHA-256 der Engine-Datei und externer NNUE-Dateien | **Schwäche:** Die Engine wurde nur über Größe und Änderungszeit erkannt; eine gleich große, gleich alte andere Datei blieb unerkannt. Externe Netze wurden nicht geprüft. | SHA-256 der Binärdatei (im Speicher gemerkt, ca. 0,08 s). Externe NNUE-Dateien werden ebenfalls mit SHA-256 erfasst; eingebettete Netze sind als `embedded:` gekennzeichnet (über den Binary-Hash abgedeckt), fehlende als `missing:`. | `engine_analysis.py:42` (`file_sha256`), `:64` (`network_files`), `:114` (`engine_fingerprint`) | `test_fingerprint_uses_sha256_not_size_and_mtime`, `test_external_nnue_file_is_hashed`, `test_real_clear_hash_and_sha_fingerprint` |
| Eindeutige Meldung bei Rückfall auf eine andere Engine | **Fehler:** Ein ungültiger eigener Pfad führte still zur mitgelieferten Engine. | `stockfish_resolution()` meldet `fallback`. Der Hinweis „⚠ Eingestellte Engine nicht nutzbar … es läuft stattdessen …“ erscheint im Engine-Dialog, in jedem Status der Repertoire-Prüfung und auf der Theorie-Seite. | `qt_app/engine.py:77`; `qt_app/main_window.py:3047` | `test_fallback_to_other_engine_is_reported`, `test_fallback_note_reaches_the_ui` |
| Stellungs- und historienbezogene Analyse | Es gab nur die stellungsbezogene Analyse. | Beide Arten: `history=True` schickt den Zugverlauf mit, und der Cache-Schlüssel enthält dann einen Hash von Startstellung und Verlauf (`analysis_key`). Auf der Theorie-Seite gibt es dafür den Schalter „historienbezogen“. | `engine_analysis.py:104`, `:287` | `test_position_vs_history_mode`, `test_transpositions_merge_in_position_mode_but_not_in_history_mode` (prüft die Schlüssel gegen den echten Verlauf) |
| Hash leeren vor jeder Stellung | Nicht vorhanden | Profil-Option `clear_hash`; vor jeder Stellung, jedem `root_moves`-Lauf und jedem Vergleich wird UCI „Clear Hash“ gesendet. Die Option geht in den Fingerabdruck ein. | `engine_analysis.py:143`; `engine_config.py:35` | `test_clear_hash_before_position`, `test_profile_options_and_clear_hash_are_applied` |
| Altcode `judge_user_move` | Ungenutzt und mit Matt-Ersatzzahlen | **Entfernt.** Den Zweck deckt `evaluate_repertoire_move` mit korrekter Matt-Behandlung ab. | `qt_app/engine.py` | `test_legacy_judge_user_move_is_removed` |

## 2. Referenzprofil (Abschnitt 7)

„Referenz“: Depth 30 · MultiPV 3 · 1 Thread · Hash 512 MB · Hash vor jeder Stellung leeren · kein Zeitlimit (`opening_trainer/engine_config.py:51`). Es ist im Engine-Dialog als vierte Spalte mit eigenem Häkchen „Hash vor jeder Stellung leeren“ bearbeitbar (`main_window.py:3025`).

## 3. Theorie-Modus (Abschnitte 3–9)

| Anforderung | Umsetzung | Fundstelle |
|---|---|---|
| Eigener Modus | Eintrag „Theorieanalyse“ in der Seitenleiste unter ERKUNDEN, Seite 14 | `main_window.py:3533`, `:3630`; `qt_app/theory_page.py` |
| Eine PGN-Datei, einzelne Kapitel, ganzes Repertoire | Umfang-Auswahl mit Dateiliste und Kapitelliste zum Ankreuzen | `theory_page.py:342` (`selected_trees`) |
| Repertoirefarbe | frei wählbar; vorgeschlagen wird die Farbe der Datei bzw. die Farbe, zu der ein Repertoire existiert | `theory_page.py` (`refresh_selection`) |
| Analyseprofil wählen und bearbeiten | Auswahl der 4 Profile + „Profil bearbeiten …“ (Engine-Dialog) | `theory_page.py` |
| Strenge PGN-Prüfung als Pflicht | Sie gilt **immer**, unabhängig vom Menü-Schalter. Der Start-Knopf ist gesperrt, und auch ein direkter Aufruf wird abgewiesen. | `theory_page.py:356` (`release_status`), `:381` (`start`) |
| Rekursive Analyse aller Haupt- und Nebenvarianten | Iterativer Durchlauf ohne Tiefengrenze; eine 1600-Halbzug-Linie wurde getestet. | `opening_trainer/theory.py:125` (`build_plan`) |
| Alle relevanten Stellungen beider Farben, alle Variantenenden | Drei Arten: eigene Stellung, Gegnerstellung, Variantenende | `theory.py:125` |
| Wiederverwendung identischer Stellungen | Gleiche Stellung = eine Aufgabe mit mehreren Fundstellen; dazu der Cache über Läufe hinweg | `theory.py:125`, `:321` |
| **Eigene Züge (Abschnitt 4)** | Erfasst werden FEN vor dem Zug, Zugnummer, Variantenpfad, Repertoirezug, bester Engine-Zug, MultiPV-Kandidaten mit vollständiger Fortsetzung, Bewertung jedes Kandidaten, Bewertung des Repertoirezugs, Verlust aus Sicht der ziehenden Partei, erreichte Tiefe, eigene Matt-Einstufung und Vollständigkeit. Ist der Zug kein Kandidat, wird er per `root_moves` gerechnet und als **„getrennte Suche“** gekennzeichnet. Bei hoher, dringender oder Matt-Priorität folgt automatisch ein **Vergleich in einer gemeinsamen Suche** (`root_moves=[bester, Repertoirezug]`, MultiPV 2). | `theory.py:184` (`OwnMoveResult`), `:469` (`_own`), `:356` (`_compare`) |
| **Gegnerische Fortsetzungen (Abschnitt 5)** | Erfasst werden die stärksten Fortsetzungen und die vorhandenen Antworten. Vorhanden heißt: in der **gesamten** Auswahl, nicht nur im Kapitel. Dazu kommen die fehlenden Engine-Kandidaten mit ihrem Bewertungsunterschied aus Sicht des Gegners. Fehlende Züge heißen ausdrücklich **Untersuchungskandidaten**, keine Lücken. | `theory.py:222` (`OpponentResult`), `:494` (`_opp`) |
| **Schwellenwerte (Abschnitt 6)** | unter 30 „–“ · 30–59 untersuchen · 60–99 hoch · ab 100 dringend · Matt gesondert. Die Werte sind konfigurierbar; es gibt keine Filterung nach den alten Prüfschwellen. | `theory.py:54` (`Thresholds`) |
| **Fortschritt und Wiederaufnahme (Abschnitt 8)** | Angezeigt werden: gesamt, vollständig analysiert, davon aus dem Cache, unvollständig, noch ungeprüft, Kapitel, Variante, verstrichene Zeit und Zustand (läuft / ✓ vollständig / ⚠ nicht alle vollständig / ⏹ abgebrochen / ✗ fehlgeschlagen). Ein Abbruch wirkt **sofort** (UCI `stop`), die Wiederaufnahme läuft über den Cache. | `theory.py:251` (`Progress`), `:390` (`run`); `theory_page.py:438` |
| **Ergebnisse (Abschnitt 9)** | Drei sortier- und filterbare Ansichten (eigene Züge / Gegnerstellungen / Variantenenden) mit allen verlangten Spalten. Filter: Mindestpriorität, nur Matt, Freitext. Ein Klick legt die Stellung auf das Brett, markiert den Repertoirezug und listet alle Kandidaten mit Fortsetzung. | `theory_page.py:542` (`fill_table`), `:577` (`show_result`) |
| Keine Änderung am Repertoire | Es wird nur gelesen; der Baumspeicher vor und nach dem Lauf ist identisch (Test). | `test_full_run_in_thread_and_results` |
| Exportfähige Struktur (Abschnitt 10) | `report_to_dict`: vollständiger, JSON-serialisierbarer Bericht. Ein Export selbst ist **nicht** umgesetzt. | `theory.py:550` |

**Nicht umgesetzt, wie verlangt:** Eröffnungsdatenbank, automatische Korrekturen, automatisch erzeugte Bäume, Export als PGN, CSV oder JSON.

---

## 4. Red-Team-Befunde während der Umsetzung

| Befund | Wie entdeckt | Behebung |
|---|---|---|
| In einer Gegnerstellung galt eine Antwort aus einem **anderen Kapitel** als „fehlend“ (z. B. 1…c6 aus dem Caro-Kapitel im Italienisch-Kapitel). | Probe mit echter Engine | Vorhandene Antworten = alle Antworten der gesamten Auswahl; eine Zeile je Stellung mit Hinweis auf weitere Fundstellen |
| Im **historienbezogenen** Modus enthielt der Schlüssel nur den letzten Zug statt des Verlaufs. | Eigener Test (Schlüssel gegen echten Verlauf geprüft) | Das Brett wird im Historienmodus samt Verlauf weitergegeben. |
| Planaufbau rechnete jede Stellung von der Wurzel neu (quadratischer Aufwand bei langen Linien). | 1600-Halbzug-Test | Brett je Kind kopieren statt neu aufbauen |
| **Abbruch wirkte erst nach der laufenden Stellung** (ca. 30 s bei Tiefe 22). | Bedienung des Test-Bundles | Unterbrechbare Suche (`run_search`, UCI `stop`): Abbruch in ca. 0,2 s; die unterbrochene Stellung zählt nicht und wird nicht gespeichert. |
| Farbvorschlag „Weiß“ bei reinem Schwarz-Repertoire ergab „Nichts ausgewählt“. | Bedienung des Test-Bundles | Ohne Repertoire in der gewählten Farbe wird die andere vorgeschlagen. |
| Detailtext überdeckte das Brett; Urteil erschien als interner Code („patzer“). | Offscreen-Abbildung | Eigener scrollbarer Bereich; Urteile übersetzt |

## 5. Testergebnisse

| Lauf | Ergebnis |
|---|---|
| Volle Suite nach `169eea6`, zweimal | **654 bestanden, 0 fehlgeschlagen** (vorher 596) |
| Neue Tests | `test_redteam_auftrag3.py` 15 · `test_theory_core.py` 26 · `test_theory_ui.py` 9 · `test_theory_real.py` 5 · Zusätze in `test_engine_infra_real.py` 3 |
| Integration mit Stockfish 18 | verschachtelte PGN mit Zugumstellung; verpasstes Matt (MultiPV + Matt); Matt-Endstellung; Abbruch + Wiederaufnahme; zweiter Lauf vollständig aus dem Cache mit identischen Ergebnissen; Referenzprofil; Abbruch-Latenz |
| Verlangte Testarten | verschachtelte PGN ✓ · Zugumstellungen ✓ · Wiederholungsstellungen ✓ · MultiPV mit Matt ✓ · Abbruch / Wiederaufnahme / Cache ✓ · strikte PGN-Freigabe ✓ |
| Angepasster Alt-Test | `test_language_live.py`: Seitenzahl 14 → 15 (neue Seite) |

### Test-Bundle, bedient mit Wegwerf-Datenordnern

- **Strenge Freigabe:** Die Kopie eines echten Repertoires mit Importfehlern zeigt „✗ Not released … 28 import problem(s) in Schwarz.pgn“, der Start ist gesperrt. ✓
- **Lauf:** Die Kopie von „Weiss - Repertoire 1.e4“ ist freigegeben (13 Kapitel, 624 Stellungen). Der Lauf startet, der Fortschritt mit Kapitel und Variante wird angezeigt. ✓
- **Abbruch:** Angezeigt wird „⏹ cancelled — incomplete result · 2 fully analysed · 622 still unchecked“ samt Hinweis auf die Wiederaufnahme. ✓ Das war noch der Stand vor `169eea6`; der Abbruch wartete dort auf die laufende Stellung.
- **Nicht mehr bedient:** Das neu gebaute Bundle mit dem Sofort-Abbruch konnte ich nicht mehr bedienen, weil der Bildschirm gesperrt wurde. Der Sofort-Abbruch ist mit echter Engine automatisch getestet. **Offen für deine Abnahme:** ein vollständiger Lauf in der App bis „✓ completed“ und ein Abbruch im neuen Bundle.

## 6. Verbleibende Risiken

1. **Laufzeit.** Gemessen: die Grundstellung mit Tiefe 22, MultiPV 3 und 4 Threads braucht etwa 16 s. Dein Weiß-Repertoire (624 Stellungen) dauert mit dem Profil „Theorieanalyse“ daher grob **2–4 Stunden**, mit „Tiefenanalyse“ oder „Referenz“ deutlich länger. Hinzu kommen zusätzliche `root_moves`-Läufe für Züge außerhalb der Kandidaten. Dank Cache und sofortigem Abbruch lässt sich der Lauf stückweise erledigen. Für einen Überblick empfiehlt sich zuerst „Schnellprüfung“.
2. **Kandidatenzahl.** Gegnerische „fehlende Fortsetzungen“ hängen an MultiPV: Bei MultiPV 3 werden höchstens 3 Kandidaten verglichen; seltenere, aber praktisch relevante Züge erscheinen nicht. Das bewerten später die Eröffnungsdatenbanken.
3. **Unterschiedliche Suchbedingungen.** Der Vergleich in einer gemeinsamen Suche läuft automatisch nur ab Priorität „hoch“. Bei niedrigeren Prioritäten ist „getrennt (root_moves)“ in der Tabelle gekennzeichnet.
4. **Mehrere Threads.** Bei mehr als einem Thread ist Stockfish nicht deterministisch. Reproduzierbar ist nur das Referenzprofil (1 Thread, Hash leeren).
5. **Beenden der App während einer Analyse.** Die Suche wird gestoppt und der Thread bis zu 5 s abgewartet, im Notfall hart beendet (gleiches Muster wie bei der Repertoire-Prüfung).
6. **Ergebnisse werden nicht gespeichert.** Die Ergebnisliste lebt nur bis zum Schließen; die Analysen selbst liegen im Cache, und ein neuer Start mit gleicher Auswahl baut die Liste sofort wieder auf.
7. **Bedienung.** Die neue Seite ist dicht. Für den Alltag fehlen voraussichtlich ein Sprung zum Repertoire-Editor an der gewählten Stelle und eine Zusammenfassung je Kapitel; beides war nicht beauftragt.
8. **Nicht ausgeliefert.** Das Test-Bundle liegt nur unter `dist/`. Die Produktionsversion in `/Applications` bleibt bis zur Abnahme unverändert; es gibt keine neue Versionsnummer.
