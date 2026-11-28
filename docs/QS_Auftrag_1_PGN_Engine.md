# Entwicklungsauftrag 1: Qualitätssicherung der PGN- und Engine-Prüfung

Stand: 28.11.2026. Aufbauend auf `40a9d1a`, dem aktuellen `main` mit Analyse-Cache. Der Auftrag nennt `5c06ba4` als Ausgangspunkt; der Cache wurde aber vorher separat beauftragt und ist bereits ausgeliefert. Dieser Auftrag fügt **keine weitere** Cache-, MultiPV- oder Analysefunktion hinzu.

## Behobene Fehler und umgesetzte Punkte

| Nr. | Anforderung | Umsetzung |
|---|---|---|
| 1 | Abgebrochene Prüfung nie „sauber“ | Der Status beginnt bei einem Abbruch mit „⏹ Abgebrochen“ und enthält nie „sauber“ oder ✓. Teilfunde bleiben sichtbar. (Grundlage aus `40a9d1a`, hier verschärft.) |
| 2 | Abgeschlossen, abgebrochen und fehlgeschlagen eindeutig trennen | **✓ Vollständig geprüft (Y von Y Varianten)**, **⏹ Abgebrochen**, **✗ Fehlgeschlagen**. Ein Fehlschlag leert die Ergebnisliste und gilt nicht als Prüfergebnis (`_tuv_shown_sig = None`). |
| 3 | Bei Abbruch geprüfte und ungeprüfte Varianten nennen | „X von Y Varianten geprüft, Z noch ungeprüft“. Bei einem Fehlschlag ebenso: „nach X von Y Varianten (Z ungeprüft)“. |
| 4 | Detailliertes PGN-Fehlerprotokoll | Neues Modul `opening_trainer/pgn_errors.py`. Jeder Eintrag (`PgnIssue`) enthält Datei, Kapitel, Variantenpfad (z. B. „1.e4 1…c5“), Hauptlinie oder Nebenvariante mit Ebene, Zugnummer, fehlerhaften Zug und Ursache, dazu die technische Originalmeldung. Das Protokoll wird als `pgn_fehlerprotokoll.txt` im Datenordner gespeichert und über **Datei → PGN-Fehlerprotokoll …** angezeigt. |
| 5 | Keine unbemerkt abgeschnittenen Varianten | Jede an einem fehlerhaften Zug abgeschnittene Variante steht im Protokoll; die Startseite und der Lade-Hinweis nennen die Zahl. Der gültige Teil vor dem Fehler bleibt wie bisher im Repertoire. **Zusätzlich behoben:** python-chess 1.11.2 setzt nach einem Fehler in einer Nebenvariante seine interne Stellung nicht zurück und hat danach *gültige* Züge der Hauptlinie abgelehnt. Der neue Leser überspringt nur noch den Rest der fehlerhaften Variante. |
| 6 | Kein stiller Import leerer oder ungültiger Kapitel | Kapitel ohne Züge, z. B. reine Text-Kapitel oder unlesbarer Inhalt, werden nicht übernommen und protokolliert (bisher erschienen sie als „?“ mit 0 Zügen). Ein Kapitel mit ungültiger Startstellung (FEN) wird nicht übernommen und protokolliert; **die übrigen Kapitel derselben Datei bleiben erhalten** (bisher ging die ganze Datei still verloren). |
| 7 | Kein kommentarloses Überspringen beim automatischen Abgleich | `sync_auto_trees` protokolliert nicht lesbare Dateien (z. B. kein UTF-8) und nicht mehr vorhandene Quellen in `SyncReport.issues`. Schlägt der ganze Abgleich fehl, wird auch das protokolliert. Die Startseite zeigt einen Hinweis mit „Details ansehen“. |
| 8 | Tests für `review_line` mit Ersatz-Engine | Neu: nur eigene Züge werden geprüft, Abbruch an einem illegalen Zug, eigene Startstellung, kleine Verluste werden nicht gemeldet, Stellung ohne Engine-Zug. Dazu kommen die 9 Tests aus `40a9d1a`. |
| 9 | Regressionstests für alle behobenen Fehler | Siehe `tests/test_qa_pgn_engine.py`. |

