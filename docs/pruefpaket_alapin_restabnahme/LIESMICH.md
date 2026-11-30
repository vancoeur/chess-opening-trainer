# Prüfpaket Alapin-Beispiel — bestätigte und validierte Repertoireänderung (Restabnahme Auftrag 6)

Erzeugt am 30.11.2026 mit Programmstand `2fef2f8`, **echtem Stockfish 18** (aus dem Test-Bundle) und der **echten
Lichess-Meisterdatenbank** (Profil »historisch«). Alle Schritte wurden tatsächlich ausgeführt — derselbe Ablauf wie im
Revisionsarbeitsplatz der App; das Erzeugungsskript liegt bei (`erzeugt_mit_make_alapin_package.py`), der Ablauf steht
in `Protokoll.txt`.

| Datei | Inhalt |
|---|---|
| `Testrepertoire_Weiss.pgn` | **ursprüngliche PGN** (byte-gleich mit `docs/beispiel_revision_auftrag6/Testrepertoire_Weiss.pgn`, nach dem Lauf unverändert) |
| `Testrepertoire_Weiss_revidiert_2026-11-30.pgn` | **revidierte PGN** (5.Sf3 → 5.Dxg4) |
| `Unterschied_zur_Ausgangsfassung.md` | Unterschied alte/neue Fassung (entfernte/hinzugefügte Variante, keine unbeabsichtigten Verluste) |
| `Fassungsvergleich.json` | **Fassungsvergleich** nach erneuter Analyse der neuen Fassung |
| `Theorieanalyse_Ausgangsfassung_mit_Revision/bericht.json` | **Analyseexport mit bestätigter Änderung und Validierungsnachweis** (Schema 3: `revision.confirmed_changes`, `revision.validations` = neue Fassung + Fassungsvergleich, `revision.final_status`); dazu CSV, `revisionsbericht.md`, annotierte PGN |
| `Theorieanalyse_NeueFassung/` | Analyseexport der revidierten Fassung |
| `theory-export-v3.schema.json` | **zugehöriges JSON-Schema** (identisch mit dem Programm) |
| `revision_state.json` | gespeicherter Bearbeitungsstand (Status, Kommentar, Kandidatenvergleich, Vorschlag mit Fingerabdrücken, Nachweise) |

**Ablauf und Ergebnis**
1. Befund Alapin 4…Lg4 **5.Sf3**: Klassen A, B, I — »dringend«; A: gravierender Bewertungsverlust 470 cp gegenüber
   5.Dxg4, *taktisch belegt: verpasster Materialgewinn*.
2. Status »In Untersuchung« → Kandidatenvergleich unter Referenzbedingungen (Tiefe 30, MultiPV 3, 1 Thread, 512 MB,
   Hash geleert, vollständig): **5.Dxg4 +4.63**, 5.Se2 +0.28, 5.Sf3 ±0.00.
3. Vorschlag »Repertoirezug ersetzen« 5.Sf3 → 5.Dxg4 (mit Fingerabdruck von Datei und Kapitel) → **bestätigt**.
4. Neue Fassung erzeugt (Original byte-gleich) → Nachweis `new_version`.
5. Neue Fassung erneut analysiert (Engine vollständig, Datenbank vollständig) → Fassungsvergleich: **Befund behoben**,
   keine neuen kritischen Stellungen, vollständig untersucht → Nachweis `version_comparison`.
6. Abschlussstufen im Export: ✓ Analyse vollständig · ✗ Befunde bearbeitet (10 weitere Befunde des Testrepertoires
   bewusst nicht entschieden) · **✓ Änderungen validiert** · ✗ abschließend revidiert (folgt aus Stufe 2).
7. **Wiederherstellung nach Neustart:** Bearbeitungsstand aus `revision_state.json` neu geladen und Bericht neu
   geöffnet → Bearbeitungsstand, bestätigte Änderung, Nachweise und Abschlussstufen **identisch**; erneuter Export
   gültig. Zusätzlich automatisch mit zwei getrennten Programmfenstern geprüft
   (`tests/test_restabnahme_a6.py::test_revision_state_with_validation_survives_program_restart`).

Prüfung: beide `bericht.json` gegen `theory-export-v3.schema.json` mit `jsonschema` gültig; eigene Konsistenzprüfung
ohne Befund. Kein Lichess-Token in irgendeiner Datei.
