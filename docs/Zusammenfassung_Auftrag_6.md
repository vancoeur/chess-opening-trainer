# Zusammenfassung: Entwicklungsauftrag 6 – Integrierte schachtheoretische Revision

Endstand 30.11.2026 · Programmstand `e3be5c5` (Test-Bundle) · noch nicht in der installierten App, noch nicht auf GitHub.
Ausführlich: `docs/Entwicklungsbericht_Auftrag_6.md` · Prüfpaket Weiß-Repertoire mit Red-Team-Prüfbericht:
`~/Documents/OpeningTrainer-Pruefpaket_2026-11-30/`.

## Worum es ging

Bis Auftrag 5 lieferte der Opening Trainer viele **einzelne** Ergebnisse: Stockfish-Bewertungen, Kontrollsuchen,
Referenzanalysen, Meisterpraxis aus der Lichess-Datenbank, Referenzpartien. Auftrag 6 führt das zu **einem
nachvollziehbaren Revisionsverfahren** zusammen: Das Programm zeigt, **wo** dein Repertoire eine Prüfung verdient,
**warum**, hilft dir beim **Prüfen** und **Entscheiden** und erzeugt auf Wunsch eine **neue Repertoirefassung** — ohne
jemals selbst etwas zu entscheiden oder deine Dateien zu verändern.

## Was jetzt möglich ist

**1. Drei Arbeitsschritte** (oben auf der Seite *Theorieanalyse*, farbig: grün = erledigt, blau = als Nächstes, grau = noch nicht dran)
- ① **Engine-Analyse** – Stockfish prüft jeden eigenen Zug, jede Gegnerstellung, jedes Variantenende.
- ② **Meisterpraxis** – Lichess-Meisterdatenbank für jede Stellung (Partien, Häufigkeit, Erfolgsquote, Referenzpartien).
- ③ **Befunde durchgehen** – die Revisionsansicht.

**2. Ein Befund je Stellung** mit **Klassen A–K** (eine Stellung kann mehrere haben): gravierender Bewertungsverlust (taktisch nur mit Materialbeleg), Zugverlust,
schlechte Stellung, fehlender Gegnerzug, kritisches Variantenende, widersprüchliche Engine-Ergebnisse, Abweichung
Meisterpraxis ⇔ Engine, veränderte Popularität, dünne Datenbasis, unvollständige Analyse, Zugumstellung.

**3. Prioritäten mit Begründung** – »Keine Beanstandung« bis »Dringende Revision« und »Taktischer Mattbefund«. Jede
Stufe steht mit ihrem Grund da (z. B. »Nf3: Verlust 472 cp gegenüber Qxg4«). Es gibt **keine verrechnete Gesamtnote**.
Fehlt eine Analyse oder ist sie abgebrochen, steht nie »keine Beanstandung«, sondern »Unzureichende Datenbasis«.

**4. Lücken richtig unterscheiden** – ein fehlender Gegnerzug gilt als »durch Zugumstellung abgedeckt« **nur**, wenn
die Folgestellung woanders mit **deiner eigenen Antwort** vorkommt. Bewusst gesetzte Variantenenden kannst du so
kennzeichnen; ein unmarkiertes Ende ist keine automatische Lücke.

**5. Prüfen unter gleichen Bedingungen** – »Kandidaten vergleichen« rechnet deinen Zug, den Engine-Besten,
Meisterzüge und eigene Ideen in **einer** gemeinsamen Suche (Tiefe 30, 1 Thread, 512 MB, Hash geleert).

**6. Meisterpraxis genauer** – Erfolgsquote mit echter Streuung (Sieg 1, Remis ½, Niederlage 0) und
Unsicherheitsbereich; Spielstärkeunterschiede als mögliche Verzerrung; Abdeckung in Prozent;
**Zeiträume vergleichen** (z. B. bis 1999 · 2000–2009 · 2010–2019 · ab 2020) – frühere Abfragen bleiben erhalten.

**7. Bearbeiten und entscheiden** – Status (Offen · In Untersuchung · Nachanalyse erforderlich · Beibehalten ·
Änderung vorgeschlagen · Änderung bestätigt · Bewusst zurückgestellt), Kommentare, alles mit Datum/Uhrzeit.

**8. Änderungen vorschlagen** – Zug ersetzen, Gegnerzug ergänzen, Variante verlängern, redundante Variante
zusammenführen, Zugreihenfolge ändern, Kommentar ergänzen. Erst nach **deiner Bestätigung** entsteht eine **neue
PGN-Datei**; vorher prüft das Programm Legalität, ungewollte Variantenverluste und Zugumstellungen. Das Original
bleibt unverändert.

