# Abnahme-Liste – freigegeben 2026-12-07

**Was gilt:** Das Programm gilt als **fertig**, wenn alle Sätze stimmen. Achim hat die Liste am 2026-12-07 freigegeben, mit einer Änderung: **5 statt 10** neue Stellungen je Seite und Tag.

**Wer prüft:**
- 🤖 = automatische Prüfung. Sie läuft bei jeder Änderung mit: `QT_QPA_PLATFORM=offscreen python3 -m pytest -q`.
- 👤 = Achim prüft in der echten App.

**Stand 2026-12-08:** volle Testreihe **1073 bestanden**, 6 übersprungen (echte Internet-Abfragen, nur auf Wunsch).

**Nachtrag 2026-12-07 (Achims OK zum Umbau »Lernen ehrlich machen«):** Eine neue Stellung wird
**blau** gezeigt und muss **nachgespielt** werden (kein »Verstanden«-Knopf mehr). Nachspielen zählt
**nicht** als Treffer; am Rundenende kommt jede eben gelernte Stellung noch einmal als echte
Abfrage. Grün heißt nur noch »du hast richtig gespielt«. Die Rückmeldezeile unter einer neuen
Stellung beginnt mit »Vorige Stellung:«.

## 1. Repertoire laden

| # | Satz | Wer | Prüfung | Ergebnis |
|---|---|---|---|---|
| 1 | Ich öffne die App. → Ich sehe alle meine Eröffnungen aus `~/Schach-Repertoire`, jede genau einmal, nichts aus anderen Quellen. | 🤖👤 | `test_acceptance_list::test_s1_s2_real_repertoire…` (mit **Kopien** der echten Dateien); `test_tree_sync::test_sync_dedupes…`, `…does_not_duplicate_same_file_via_folder_and_file`; `test_load_robustness::test_file_inside_loaded_folder_not_added_twice` | ✅ |
| 2 | Jede Eröffnung steht auf der richtigen Seite (Weiß/Schwarz). | 🤖 | `test_acceptance_list::test_s1_s2…` (echte Dateien: „Weiss…“ → Weiß, „Schwarz…“ → Schwarz); `test_side_from_name`; `test_tree_sync::test_mixed_side_file_uses_per_chapter_side` | ✅ |
| 3 | Kaputte Stelle → Rest wird geladen, Datei und Kapitel werden genannt. | 🤖 | `test_acceptance_list::test_s3…`; `test_qa_pgn_engine::test_sync_collects_chapter_issues`, `…logs_unreadable_file_and_keeps_the_others` | ✅ |
| 4 | Datei von außen geändert, ⌘Q + neu öffnen → neue Fassung, Lernstand der unveränderten Stellungen bleibt. | 🤖👤 | `test_acceptance_list::test_s4…`; `test_tree_sync::test_seeding_does_not_overwrite_active_progress` | ✅ |
| 5 | Zug im Editor geändert → steht in der Datei, andere Kapitel unverändert, Sicherung liegt bereit. | 🤖 | `test_editor_writeback` (3), `test_pgn_writeback` (6) | ✅ |

## 2. „Heute fällig“ üben

| # | Satz | Wer | Prüfung | Ergebnis |
|---|---|---|---|---|
| 6 | Fällige Stellungen meiner Seite, Brett richtig gedreht, Gegnerzug schon gespielt. | 👤 | (`test_position_training::test_black_side_first_white_move_is_auto_played`) | Achim |
| 7 | Mein Zug → **grün**, weiter. Anderer Zug → **rot**, richtiger Zug wird gezeigt, nie halb rot, halb grün. | 🤖👤 | `test_acceptance_list::test_s7_wrong_is_red…`, `…test_s7_right_move_is_green_on_board_and_line…`, `…test_s7_shown_move_is_blue_never_green`; `test_blitz_flow::test_wrong_move_red_only_then_answer…`; Lernen: `test_learn_mode` (nachspielen, kein Treffer, Nachfrage am Rundenende) | ✅ (2026-12-07: Brett + Zeile grün; **gezeigt = blau**) |
| 8 | Fehler, dann Abbruch → Fehler ist gespeichert, genau einmal. | 🤖 | `test_drill_miss_logging::test_wrong_then_leave_is_saved`, `…wrong_twice_then_right_saves_one_miss` | ✅ |
| 9 | Höchstens **5** neue Stellungen je Seite und Tag, auch bei mehreren Runden. | 🤖 | `test_new_limit_per_day` (4, u. a. `test_app_default_is_five_new_per_side_per_day`) | ✅ (neu: 5) |
| 10 | Richtig → kommt erst nach einigen Tagen wieder; falsch → bald. | 🤖 | `test_core::test_scheduler_pass_sequence_grows_interval`, `…fail_resets_and_lowers_ease`; `test_due_feedback` | ✅ |
| 11 | „💡 Idee“ erst nach meinem richtigen Zug; keine Arbeitsvermerke. | 👤 | (`test_drill_idea_after_answer`, 6) | Achim |
| 11a | Idee bleibt bei **ihrer** Stellung stehen, bis ich »Weiter« drücke (Leertaste/Enter); Zugzeile zeigt keinen Folgezug; ohne Idee geht es gleich weiter. | 🤖👤 | `test_idea_stays` (3) | ✅ (neu 2026-12-08) |
| 24 | Ein Fehler kommt am Ende **derselben** Runde noch einmal; zählt nur der Erstversuch, keine zweite Strafe, nicht endlos. | 🤖 | `test_retry_miss` (2) | ✅ (neu 2026-12-08) |
| 25 | Mehr als **60** fällige Wiederholungen → **keine** neuen Stellungen; Startseite sagt es. | 🤖 | `test_backlog_and_sides::test_no_new_positions_while_backlog_is_large`, `…test_new_limit_pauses_above_backlog`, `…test_home_shows_no_pause_hint…` | ✅ (neu 2026-12-08) |
| 26 | Weiß und Schwarz kommen in „Heute fällig“ **abwechselnd**. | 🤖 | `test_backlog_and_sides::test_sides_alternate_in_daily_round`, `…test_interleave…` | ✅ (neu 2026-12-08) |

