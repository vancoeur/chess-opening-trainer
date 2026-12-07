# Installationsprotokoll Produktionsfreigabe — 30.11.2026

Freigabe durch Achim nach bestandener externer Abschlussprüfung (Aufträge 5 und 6, Restabnahme, Prüfnotiz 5.Sf3).

## Installierter Programmstand

| Punkt | Wert |
|---|---|
| Version | 1.6.3 (Versionsnummer unverändert; keine Veröffentlichung) |
| Installierter Programm-Commit | **`1cfdc0900736dcaa676dcfdf1e0afaac5e4590bd`** (`1cfdc09`) |
| Zweig | `main` (Fast-Forward von `58a39bd`, 22 Commits aus `claude/program-interface-overview-b4216c`); danach nur dieses Protokoll + Stand in CLAUDE.md (Dokumentation, kein Programmcode) |
| Bauvermerk im Programm | `1cfdc09…` (sauber, ohne „+dirty“) |
| Ort | `/Applications/Opening Trainer.app` |
| GitHub | **nicht hochgeladen** (`origin/main` = `58a39bd`) |

## Ablauf und Prüfungen

| Schritt | Ergebnis |
|---|---|
| 1. Sicherung | `~/Documents/OpeningTrainer-Produktionssicherung_2026-11-30/`: vorherige App (Stand `027d6b3`, Signatur gültig), Nutzerdaten (`Application Support - Opening Trainer`, inhaltsgleich geprüft, Prüfsummen in `Nutzerdaten_SHA256.txt`), Einstellungen (`Preferences/*.plist`) |
| 2. Git-Status | Arbeitszweig sauber bis auf den absichtlich nicht eingecheckten Prüfpaket-Ordner mit echten Daten; Haupt-Checkout sauber, `main` = `origin/main` = `58a39bd` |
| 3. Überführung nach main | `git merge --ff-only` → `main` = `1cfdc09` |
| 4. Volle Testsuite auf main | **883 bestanden**, 6 übersprungen (opt-in), 0 fehlgeschlagen |
| 5. Produktions-Bundle | `./build_app.sh` erfolgreich; `codesign --verify --deep --strict` gültig; Schema im Bundle identisch; Selbsttest im Bundle **14/14** |
| 6. Ersetzen | Produktions-App lief nicht; alte App entfernt, neue mit `ditto` installiert; Signatur nach Installation gültig |
| 7. Start und Daten | App startet; Startseite zeigt die bestehenden Daten (46 Repertoires, 6155 Stellungen, 293 heute fällig); Seite „Theorieanalyse“ mit Arbeitsschritten ①②③ und Zeile „Abschluss“ vorhanden; Selbsttest der **installierten** App 14/14 |

**Nutzerdaten nach dem Start:** Lernplan (`position_schedule.json`), Trainingsstatistik, Einstellungen, Seitenzuordnung,
alte Sicherungsdateien — **byte-gleich** mit der Sicherung. `repertoire_trees.json` wird bei jedem Start aus den
PGN-Quellen neu aufgebaut (so auch zuletzt mit der alten Version am 29.11. 16:44): **inhaltlich identisch** (312 Bäume,
gleiche Züge, Kommentare, Kopfzeilen, Reihenfolge), nur die internen Kennnummern sind neu vergeben; keine andere Datei
verweist auf sie. `pgn_fehlerprotokoll.txt`: nur der Zeitstempel in der ersten Zeile neu.
Ein Analyse-Zwischenspeicher bestand in den Produktionsdaten noch nicht (die Theorieanalyse wurde bisher nur mit
Testdaten genutzt); die Testdaten mit 624 Analysen liegen weiter in `~/Documents/OpeningTrainer-Testdaten/`.

## Rückkehr zur vorherigen Version

1. Opening Trainer beenden (⌘Q).
2. Im Terminal:
   - `rm -rf "/Applications/Opening Trainer.app"`
   - `ditto ~/Documents/OpeningTrainer-Produktionssicherung_2026-11-30/"Opening Trainer.app" "/Applications/Opening Trainer.app"`
3. Nur falls auch die Daten zurück sollen (normalerweise nicht nötig — die neue Version verändert sie nicht):
   `ditto ~/Documents/OpeningTrainer-Produktionssicherung_2026-11-30/"Application Support - Opening Trainer" ~/Library/Application\ Support/Opening\ Trainer`
4. Code-Stand der vorherigen Installation: `58a39bd` (Tag `auftrag4-abgenommen`; das alte Bundle war aus `027d6b3`).

## Offen (nicht Teil dieser Freigabe)

* Hochladen zu GitHub (`git push` inkl. Tags `auftrag4-abgenommen`, `auftrag5-selbsttest`) — wartet auf Achims Wort.
* Veröffentlichung einer neuen Versionsnummer — nur über `tools/release.sh`, nur auf Wunsch.

---

# Nachtrag 01.12.2026 — Korrektur Sprachwechsel installiert

Abnahme durch Achim im Test-Bundle `b03a445`, danach Installation.

