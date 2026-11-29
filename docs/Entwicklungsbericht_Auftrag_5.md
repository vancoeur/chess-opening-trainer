# Entwicklungs- und Red-Team-Prüfbericht: Entwicklungsauftrag 5 – Eröffnungsdatenbank und Meisterpraxis

Stand: 29.11.2026 · Worktree-Zweig `claude/program-interface-overview-b4216c`, Basis `58a39bd` (= main, Auftrag 4
abgenommen) · **nicht** auf main, **nicht** gepusht · Produktionsversion in `/Applications` **unverändert** (Stand `027d6b3`).

## Commits und Tag

| Commit / Tag | Inhalt |
|---|---|
| Tag `auftrag4-abgenommen` → `58a39bd` | Sicherung des abgenommenen Stands von Auftrag 4 (lokal; Hochladen mit der nächsten Freigabe) |
| `2c149eb` | Kern: Datenbank-Client, Profile, Cache, Lauf, Vergleich, fehlende Gegnerzüge, ergänzende Analyse, Widerspruchskennzeichnung, Schema-Version 2 + Migration, CSV, jsonschema-Gegenprobe |
| `c961a4b` | Oberfläche: Datenbankleiste und -ansicht, Detailblock, Referenzpartien mit PGN-Abruf, ergänzende Analyse, Einstellungen; Begrenzungslogik präzisiert; Explorer-Seite auf dokumentierten Host; Echt-Integrationstests |
| `ed5e0fe` | Robustere Kennzeichnung »Praxis ⇔ Engine« (zwei Standardfehler); Beispielexport mit echten Meisterdaten |
| (dieser Commit) | Bericht |

Test-Bundle: `dist/Opening Trainer.app`, gebaut aus `ed5e0fe` (Git-Stempel im Paket), `codesign --verify` gültig,
Zertifikate (`certifi/cacert.pem`) und beide Schemadateien im Paket, Starttest mit Wegwerf-Datenordner ohne Fehler.

## 0. Restabnahme Auftrag 4

* **jsonschema** nach deiner Freigabe installiert (`pip install --user jsonschema`, Version 4.26.0, nur Testumgebung,
  nicht im App-Paket). Unabhängige Schemaprüfung (`Draft202012Validator`, inkl. `check_schema`) für alle Berichtsarten
  (vollständig, historienbezogen, abgebrochen, unvollständig, fehlgeschlagen) und den echten Beispielbericht aus
  Auftrag 4: **bestanden**; dieselbe Manipulation wird von beiden Validatoren erkannt.
* **Widersprüchliche Ergebnisse** (`theory_db.analysis_conflicts`): Prioritätsabweichung ursprüngliche Analyse ⇔
  Kontrollsuche bzw. ⇔ Referenzanalyse, anderer bester Zug in der Referenzanalyse. Export `own_moves[].conflicts`,
  Detailtext »⚠ Widersprüchliche Ergebnisse … — beide Ergebnisse bleiben unverändert erhalten«. Nichts wird
  überschrieben (Test).
* **Tag** `auftrag4-abgenommen` auf `58a39bd`. **Integration in main:** der Zweig baut direkt auf main auf
  (`58a39bd`), ein Fast-Forward ist konfliktfrei möglich. Produktionsversion nicht angefasst.

## 1. Bestandsaufnahme (vorhandener Explorer)

| Baustein | Fundstelle | Stand vor Auftrag 5 |
|---|---|---|
| Explorer-Seite (Seite 6) | `qt_app/main_window.py` `_build_explorer_page`, `_explorer_fetch`, `_on_explorer_reply`, `_render_explorer` | nur **Lichess-Spielerdatenbank** (`/lichess`, 12 Züge, keine Partien), Brett zum Durchklicken |
| Parser | `opening_trainer/explorer.py` `parse_explorer_response` | Summen + Züge (W/R/S), Eröffnungsname; ohne Durchschnittswertung, ohne Partien |
| Token | `_edit_lichess_token`, QSettings `lichess_token` | »🔑 Lichess-Token«, `Authorization: Bearer` |
| Cache | `_explorer_cache` | nur im Speicher, je FEN, ohne Quelle/Parameter im Schlüssel |
| Fehler | 401 (Token), 429 (»kurz warten«), Abbruch voriger Anfrage | vorhanden |
| Tests | `tests/test_explorer.py`, `test_explorer_nav.py`, `test_explorer_ui.py` | Parser, Navigation, 429-Meldung |
| Host | `explorer.lichess.ovh` | **nicht** der dokumentierte Host |

