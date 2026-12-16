# Opening Trainer

[English](README.md) · **Deutsch**

[![Auf Ko-fi unterstützen](https://img.shields.io/badge/Ko--fi-Projekt%20unterst%C3%BCtzen-FF5E5B?logo=ko-fi&logoColor=white)](https://ko-fi.com/vancoeur)

Ein persönlicher Schach-**Eröffnungstrainer** für den Mac — übe deine eigenen
Repertoires (Weiß und Schwarz) mit **Spaced Repetition**, baue und korrigiere sie
in einem eingebauten **Editor** (samt Varianten), wiederhole gezielt Fehlzüge und
lass dein Material *und* deine gespielten Partien von **Stockfish** prüfen.

> Moderne Qt/PySide6-Oberfläche. Stockfish ist fest eingebaut — die App läuft
> eigenständig, ohne weitere Installation. Die Oberfläche gibt es auf
> **Deutsch und Englisch**.

![Screenshot — Opening Trainer auf Deutsch: der Repertoire-Baum mit der neuen Seitenleiste](docs/screen-de.png)

*Moderne Oberfläche mit fester Seitenleiste. **Hell oder dunkel** (Ansicht → Erscheinungsbild) und **Deutsch oder Englisch** (Ansicht → Sprache). Hier auf Deutsch, hell — das [gleiche Fenster auf Englisch](docs/screen-en.png).*

## Download (fertige App)

**[⬇ Neueste Version herunterladen](https://github.com/vancoeur/chess-opening-trainer/releases/latest)** — entpacken und `Opening Trainer.app` in den Ordner `Programme` ziehen. Benötigt einen Mac mit **Apple Silicon** (M1 oder neuer); Intel-Macs werden von diesem Build nicht unterstützt.

> Der **[Änderungsverlauf](CHANGELOG.md)** (englisch) listet, was in jeder Version dazugekommen oder erweitert wurde.

> **⚠️ Wichtig — erster Start (Gatekeeper):**
> Die App ist **nicht signiert/notarisiert** (freies Open-Source-Projekt ohne
> Apple-Developer-Abo). macOS **blockiert deshalb den ersten Start**. Auf
> Apple-Silicon-Macs erscheint dabei oft die Meldung *„Opening Trainer" ist
> beschädigt und kann nicht geöffnet werden* — **die App ist NICHT beschädigt**,
> das ist nur Apples Sperre für unsignierte Programme aus dem Internet.
>
> **Sicherer Weg — die Quarantäne-Markierung entfernen (Terminal):**
> 1. **Terminal** öffnen (Programme → Dienstprogramme → Terminal).
> 2. Diesen Befehl tippen — oder kopieren —, aber **noch nicht** Enter drücken:
>    ```
>    xattr -dr com.apple.quarantine
>    ```
> 3. Einmal die **Leertaste** drücken — hinter dem Befehl **muss** ein Leerzeichen stehen.
> 4. Die App **`Opening Trainer.app` aus dem Finder in das Terminal-Fenster ziehen.** Der Pfad wird automatisch hinter dem Leerzeichen eingefügt.
> 5. **Enter** drücken. Danach die App per **Doppelklick** öffnen.
>
> Die fertige Zeile sieht dann etwa so aus (Pfad je nach Speicherort):
> ```
> xattr -dr com.apple.quarantine /Users/du/Downloads/Opening\ Trainer.app
> ```
> *Abkürzung:* Liegt die App im **Downloads**-Ordner unter ihrem Originalnamen, kannst du stattdessen diese ganze Zeile einfügen und Enter drücken:
> ```
> xattr -dr com.apple.quarantine ~/Downloads/"Opening Trainer.app"
> ```
>
> **Weg über die Oberfläche:** die App einmal öffnen, die Warnung wegklicken, dann
> **Systemeinstellungen → Datenschutz & Sicherheit** öffnen, nach unten zu
> *„… wurde blockiert…"* scrollen und **„Dennoch öffnen"** klicken. (Auf neueren
> macOS-Versionen umgeht der alte Rechtsklick → *Öffnen* das nicht mehr.)
>
> Das ist **nur einmal** nötig — danach startet die App ganz normal per Doppelklick.

Die App bringt **drei Beispiel-Eröffnungen** mit (Italienische Partie, Caro-Kann, Damengambit Abgelehnt) — du kannst also sofort alles ausprobieren und dein eigenes PGN-Repertoire laden, wann immer du so weit bist. Die Oberfläche folgt der Systemsprache (Deutsch/Englisch) und lässt sich jederzeit umschalten.

## Was die App kann

- **Start — Repertoire aufbauen:** die Startseite zeigt die **nächste Lücke**, also eine
  Stelle, an der eine Linie endet, obwohl du am Zug bist, mit einem Klick in den Editor genau
  dorthin (frühe Lücken zuerst). Bei leerem Programm fragt sie, wie du anfangen willst:
  PGN-Datei laden, Züge am Brett eintragen oder die Beispiele ansehen.
- **Heute fällig — tägliche Wiederholung (Spaced Repetition):** wie viele Stellungen dran
  sind, ein Knopf für alle, eine Tabelle **je Eröffnung** mit eigenem Knopf, Schwächen, Blitz,
  die nächste Stellung am Brett und wie sicher dein Repertoire sitzt. Geübt wird in
  Zugfolgen; transponierende Linien teilen sich eine Karte, nichts wird doppelt abgefragt.
  Am Ende der Runde fasst ein **Abschluss** ehrlich zusammen, was auf Anhieb saß, was
  gewackelt hat und was neu gelernt wurde.
- **Repertoire-Baum, nach Eröffnungsnamen gruppiert:** dein ganzes Repertoire als
  **aufklappbarer Baum**, gruppiert nach den **benannten Varianten** — erkannt über
  eine eingebaute **ECO-Eröffnungsdatenbank** (z. B. *Caro-Kann Defense: Advance
  Variation*, *Sicilian Defense: Alapin Variation*). Markierst du eine **Variante**,
  eine **Stellung** oder das **ganze Repertoire**, **übt ein einziger Knopf genau
  das** — kein Rätselraten. **Lücken** (⚠ Linien, in denen du am Zug bist, aber keine
  Antwort hinterlegt ist) fallen sofort auf, und ein Klick bringt dich an genau die
  Stelle im Editor.
- **Blitz-Auffrischung** — ein **60-Sekunden-Sprint** über die Stellungen, die du schon
  gelernt hast: richtig = grün, falsch = rot, danach der richtige Zug grün, dann sofort weiter. Eine lockere
  Tempo-Übung, die Lernplan und Fehler-Statistik bewusst NICHT anrührt.
- **Schwächen-Radar** — die Stellungen, die du immer wieder falsch hast, erscheinen
  mit dem Knopf **„Schwächen üben"** auf *Heute fällig* (und unter *Trefferquote &
  Fehler*), damit du gezielt genau die übst — die häufigsten Fehler zuerst.
- **Repertoires bauen & bearbeiten — mit Varianten:** beim Laden einer PGN
  bleiben **Verzweigungen und Kommentare** erhalten; oder du baust und korrigierst
  ein Repertoire Zug für Zug im **eingebauten Editor** (Änderungen an geladenen Dateien werden in die PGN zurückgeschrieben, vorher mit Sicherungskopie; Linien anhängen, eine
  Variante zur Hauptlinie machen, löschen, kommentieren, als PGN exportieren).
- **Am Brett üben** (Ziehen oder Klick-Klick) mit automatischen Gegnerzügen; oder
  einen **Baum frei durchspielen** — eine ganze Linie am Stück wiederholen, auf
  Wunsch die Gegnerzüge selbst spielen.
- **Repertoire Weiß/Schwarz:** die Seite wird beim Laden aus dem Dateinamen
  erkannt; jederzeit zuordnen/ändern und eine ganze Seite oder dein gesamtes
  Repertoire trainieren.
- **Bibliothek** aller Eröffnungen mit **Suchfeld** und automatischen Gruppen
  (z. B. „Schwarz ▸ gegen 1.e4 ▸ Sizilianisch"); ein Klick öffnet die gewählte
  Eröffnung im **Repertoire-Baum** — dem einen Ort fürs gezielte Üben.
- **Auswertung** mit Fehlerprotokoll und gezieltem Fehler-Drill.
- **Fortschritt** — auf einen Blick sehen, welche Eröffnungen sitzen, wackeln
  oder noch nie geübt wurden, mit Filter nach Kategorie.
- **Notizen** — zu jeder Eröffnung einen persönlichen Merktext hinterlegen (unter
  „Alle Eröffnungen"); er erscheint mit 📝 in der Liste.
- **Stockfish-Funktionen:**
  - **Repertoire-Prüfung** — prüft jede zugeordnete Linie und meldet verdächtige
    Züge deiner Seite (Patzer/Ungenauigkeiten), damit du dir keine Fehler
    einprägst. Jeder Fund ist anklickbar zum Üben.
  - **„War mein Zug gut?"** — weichst du beim Üben vom Repertoire-Zug ab, sagt
    die Engine, ob dein Zug gleichwertig, ungenau oder ein Fehler war.
  - **Bewertungsbalken an jedem Brett** (links neben dem Brett, dreht mit), dazu
    ein runder **⇅-Drehknopf** unter jedem Brett. Beim Üben bleibt der Balken grau,
    bis deine Antwort feststeht; im Blitz ist er aus. Abschaltbar unter
    Ansicht → »Bewertungsbalken zeigen«.
  - **Sparring** — die Eröffnungsstellung gegen Stockfish ausspielen (drei
    Stärken), mit „Zug zurück" und Patzer-Hinweis.
- **Theorieanalyse** — Stockfish prüft jeden deiner Züge, die Antworten des Gegners und jedes
  Variantenende und vergleicht mit der Meisterpraxis (Lichess, kostenloser Token). Die Befunde
  gehst du einzeln durch, das Brett daneben; übernommene Änderungen landen in einer **neuen**
  PGN-Datei, deine eigenen Dateien bleiben unverändert.
- **Lichess-Eröffnungsexplorer** — sehen, was in jeder Stellung tatsächlich
  gespielt wird (Häufigkeiten und Weiß/Remis/Schwarz-Ergebnisse). Braucht einen
  kostenlosen Lichess-API-Token (ohne Berechtigungen).
- **Partien auswerten** — eine PGN deiner gespielten Partien laden (Lichess,
  chess.com, jede Plattform) und sehen, **wo du dein Repertoire verlassen** hast
  und, mit Stockfish, **wo du gepatzt** hast — mit Brett-Betrachter zum
  Durchblättern jeder Partie.
- **PGN laden** (einzelne Datei oder ganzer Ordner) — **Varianten bleiben
  erhalten** und speisen die Stellungs-Wiederholung. Deine PGN bleibt
  Originalmaterial; Trainingsdaten bleiben lokal und privat.
- **Moderne Oberfläche** — feste Seitenleiste für die Navigation und ein
  **Hell-/Dunkel-Modus** (*Ansicht → Erscheinungsbild*).
- **Deutsch / Englisch** — jederzeit umschaltbar über *Ansicht → Sprache*; die
  Oberfläche wechselt **sofort**, ohne Neustart. Auch die Eröffnungsnamen werden übersetzt.

## Voraussetzungen

- **macOS** (Apple Silicon / arm64 für das mitgelieferte Stockfish-Binary)
- **Python 3.10+**
- Python-Pakete: **PySide6**, **python-chess** (siehe `requirements.txt`)
- **Stockfish** — für die App-Verpackung mitgeliefert; beim Start aus dem
  Quellcode wird es unter `assets/engine/stockfish` oder im System gesucht
  (`brew install stockfish`).

## Aus dem Quellcode starten

```bash
python3 -m pip install -r requirements.txt
python3 qt_main.py
```

## Als eigenständige Mac-App bauen

```bash
./build_app.sh          # erzeugt: dist/Opening Trainer.app
```

Das Skript bündelt Stockfish automatisch mit (aus `assets/engine/stockfish`
oder deiner lokalen Installation) und signiert das Bundle nach dem Versions-Stempel
**ad-hoc neu** (damit die Code-Signatur gültig bleibt). Die App ist weiterhin
**nicht notarisiert** — auf einem fremden Mac beim ersten Start die
Quarantäne-Markierung entfernen (siehe [Download → erster Start](#download-fertige-app)).

## Tests

```bash
python3 -m pytest -q
```

## Wo liegen meine Daten?

- **Aus dem Quellcode:** im Projektordner `data/`.
- **Verpackte App:** `~/Library/Application Support/Opening Trainer/`
  (Einstellungen, Statistik, Lernplan, Repertoire-Zuordnung).

Diese Dateien sind lokal und privat; sie werden nicht versioniert.

## Lizenz

Dieses Programm ist **freie Software** unter der **GNU General Public License
v3 oder später** (GPLv3+) — siehe [`LICENSE`](LICENSE).

Der Grund: Opening Trainer bindet **python-chess** (GPL-3.0+) ein und liefert
**Stockfish** (GPLv3) mit. Du darfst die App nutzen, weitergeben und verändern;
gibst du sie weiter, muss der Quellcode mitgegeben werden und die Empfänger
erhalten dieselben Freiheiten.

Mitverwendete fremde Bestandteile und ihre Lizenzen sind in
[`NOTICE.md`](NOTICE.md) aufgeführt (Stockfish, python-chess, Qt/PySide6,
Cburnett-Figuren).

## Unterstützen

Opening Trainer ist kostenlos und quelloffen — und bleibt es. Wenn es deinem
Schach hilft und du Danke sagen möchtest, freue ich mich über
[einen Kaffee auf Ko-fi](https://ko-fi.com/vancoeur) ☕ — völlig freiwillig und
hält das Projekt am Leben.

## Aufbau (Kurzüberblick)

- `qt_main.py` — Startpunkt der Qt-Oberfläche
- `qt_app/` — Oberfläche (Fenster, Brett, Stockfish-/Lichess-Anbindung)
- `opening_trainer/` — toolkit-unabhängige Fachlogik (PGN, Training, Spaced
  Repetition, Statistik, Urteilslogik), getestet unter `tests/`
- `assets/` — Figurengrafiken, App-Icon, mitgeliefertes Stockfish
- `legacy/` — das frühere Tkinter-Programm (archiviert, weiter lauffähig)

## Entwicklungsprinzipien

- Erst Tests, dann Oberfläche.
- Fachlogik und Oberfläche getrennt halten.
- Kleine, gesicherte Schritte; PGN bleibt Originalmaterial.
- Trainingsdaten bleiben lokal und privat.