## Geänderte und neue Dateien

| Datei | Art der Änderung |
|---|---|
| `opening_trainer/pgn_errors.py` | neu: Protokoll-Datentyp, Leser mit Fehlerort und eigener Fehler-Erholung, Formatierung (deutsch und englisch) |
| `opening_trainer/pgn_tree_import.py` | Import protokolliert und lässt leere Kapitel sowie Kapitel mit ungültiger FEN aus; Aufrufe ohne Protokoll-Liste funktionieren unverändert |
| `opening_trainer/tree_sync.py` | `SyncReport.issues`; fehlende oder unlesbare Quellen werden protokolliert statt still übersprungen |
| `qt_app/main_window.py` | Protokoll speichern und anzeigen (Menü, Startseiten-Hinweis, Lade-Hinweis); drei Prüf-Zustände; `_pgn_error_count` ersetzt durch `_pgn_issues_for` |
| `tests/test_qa_pgn_engine.py` | neu: 24 Tests |

## Testergebnisse

- Volle Suite: **541 bestanden, 0 fehlgeschlagen**, dreimal hintereinander. Vorher 517; neu sind die 24 Tests aus `tests/test_qa_pgn_engine.py`.
- **Abgleich mit echten Daten (nur lesend):** Alle 10 PGN-Quellen der installierten App mit zusammen 324 Kapiteln wurden einmal mit dem alten und einmal mit dem neuen Import eingelesen.
  - **312 Kapitel sind identisch:** gleiche Züge, Kommentare und Zeichen.
  - **12 leere Kapitel** werden jetzt ausgelassen und protokolliert. Es sind die „Nimzo-Indisch – Detailhandbuch Schwarz“-Text-Kapitel aus „Nimzo Indisch Schwarz annotiert.pgn“.
  - **0 Kapitel** haben sich sonst verändert.
  - **32 zuvor still abgeschnittene Linien** stehen jetzt im Protokoll: 27 illegale Züge und 1 mehrdeutiger Zug in „Schachrepertoire Schwarz_namen_bereinigt.pgn“, 4 illegale Züge in „Nimzo Indisch Schwarz annotiert.pgn“.
- Offscreen-Abbildung von Startseiten-Hinweis und Protokollfenster geprüft.

## Sicherheitsanforderungen

- **Trainingsfunktionen:** unverändert. Gültige Kapitel werden bitgenau gleich übernommen (Test `test_existing_trees_and_training_unchanged_for_valid_chapters` sowie der Abgleich mit den echten Daten oben).
- **Nutzerdaten:** Gespeicherte Daten (Lernplan, Statistik, Notizen, Seiten-Zuordnung, Editor-Bäume) werden nicht verändert. Die automatisch erzeugten Bäume werden wie bisher bei jedem Start aus den PGN-Quellen neu gebaut; dabei fallen künftig die 12 leeren Kapitel weg. Neu geschrieben wird nur die Protokolldatei.
- **Kein Umbau:** Es kamen ein Modul und kleine Ergänzungen hinzu; der Aufbau bleibt.

## Verbleibende Risiken

1. **Abgeschnittene Varianten bleiben abgeschnitten.** Sie sind jetzt sichtbar, aber die fehlerhafte Stelle muss in der PGN-Datei selbst korrigiert werden. In deinen Daten betrifft das 32 Linien.
2. **Die 12 leeren Detailhandbuch-Kapitel** verschwinden aus „Alle Eröffnungen“. Sie hatten keine Züge und damit nichts zum Üben.
3. **Das Protokoll gilt nur für den Repertoire-Import.** Für „Partien auswerten“ bleibt es beim bisherigen Hinweis mit der Anzahl.
4. **Die Fehler-Erholung umgeht einen Fehler in python-chess.** Ändert eine künftige python-chess-Version das Verhalten des Lesers, schlagen die Regressionstests an.
5. **Nicht geprüft:** die gebaute App am echten Bildschirm und echte Stockfish-Läufe in diesem Auftrag. Die Engine-Pfade wurden mit der Ersatz-Engine getestet.