## 3. Schwächen üben

| # | Satz | Wer | Prüfung | Ergebnis |
|---|---|---|---|---|
| 12 | Falsche Stellung steht im Schwächen-Radar auf der Startseite. | 🤖👤 | `test_home_hub::test_weak_card_shows_and_drills_open_errors`; `test_cutover_stats::test_open_error_surfaces_then_clears` | ✅ |
| 13 | Zweimal hintereinander richtig → verschwindet aus den Schwächen. | 🤖 | `test_weakness_two_in_a_row` (2) | ✅ |
| 14 | „Lösung zeigen“ zählt als „Lösung angesehen“, nicht als gespielter Zug. | 🤖 | `test_drill_miss_logging::test_solution_saved_as_looked_at` | ✅ |

## 4. Sehen, wie gut ein Repertoire sitzt

| # | Satz | Wer | Prüfung | Ergebnis |
|---|---|---|---|---|
| 15 | „Fortschritt“: je Eröffnung (ECO-Code + Name) Trefferquote und geübte Stellungen. | 🤖👤 | `test_cutover_stats_ui::test_progress_rows_come_from_trees`; `test_chapter_eco_titles::test_editor_combo_and_progress_use_titles` | ✅ |
| 16 | 🟢 ab 85 % **und** ¾ geübt; ⚪ unter ¼ geübt; 🟡 dazwischen. | 🤖 | `test_mastery::test_coverage_decides_new_and_solid` (+5) | ✅ |
| 17 | Letzte Fehler mit **meinem** Zug und dem richtigen, englische Notation. | 🤖 | `test_stats_recording::test_wrong_then_correct_records_the_actual_wrong_move`; `test_cutover_stats_ui::test_stats_error_problems_from_positions`; `test_repertoire_tree_ui::test_moves_are_english_even_with_german_interface`; `test_theme_language::test_solution_hint_uses_english_notation_also_in_german` | ✅ |

## 5. Neue Eröffnungs-PGN prüfen (Theorieanalyse)

| # | Satz | Wer | Prüfung | Ergebnis |
|---|---|---|---|---|
| 18 | Neue PGN, Umfang »Eine PGN-Datei«, Analyse läuft im Hintergrund, meldet sich am Ende. | 👤 | (`test_theory_ui::test_full_run_in_thread_and_results`) | Achim |
| 19 | Prüft **nur** die gewählte Datei; bereits gerechnete Stellungen sofort fertig. | 🤖 | `test_theory_ui::test_scopes_select_the_right_chapters`; `test_theory_core::test_cancel_is_never_complete_and_resume_uses_cache`; `test_theory_ui::test_cancel_and_resume` | ✅ |
| 20 | Schlechter eigener Zug → Befund mit Kapitel (ECO + Name), Stellung, meinem und besserem Zug, Bewertung aus Sicht von Weiß. | 🤖 | `test_theory_core::test_own_move_result_fields_and_priority`; `test_engine_infra::test_evaluation_is_stored_from_white_view`; `test_theory_ui_a4` (Kapitel mit ECO-Titel); `test_issue_eval_white_view` | ✅ |
| 21 | Fehlende Antwort auf wichtigen Gegnerzug → **Lücke** mit Häufigkeit bei den Meistern. | 🤖 | `test_theory_core::test_opponent_existing_and_missing_replies`; `test_opening_db::test_opponent_missing_classification…`; `test_theory_db_ui::test_db_view_rank_marks_frequent_missing_moves`; `test_revision::test_gap_kinds…` | ✅ |

## Immer (Sicherheit der Daten)

| # | Satz | Wer | Prüfung | Ergebnis |
|---|---|---|---|---|
| 22 | Nach ⌘Q + neu öffnen ist der Lernstand vollständig da. | 🤖 | `test_end_to_end_journey::test_full_journey_loads_trains_edits_and_persists`; `test_persistence_safety` (4) | ✅ |
| 23 | Beschädigte Datendatei → kein Verlust, Kopie + Meldung. | 🤖 | `test_damaged_stores` (12, u. a. `test_app_start_keeps_plan_and_reports_damage`); `test_analysis_cache_damaged` (3) | ✅ |

## Offen

- **👤-Sätze 1, 4, 6, 7, 11, 12, 15, 18:** Achim prüft in der echten App, etwa 15 Minuten.