Entscheidung: Die vorhandene Seite bleibt (Durchklicken der Spielerdatenbank). Für die Theorieanalyse genügte sie
nicht (keine Meisterdatenbank, kein persistenter Cache, Schlüssel ohne Parameter, Qt-Netz im GUI-Thread, keine
Referenzpartien). Neu ist **ein** Client `opening_trainer/opening_db.py` (rein, ohne Qt, testbar), den die
Theorieanalyse nutzt; die Explorer-Seite verwendet jetzt den dokumentierten Host `explorer.lichess.org`.
Keine doppelte Fachlogik: Statistik, Cache, Fehlerzustände gibt es nur im neuen Modul.

## 2. API-Grundlage (offizielle Dokumentation)

Gelesen: OpenAPI-Spezifikation `lichess-org/api` v2.0.182 (`doc/specs/tags/openingexplorer/*.yaml`, Schemas
`OpeningExplorerMasters`, `…Lichess`, `…MastersGame`), README `lila-openingexplorer`. (lichess.org/api lieferte HTTP 403.)

| Punkt | Dokumentiert | Beobachtet (29.11.2026, echte Abfragen) |
|---|---|---|
| Endpunkte | `GET explorer.lichess.org/masters`, `/lichess`, `/player`, `/masters/pgn/{id}` | genutzt: masters, lichess, masters/pgn |
| Authentifizierung | alle Operationen `security: OAuth2` (Bearer); ob Pflicht, nicht ausgeführt | **/masters antwortete auch ohne und mit ungültigem Token** — die App verlangt trotzdem einen Token (Dokumentation) |
| Parameter masters | fen, play, since/until (`YYYY` oder `YYYY-MM`, Standard 1952-01 … 3000-12), moves (Std. 12, kein Maximum), topGames (≤ 15) | verwendet: fen, since, moves = 30, topGames = 5 |
| Parameter lichess | zusätzlich variant, speeds, ratings (0/1000/…/2500), topGames ≤ 4, recentGames ≤ 4, history | verwendet: variant, speeds, ratings, recentGames = 0 |
| Rate Limits | »nur eine Anfrage gleichzeitig«; 429 → mindestens 1 Minute warten; keine Zahlen | Client: eine Anfrage nach der anderen, ≥ 1 s Abstand; 429 → einmal 60 s warten, dann Lauf stoppen. Kein 429 aufgetreten |
| Referenzpartien | id, winner, white/black {name, title?, rating}, year, month — **kein Turnier, kein Link** | genau so; Turnier/Ort stehen nur in der PGN (`/masters/pgn/{id}` lieferte `[Event "Clutch Chess: Champions"] [Site "Saint Louis USA"]`) |
| Zeitraum der Meisterdatenbank | **nicht dokumentiert** (nur Filter-Standardwerte) | Grundstellung: 2.997.412 Partien; bis 1960 nur 94 — Zeitraumfilter wirkt |
| FEN / Zugfolge | fen = Ausgangsstellung, play = UCI-Züge danach | Abfrage per FEN (Explorer ist stellungsbezogen) |

Nicht verwendet, weil nicht dokumentiert: Links zu Meisterpartien, Turnier- oder Datumsangaben außerhalb `year/month`.

## 3.–4. Stellungsbezogene Abfrage, Profile

* Je **eindeutiger** Stellung des Berichts eine Abfrage (Zugumstellungen nur einmal, Test). Ergebnis
  (`opening_db.DbResult`): Partien gesamt, Weiß/Remis/Schwarz, Erfolgsquote beider Farben, Fortsetzungen mit
  Partien, Anteil, W/R/S, Erfolgsquoten, Durchschnittswertung, Referenzpartien, Eröffnung, Zeitraum/Parameter,
  Abrufzeitpunkt, Quelle.
* **Erfolgsquote** = (Siege + ½ Remis) / Partien (`opening_db.score`, Test mit 500/300/200 → 65 % / 35 %).
* **Partien der Stellung ≠ Summe der Fortsetzungen:** `games_total` vs. `returned_games`; `list_limited` = API
  lieferte so viele Züge wie angefragt; `uncovered_games` = Partien ohne zurückgegebene Fortsetzung (Grund nennt die
  API nicht). Im Beispiel: Startstellung 2.997.412 = Summe der 20 Züge; eine simulierte Stellung 976 von 1.000.
