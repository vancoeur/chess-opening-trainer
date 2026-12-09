# Fixierte Abhängigkeiten

| Paket | Version | Warum fixiert |
|---|---|---|
| python-chess (`chess`) | **1.11.2** | Der PGN-Leser dieser Version setzt nach einem illegalen Zug in einer Nebenvariante seine interne Stellung nicht zurück und lehnt danach gültige Züge ab. `opening_trainer/pgn_errors.py` (`_TracingBuilder.begin_parse_san`) umgeht das, indem jeder Zug vorab geprüft und nur der Rest der fehlerhaften Variante übersprungen wird. Die Umgehung nutzt die Besucher-Schnittstelle (`begin_parse_san`, `begin_variation` mit `SKIP`, `end_variation`), deren Verhalten sich in anderen Versionen ändern könnte. Zweitens: Wird eine noch rechnende Engine weggeworfen, ruft die Bibliothek beim Aufräumen `AnalysisResult.set_exception` auf ein schon erledigtes Ergebnis auf; unter Python 3.14 bricht das Aufräumen mit `InvalidStateError` ab und der Engine-Faden läuft ewig weiter. `opening_trainer/chess_compat.py` (beim Laden von `opening_trainer` installiert) überspringt diesen Aufruf, wenn das Ergebnis schon feststeht. |
| Stockfish | 18 (arm64), mitgeliefert | Wird beim Bauen aus Homebrew übernommen (`build_app.sh`) und ist nicht im Git. Die App liest Name und Netz der Engine aus und nutzt sie als Teil des Zwischenspeicher-Schlüssels. |

## Vor einem Update von python-chess

1. Die Version in `requirements.txt` anheben.
2. `QT_QPA_PLATFORM=offscreen python3 -m pytest -q` ausführen. `test_python_chess_version_is_pinned` schlägt absichtlich fehl.
3. Prüfen, dass `tests/test_qa_pgn_engine.py` (Fehler-Erholung, Variantenpfad, Tiefe) unverändert grün ist.
4. Erst dann `EXPECTED_CHESS_VERSION` im Versions-Test anpassen.