**9. Abschluss in vier Stufen** – die Zeile »Abschluss:« zeigt getrennt: ① Analyse vollständig · ② alle Befunde
entschieden · ③ bestätigte Änderungen in einer neuen Fassung geprüft · ④ Repertoire abschließend revidiert.
Schritt ③ oben wird erst grün, wenn du die Befunde **entschieden** hast — Ansehen allein reicht nicht.

**10. Fassungen vergleichen** – alte gegen neue Fassung: was ist hinzugekommen/weggefallen, welche Befunde sind
behoben oder offen. »Vollständig untersucht« nur, wenn Engine- und Datenbankprüfung komplett liefen.

**11. Bericht** – Export (JSON Version 3 mit Schemadatei, CSV-Tabellen, annotierte PGN) und ein lesbarer
**Revisionsbericht** (`revisionsbericht.md`). Ältere Berichte lassen sich weiter öffnen.

## Echtes Beispiel (dein Alapin-Fund)

Befund 4…Lg4 5.Sf3 (»dringend«) → Kandidatenvergleich: **5.Dxg4 +4,63**, 5.Se2 +0,28, 5.Sf3 ±0,00 → Vorschlag 5.Dxg4 →
bestätigt → neue Datei → erneut analysiert → Fassungsvergleich: **Befund behoben**. Nebenbei zeigte der
Zeitraumvergleich, dass 2…Sf6 gegen 2.c3 in Meisterpartien von 34 % (bis 1999) auf 58 % (ab 2020) gestiegen ist.

## Was dabei geprüft wurde

- 858 automatische Tests (simuliert) und 39 Tests mit echtem Stockfish und echter Lichess-Datenbank – alle grün (am 30.11. erneut gelaufen).
- Ergänzende Red-Team-Prüfung (30.11.) – gefunden und behoben:
  - Ein Vorschlag für »Italienisch (2)« landete im **ersten** Italienisch-Kapitel; nach Einfügen eines Kapitels in
    die PGN-Datei sogar in einem fremden Kapitel. Jetzt eindeutige Zuordnung (mit Fingerabdruck der Datei), sonst
    fragt die App bzw. blockiert.
  - »Redundante Variante zusammenführen« konnte einen Zugumstellungszug (2…e5), Kommentare/Bewertungszeichen
    oder – zusammen mit einem zweiten Vorschlag – eine Variante ganz verlieren. Jetzt wird jeder Zugübergang und
    jede Anmerkung geprüft, am Ende die Abdeckung der ganzen Datei.
  - 5 Gegnerzüge galten fälschlich als fehlend, weil eine Zugumstellung mit anderem 50-Züge-Zähler übersehen wurde.
  - »Taktischer Fehler« hieß jeder Verlust ab 300 cp. Jetzt »gravierender Bewertungsverlust«, und »taktisch belegt«
    nur, wenn die Engine einen Materialgewinn/-verlust zeigt (beim Alapin-Fund: ja, 4 Bauerneinheiten).
  - Schritt ③ wurde schon beim bloßen Ansehen grün → vier getrennte Abschlussstufen.
  - Geprüft und in Ordnung: »dünne Datenbasis« verdeckt nie dringende oder Matt-Befunde.
- Die vielen »dringenden« C-Befunde im Französisch- und Caro-Kann-Vorstoß sind **echte Schwächen der PGN-Datei**,
  kein Programmfehler (unabhängig nachgerechnet).
- Selbsttest im **gebauten** Programm (Netz, Meisterdaten, Partie-PGN, Cache, Export, ganze Revisionskette): 14/14.
- Beim Red-Team gefunden und behoben: verlängerte Varianten galten fälschlich als »verloren«, neue Zugumstellungen
  wurden übersehen, der Zeitraumvergleich verglich überlappende Zeiträume, dünne Datenbasis überschwemmte die
  Befundliste, ein neuer Datenbanklauf überschrieb den alten, Fenster zu groß, zu viele Knöpfe (jetzt drei Schritte +
  Menüs).

## Was das Programm bewusst NICHT tut

Keine automatischen Repertoireentscheidungen, keine automatische Übernahme populärer oder von Stockfish bevorzugter
Züge, keine Veränderung deiner Original-PGN oder Trainingsdaten, keine KI-Anbindung. Prioritäten ordnen die Durchsicht —
die Entscheidung triffst du.

## Offen

- Deine Handabnahme im Test-Bundle läuft noch (neu ansehen: Zeile »Abschluss:«, Schritt ③ bleibt blau bis zur
  Entscheidung, Auswahl der Fundstelle bei »Änderung vorschlagen …«, Text des Alapin-Befunds).
- Klasse D (fehlender Gegnerzug): Text und Stufe »dringend« sind teils missverständlich – Verbesserung vorgeschlagen,
  wartet auf deine Freigabe.
- Nach deiner Freigabe: Übernahme nach main, Hochladen (inkl. der Sicherungs-Tags), Ersetzen der installierten App.