* **Profile** (`DbSettings.profiles`, Dialog »Datenbank-Einstellungen …«, `opening_db_settings.json`):
  A historisch (Meister, gesamter Zeitraum) · B modern (Meister ab 2015, einstellbar) · C aktuell (Meister, letzte
  5 Kalenderjahre inkl. laufendem = ab 2022, einstellbar) · D praktisch (Lichess-Spieler, Wertung 2000/2200/2500,
  Bedenkzeit Blitz/Schnell/Klassisch, einstellbar). Nur dokumentierte Parameter; ungültige Werte werden abgelehnt.

## 5.–6. Vergleich und fehlende Gegnerzüge

* `theory_db.own_comparison`: Häufigkeit und Erfolgsquote des Repertoirezugs und aller Alternativen,
  Stichprobengröße (»kleine Stichprobe« < Mindestpartien), vorhandene Stockfish-Bewertung **mit Grundlage**
  (multipv / root_moves / ergänzende DB-Analyse), Merkmale: Stellung nicht in der Datenbank, Repertoirezug nicht in
  der Liste (begrenzt oder nicht gespielt), kleine Stichprobe, häufigster Zug = / ≠ Engine-Bester, Repertoirezug
  = häufigster, **Praxis und Engine gegenläufig** (nur ab 30 cp Engine-Unterschied und wenn die Erfolgsquoten
  um ≥ 3 Prozentpunkte UND ≈ zwei Standardfehler auseinanderliegen — Kleinst-Stichproben wie 1.Sa3 mit 20 Partien
  lösen das nicht mehr aus; beim Red-Team gefunden und korrigiert).
  Seltene Züge werden **nicht** abgewertet, hohe Erfolgsquoten **nicht** als Beweis gewertet (Hinweistext in
  Oberfläche und Export).
* `theory_db.opponent_missing`: alle Datenbankzüge des Gegners, die im gewählten Repertoire fehlen, plus
  Engine-kritische Kandidaten auch ohne Datenbankeintrag. Klassen: häufig (≥ 5 %), selten, Engine-kritisch,
  häufig + Engine-kritisch, zu wenige Partien (< 20). Schwellen einstellbar; Engine-kritische Züge werden nie
  ausgefiltert. Immer »Untersuchungskandidat, keine bestätigte Repertoirelücke«.

## 7. Ergänzende Stockfish-Analyse

`theory_db.supplemental_analysis`: Datenbankzüge (≥ Häufigkeitsschwelle oder ≥ Mindestpartien) **ohne** vorhandene
Bewertung werden einzeln per **root_moves** bewertet (Profil der Seite, Suchbedingungen und Engine-Fingerabdruck
gespeichert, `basis = db_supplemental_root_moves`). Ergebnisse werden **angehängt**, nie in die Theorieanalyse
geschrieben (Test: Theorie-Zeilen vorher = nachher). Knopf für die gewählte Stellung oder alle.

## 8. Referenzpartien

Dialog »Referenzpartien …«: Spieler (Titel, Wertung), Jahr/Monat, Ergebnis, Zug, Partie-ID — genau wie geliefert;
fehlende Angaben werden als »unbekannt«/»—« gezeigt, nie erraten. Turnier und Link: ausdrücklich »liefert die API
nicht«. **Vollständige Partie** per `/masters/pgn/{id}` laden (nur Meisterpartien dokumentiert) und speichern (nie
überschreiben). 404 → »Partie nicht gefunden«.

## 9. Datenbank-Cache

`opening_db.DbCache` (`opening_db_cache.json` im Datenordner): Schlüssel = SHA-256 über Quelle + **alle**
Abfrageparameter (FEN ohne Zugzähler, Zeitraum, Filter, Kandidaten- und Partienbegrenzung) + Host. Gespeichert nur
erfolgreiche Abfragen (mit/ohne Partien) samt Abrufzeitpunkt — **nie Fehler**. Veraltet nach einstellbaren Tagen
(Standard 90); Auswahl »Cache nutzen / veraltete neu laden / alles neu laden«. Beschädigte Datei → Kopie sichern,
leer weiter. Zustände eindeutig: `ok` (Partien), `empty` (erfolgreich, 0 Partien), `failed` (mit Art:
network/timeout/http/rate_limited/auth/invalid_response), `not_queried`, dazu `stale`, `list_limited`.
**Fehlgeschlagen/nicht abgefragt tragen keine Zahlen** und werden überall als »keine Aussage über die
Meisterpraxis« angezeigt.

## 10. Oberfläche