| Schritt | Ergebnis |
|---|---|
| Sicherung | `~/Documents/OpeningTrainer-Produktionssicherung_2026-12-01_vor_b03a445/` (App `1cfdc09`, Signatur gültig; Nutzerdaten inkl. Analyse- und Meister-Zwischenspeicher; Einstellungen) |
| Übernahme | `main` Fast-Forward `b2274aa` → **`b03a445`** |
| Tests auf main | 893 bestanden, 6 übersprungen, 0 fehlgeschlagen; Testlauf verändert keine echten Einstellungen mehr |
| Bundle | Bauvermerk `b03a445…` (sauber), Signatur gültig, Selbsttest 14/14 |
| Installation | App vorher regulär beendet; ersetzt; Signatur gültig; Selbsttest der installierten App 14/14 |
| Start/Daten | Startseite mit 46 Repertoires / 6155 Stellungen; Theorieseite mit neuem Hinweis am Datei-Feld; Lernplan, Statistik, Einstellungen, Zwischenspeicher byte-gleich; Repertoire-Bäume wie bei jedem Start neu aufgebaut, inhaltlich identisch (312) |

**Rückkehr:** wie oben, mit dem Ordner `OpeningTrainer-Produktionssicherung_2026-12-01_vor_b03a445`.

---

# Nachtrag 01.12.2026 abends — Design Schritt 1 + 2 installiert

Abnahme durch Achim im Test-Bundle `14af742` (inkl. Korrektur der Explorer-Zeilen).

| Schritt | Ergebnis |
|---|---|
| Sicherung | `~/Documents/OpeningTrainer-Produktionssicherung_2026-12-01_vor_14af742/` (App `b03a445`, Signatur gültig; Nutzerdaten inkl. Zwischenspeicher; Einstellungen) |
| Stand | `main` = **`14af742`**: runde Form für alle Bedienelemente, Zugfolgen »wie im Buch« im Repertoire-Baum, Explorer-/Listenzeilen nicht mehr abgeschnitten |
| Tests auf main | 910 bestanden, 6 übersprungen, 0 fehlgeschlagen |
| Bundle | Bauvermerk `14af742…` (sauber), Signatur gültig, Selbsttest 14/14 |
| Installation | App vorher regulär beendet; ersetzt; Signatur gültig; Selbsttest der installierten App 14/14 |
| Daten | Lernplan, Statistik, Einstellungen, Zwischenspeicher byte-gleich; Repertoire-Bäume wie bei jedem Start neu aufgebaut, inhaltlich identisch (312) |

**Rückkehr:** wie oben, mit dem Ordner `OpeningTrainer-Produktionssicherung_2026-12-01_vor_14af742`.

---

# Nachtrag 01.12.2026 spät — Farben »Modern macOS«, Notation englisch, Variantenname lesbar

Abnahme durch Achim im Test-Bundle `5b8c261`.

| Schritt | Ergebnis |
|---|---|
| Sicherung | `~/Documents/OpeningTrainer-Produktionssicherung_2026-12-01_vor_5b8c261/` (App `14af742`, Signatur gültig; Nutzerdaten; Einstellungen) |
| Stand | `main` = **`5b8c261`**: eine Akzentfarbe (Blau) für Hell/Dunkel, alle Schrift/Grund-Paare ≥ 4,5 : 1 (Test), keine festen Farben in der Oberfläche (Test), Notation überall englisch (Test), Variantenname bei Auswahl lesbar, Editor-Markierung im Dunkel-Modus lesbar |
| Tests auf main | 916 bestanden, 6 übersprungen, 0 fehlgeschlagen |
| Bundle / Installation | Bauvermerk `5b8c261…` (sauber), Signatur gültig; installiert, Signatur gültig; Selbsttest der installierten App 14/14 |
| Daten | alle Dateien byte-gleich außer den bei jedem Start neu erzeugten (Repertoire-Bäume inhaltlich identisch, 312; PGN-Fehlerprotokoll nur Zeitstempel) |

**Rückkehr:** wie oben, mit dem Ordner `OpeningTrainer-Produktionssicherung_2026-12-01_vor_5b8c261`.

---

# Nachtrag 07.12.2026 — Lernen ehrlich, Grün nur für eigene Züge, 5 neue/Tag

| Schritt | Ergebnis |
|---|---|
| Sicherung | `~/Documents/OpeningTrainer-Produktionssicherung_2026-12-07_vor_ae41563/` (App `25f97dd`, Signatur gültig; Nutzerdaten byte-gleich geprüft; beide Einstellungs-Bereiche) |
| Stand | `main` = **`ae41563`**: neue Stellung blau gezeigt + nachspielen, kein Treffer, Nachfrage am Rundenende; richtig = kurz grün (Brett + Zeile); gezeigt = blau; 5 neue Stellungen je Seite und Tag |
| Tests | 1063 bestanden, 6 übersprungen, 0 fehlgeschlagen |
| Bundle / Installation | Bauvermerk `ae41563…`, Signatur gültig; App vorher regulär beendet; installiert, Signatur gültig; Selbsttest der installierten App 14/14 (Wegwerf-Daten) |
| Daten | Nutzerdaten unverändert; Einstellungen-Prüfwert vorher = nachher (`44b9ff7c…`) |

**Rückkehr:** wie oben, mit dem Ordner `OpeningTrainer-Produktionssicherung_2026-12-07_vor_ae41563`.