Theorieanalyse-Seite, neue Zeile »Datenbank«: Profil, Cache-Modus, »Meisterpraxis abfragen« (Hintergrund,
abbrechbar), »Stockfish: Datenbankzüge nachanalysieren«, »Referenzpartien …«, »Datenbank-Einstellungen …«,
»🔑 Lichess-Token«. Neue Ansicht **»Datenbank (Meisterpraxis)«**: je Stellung Befund, Abfragestatus, Kapitel, Pfad,
wer am Zug, Repertoirezug, Partien, häufigste Fortsetzung, Anteil/Erfolg des Repertoirezugs, fehlende Kandidaten
nach Klassen, Abrufzeit. Auswahl → Brett + Detailtext (Repertoirezug, Engine-Kandidaten, Meisterfortsetzungen mit
Anteil/Erfolg/Engine, fehlende Kandidaten, Quelle/Zeitraum/Abruf/Cache/veraltet). Läuft auf einem geladenen
Bericht — **ohne** Engine-Neuberechnung.

## 11. Export

Schema-Version **2** (`theory-export-v2.schema.json`): + `database`, + `own_moves[].conflicts`. Version 1 wird weiter
gelesen und gegen Schema 1 geprüft; **Migration** dokumentiert (`docs/EXPORT_FORMAT.md` Abschnitt 6): die alte Datei
bleibt byte-gleich, Speichern/Export schreibt eine neue Datei der Version 2, Engine-Ergebnisse unverändert (Test mit
dem echten Bericht aus Auftrag 4). Neue CSV-Tabellen: `db_positions`, `db_moves`, `db_comparisons`, `db_missing`,
`db_reference_games`, `db_supplemental`. Automatische Prüfung (`export_schema.database_problems`): Zähler, W+R+S,
nachgerechnete Erfolgsquoten, Statuslogik, Summe der Fortsetzungen, Abrufzeitpunkt, Stellungskennungen,
**keine Vermischung der Quellen**.

## 12. Red-Team

| Prüfpunkt | Ergebnis / Beleg |
|---|---|
| Zugumstellungen / Mehrfachstellungen | eine Abfrage je eindeutiger Stellung, Ergebnis in allen Kapiteln gleich (Test) |
| Unvollständige Kandidatenlisten | `list_limited` + `uncovered_games`; **Befund:** erste Fassung meldete »Liste begrenzt«, obwohl nur 4 von 30 Zügen kamen — korrigiert |
| Kleine Stichproben | Kennzeichnung < Mindestpartien; **Befund:** »Praxis ⇔ Engine«-Merkmal schlug bei 20-Partien-Zügen an — jetzt Standardfehler-Prüfung |
| Falsche Erfolgsquoten | Formel getestet; Export-Prüfung rechnet jede Quote nach und erkennt Manipulation |
| Repertoirefarben | Schwarz-Repertoire: Erfolgsquote aus Schwarz-Sicht (Test) |
| Netzwerkunterbrechung / Zeitüberschreitung | `failed` mit Art `network`/`timeout`, keine Zahlen, nicht gecacht (Tests) |
| HTTP-Fehler, Rate Limit | 500/503 → `failed`; 429 → 60 s warten, ein Wiederholungsversuch, danach Stopp, Rest `not_queried` (Tests); 401/403 → `auth`, Lauf stoppt |
| Leere Ergebnisse | eigener Status `empty` (simuliert und **real**: Unsinnsstellung, Alapin 4…Lg4, Schäfermatt-Stellung) |
| Veraltete Cache-Einträge | Alter je Eintrag, gezielt nur veraltete neu laden (Test) |
| Vermischung der Quellen | Quelle in Ergebnis, Cache-Schlüssel, Export; Prüfung erkennt fremde Quelle (Test) |
| Datenbankkandidaten außerhalb MultiPV | ergänzende root_moves-Analyse, eigene Grundlage (Test, real 120 Züge) |
| Export und Wiederherstellung | Feld-für-Feld (DB-Ergebnisse + ergänzende Analysen), Export → Laden → Export identisch |
| Rückwärtskompatibilität | Bericht Version 1 öffnen, prüfen, migrieren, Original byte-gleich (Test) |
| Engine-Ergebnisse unverändert | Theorie-Zeilen und Repertoirebäume vor/nach Datenbankabfrage und ergänzender Analyse gleich (Tests) |

## Testergebnisse — getrennt nach simuliert und real

**Simuliert (normale Suite):** `QT_QPA_PLATFORM=offscreen python3 -m pytest -q` → **786 bestanden, 6 übersprungen**
(die 6 = echte Datenbanktests, nur auf Wunsch). Neu: `tests/test_opening_db.py` (34, simulierte API-Antworten),
`tests/test_theory_db_ui.py` (9, Oberfläche mit simulierter API), jsonschema-Gegenproben und Migrationstest in
`tests/test_theory_export_redteam.py`.

**Real (Lichess, 29.11.2026, mit deinem Token, ≈ 10 Anfragen):** `OT_REAL_DB=1 … tests/test_opening_db_real.py` →
**6/6 bestanden**: Meister nach 1.e4 (> 100.000 Partien, Summenregel, Referenzpartie mit Namen), Zeitraumfilter
(»aktuell« < »historisch«), leere Stellung, Spielerdatenbank getrennt (Quelle `lichess`), PGN einer Meisterpartie +
404 für unbekannte ID, ungültiger Token (Verhalten: Abfrage gelang — undokumentiert, deshalb nur protokolliert).
**Stockfish 18 (real):** bestehende Integrationstests grün; ergänzende Analyse im Beispiel real (120 Züge).

## Beispielexport mit realen Meisterdaten

`docs/beispiel_export_auftrag5/Theorieanalyse_Meisterpraxis_Beispiel/` — Testrepertoire aus Auftrag 4 (4 Kapitel),
Engine-Analyse aus Auftrag 4 (unverändert übernommen), **echte** Abfrage der Meisterdatenbank (Profil historisch,
35 Stellungen, 35 Anfragen, 41 s, 33 mit Partien, 2 ohne, 0 Fehler), ergänzende Stockfish-Analyse (Profil Theorie,
d22, 120 Datenbankzüge per root_moves). Dateien: `bericht.json` (Schema 2), 11 CSV-Tabellen, annotierte PGN,
Schemadatei. Prüfung: eigene Prüfung und jsonschema ohne Befund, PGN-Rückimport identisch.
Schachlich auffällig (Untersuchungskandidaten, keine Entscheidungen):
* Alapin `4…Lg4`: **0 Meisterpartien** (Status »keine Partien«) — passt zum Engine-Befund (5.Dxg4 gewinnt eine Figur).
* Alapin nach `4…Sf6 5.Sf3`: `5…Lg4` in **39 %** der Meisterpartien, im Testrepertoire nicht enthalten (häufig).
* `2.Lc4` gegen 1…e5: nur 2,9 % der Meisterpartien (Hinweis, keine Abwertung); 2.Dh5: 49 Partien.

## Abgrenzung (Abschnitt 13)

Keine automatischen Repertoireentscheidungen, keine Lösch-/Ersetzungen, keine neuen Variantenbäume, keine
Übernahme populärer Züge, keine Gesamtempfehlung — alles Auftrag 6 vorbehalten.

## Verbleibende Risiken und API-Einschränkungen

* **Token-Pflicht unklar:** dokumentiert OAuth2, beobachtet auch ohne Token erfolgreich. Die App verlangt einen
  Token; ändert Lichess das Verhalten, greift die Meldung »Zugriff verweigert (HTTP 401/403)«.
* **Keine Rate-Limit-Zahlen dokumentiert:** konservativ 1 Anfrage/s; ein ganzes Repertoire (≈ 600 Stellungen)
  braucht daher ≈ 10–12 Minuten beim ersten Mal, danach Cache.
* **Zeitraum der Meisterdatenbank und Mindestwertung nicht dokumentiert** — keine Aussage darüber im Programm.
* **Kein Turnier/Link in der API**; Turnier nur über die PGN. Links zu Meisterpartien werden nicht erzeugt.
* **Kandidatenliste auf 30 Züge** begrenzt (einstellbar 1–100); Maximum der API ist nicht dokumentiert.
* **Stellungsbasiert:** der Explorer kennt keine Zugfolge-Unterschiede; bei historienbezogenen Läufen liefert er für
  gleiche Stellungen dieselben Zahlen.
* **Erfolgsquote/Stichprobe:** Standardfehler-Näherung ohne Remis-Varianz (eher vorsichtig); Spielstärke-Unterschiede
  (Durchschnittswertung) werden angezeigt, aber nicht herausgerechnet.
* **Netzzugriff im App-Paket** nutzt Python/urllib mit gebündelten Zertifikaten (certifi) — im Test-Bundle bitte
  einmal real prüfen (Abnahme-Schritt).
* **Tag `auftrag4-abgenommen`** ist nur lokal; Hochladen zusammen mit der Freigabe von Auftrag 5.
