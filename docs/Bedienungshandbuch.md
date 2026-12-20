# Opening Trainer — Bedienungshandbuch

Persönlicher Schach-Eröffnungstrainer für macOS · Stand v1.7.0 (Dezember 2026)

Dieses Handbuch erklärt jede Funktion Schritt für Schritt, in Alltags- und
Schachsprache. Du brauchst keine Vorkenntnisse außer Schach. Die Screenshots
zeigen die App auf Deutsch mit einem geladenen Beispiel-Repertoire (Caro-Kann).

---

## 0. Installation & erster Start (macOS-Gatekeeper)

Die App ist **nicht bei Apple registriert (nicht notarisiert)** — ein freies
Open-Source-Projekt ohne Apple-Developer-Abo. macOS **blockiert deshalb den
ersten Start**; auf Apple-Silicon-Macs oft mit *„… ist beschädigt und kann nicht
geöffnet werden"*. **Die App ist NICHT beschädigt** — das ist nur Apples Sperre
für unsignierte Programme aus dem Internet.

**So startest du sie beim ersten Mal (sicherer Weg über das Terminal):**

1. Das heruntergeladene ZIP entpacken und `Opening Trainer.app` in den Ordner
   **Programme** ziehen.
2. **Terminal** öffnen (Programme → Dienstprogramme → **Terminal**).
3. Diesen Befehl tippen oder kopieren — **noch nicht** Enter:
   `xattr -dr com.apple.quarantine`
4. Einmal die **Leertaste** drücken (hinter dem Befehl **muss** ein Leerzeichen stehen).
5. Die App **`Opening Trainer.app` aus dem Finder ins Terminal-Fenster ziehen** —
   der Pfad wird automatisch hinter dem Leerzeichen eingefügt.
6. **Enter** drücken. Danach die App per **Doppelklick** öffnen.

Die fertige Zeile sieht etwa so aus (der Pfad wird durchs Ziehen automatisch eingefügt):
`xattr -dr com.apple.quarantine /Applications/Opening\ Trainer.app`

> Das ist **nur einmal** nötig — danach startet die App ganz normal per Doppelklick.
> Alternativ (Oberfläche): App einmal öffnen, Warnung wegklicken, dann
> **Systemeinstellungen → Datenschutz & Sicherheit** → *„… wurde blockiert…"* →
> **„Dennoch öffnen"**. (Auf neueren macOS-Versionen hilft der alte
> Rechtsklick → „Öffnen" nicht mehr zuverlässig.)

---

## 1. Was die App für dich tut

Du übst deine Eröffnungen **Stellung für Stellung** (wie bei Chessable oder Anki):
Die App zeigt dir ein Brett, du spielst den Zug, der in *deinem* Repertoire
vorgesehen ist — und ein **Lernplan** sorgt dafür, dass du Stellungen, die du
vergisst, öfter wiederholst und sichere seltener.

Dazu kommen Werkzeuge, die ein reiner Karteikasten nicht hat:
- **Stockfish** prüft, ob deine Varianten objektiv gut sind — in der **Theorieanalyse** (Kapitel 16) sogar das ganze Repertoire, zusammen mit der **Lichess-Meisterdatenbank**.
- Deine **echten Partien** werden mit deinem Repertoire verglichen.
- Ein **Repertoire-Baum** zeigt dein ganzes Repertoire als verzweigte Übersicht — inklusive **Lücken**, die du noch füllen solltest.

Dein Repertoire bringst du als **PGN-Datei(en)** mit; die App macht daraus
verzweigte Bäume und besitzt sie dann selbst (speichern, üben, bearbeiten).

---

## 2. Erste Schritte — Repertoire laden

1. Menü **Datei → PGN laden …** (⌘O) für eine Datei, oder **Ordner laden …** (⇧⌘O) für einen ganzen Ordner.
2. Die App fragt: **„Welche Farbe spielst du in dieser Datei?"** — wähle die Farbe, in der du dieses Repertoire spielst. (Bei Ordnern errät sie die Farbe oft aus dem Dateinamen.)
3. Danach erscheint ein **Baum-Bericht**, z. B. *„Schwarz: 23 Linien → 1 Baum mit 15 Verzweigungen"* — so siehst du sofort, ob deine Datei einen echten verzweigten Baum ergibt. Ein Knopf bringt dich direkt in den Repertoire-Baum.

> Geladene Repertoires **bleiben beim Neustart erhalten** — du musst nichts erneut laden. Mehrere Dateien/Ordner werden zusammengeführt. Hast du noch keine eigene PGN, bietet die Startseite **„Beispiele laden"**.

---

## 3. Die Seitenleiste & die Startseite

![Startseite](handbuch/01_start.png)

Links liegt die **Navigations-Seitenleiste** — sie ist auf **jeder** Seite sichtbar
und bringt dich überallhin, gruppiert in vier Bereiche:

- **Üben:** Heute fällig · ⏱ Blitz · Frei durchspielen
- **Repertoire:** Repertoire-Baum · Alle Eröffnungen · Repertoire-Editor
- **Auswerten:** Fortschritt · Trefferquote & Fehler · Partien auswerten · Repertoire-Prüfung
- **Erkunden:** Eröffnungs-Explorer · Gegen Stockfish · **Theorieanalyse** (Kapitel 16)

Die Seite, auf der du gerade bist, ist in der Leiste **farbig markiert**.

**Start** (⌘1) ist die Seite zum **Aufbauen**, „Heute fällig" die Seite zum **Wiederholen**.

Die Startseite zeigt **die nächste Lücke in deinem Repertoire**: eine Stelle, an der eine
Linie endet, obwohl du am Zug bist. Du siehst die Stellung, die Zugfolge und die Eröffnung.
**„Antwort festlegen"** öffnet den Editor genau dort, **„Nächste Lücke"** blättert weiter,
**„Repertoire-Baum"** zeigt alles im Zusammenhang. Frühe Lücken kommen zuerst, weil man sie am
ehesten aufs Brett bekommt. Wie oft Gegner den Zug wirklich spielen, berücksichtigt die
Reihenfolge **noch nicht**. Geht die Stellung in einem anderen Kapitel weiter, gilt sie nicht
als Lücke. Lehrmaterial zählt nicht mit.

Hast du noch **kein Repertoire**, fragt die Startseite **„Wie willst du anfangen?"** und bietet
drei Wege: **PGN-Datei laden**, **selbst ziehen** (Editor) oder **Beispiele laden**.

![Erst-Einstieg: drei Wege zum Anfangen](handbuch/00_willkommen.png)

> **Orientierung:** Die markierte Seite in der Leiste und der Fenstertitel zeigen immer, wo du gerade bist. Mit **„‹ Zurück"** geht es zur vorigen Seite.

---

## 4. Das tägliche Üben

### 4.1 Übersicht „Heute fällig"

![Heute fällig](handbuch/02_heute_faellig.png)

Oben steht, wie viele Stellungen **heute fällig** sind, darunter die Knöpfe:
**„Heute üben"** startet die Tagessitzung, **„Schwächen üben"** (siehe 4.4) und
**„Blitz starten"** (siehe 4.5). Daneben siehst du die nächste fällige Stellung am Brett.

Die Tabelle darunter zeigt die Eröffnungen mit dem **meisten Fälligen**, jede mit eigenem
**„Üben"**-Knopf; so viele, wie ins Fenster passen. Rechts daneben **„Dein Repertoire"** (wie
viele Eröffnungen sitzen, wackeln oder neu sind). **„Alle … Eröffnungen zeigen"** öffnet die
vollständige Liste mit Zugfolgen, der Vorschau auf die nächsten sieben Tage und **„So wird
gezählt"**; **„‹ Zurück zur Übersicht"** führt wieder zurück. Du erreichst die Seite über die
Seitenleiste (**Üben → Heute fällig**); **⌘D** startet die Sitzung direkt.

### 4.2 Die Übe-Ansicht (Abfrage)

**„Heute fällig" übt Zugfolgen, nicht Einzelstellungen.** Jede fällige Stellung
erreichst du über ihre Linie **ab Zug 1**: Die App spielt die Gegnerzüge, **alle eigenen
Züge spielst du selbst**. Liegen mehrere fällige Stellungen auf derselben Linie, übst du
sie in **einem Durchgang** („Linie 3 von 13").

- Bei einem **fälligen** Zug steht da: *„dieser Zug zählt für den Lernplan"*. Nur diese
  Züge gehen in Lernplan und Trefferquote ein.
- Bei einem **bekannten** Zug unterwegs steht: *„weiter in der Zugfolge"*. Richtig gespielt
  ändert er nichts. **Vergisst du ihn**, zählt das wie ein Fehler: Er wird im Lernplan
  zurückgesetzt und kommt am Rundenende noch einmal.
- Einen Zug, den du **noch nie gelernt** hast, zeigt die App unterwegs **blau** vor
  („noch nicht gelernt — kommt später dran"); du spielst ihn nach, er wird aber nicht
  eingeplant.
- Spielst du eine **andere vorbereitete** Fortsetzung (z. B. 1.d4 statt 1.e4), ist das
  kein Fehler — die App sagt dir, mit welchem Zug *diese* Linie weitergeht.

„Schwächen üben", „Blitz" und das Üben einzelner Stellungen bleiben Einzelstellungen.

**Aufhören und später weitermachen:** Jede Antwort wird sofort gespeichert. Beendest du die
App mitten in der Runde, macht „Heute üben" beim nächsten Start dort weiter: Erledigtes
ist weg, Fehler sind noch fällig. Hast du neue Züge gelernt, deren Nachfrage am Rundenende
durch das Beenden ausgefallen ist, kommt diese Nachfrage am **selben Tag** beim nächsten
Start („Dazu 3 eben gelernte Züge zur Nachfrage"). „Heute fällig" zeigt außerdem
**„Heute schon geübt: N"**. Nur die angefangene Linie beginnt wieder bei Zug 1.

![Übe-Ansicht](handbuch/04_uebe_abfrage.png)

Alles auf einem Bildschirm, kein Hin- und Herspringen:

- **Brett** links — du bist am Zug. Zieh den vorgesehenen Zug.
- **Bewertungsbalken** links am Brett — beim Üben bleibt er **grau**, solange deine
  Antwort noch offen ist (sonst würde er sie verraten), und zeigt die Stockfish-Bewertung,
  sobald sie feststeht. Der runde **⇅-Knopf** unter dem Brett dreht es von Hand.
- **Linien-Kontext** (z. B. „1.e4 …?") — zeigt, *wo* in der Linie du bist.
- **„Idee"** zu deinem Zug — falls in deiner PGN ein Kommentar steht. Sie erscheint erst
  **nach** deiner richtigen Antwort, und die Stellung **bleibt dann stehen**, bis du
  **„Weiter"** drückst (oder **Leertaste**/Enter). So liest du die Erklärung bei *ihrer*
  Stellung. Ohne Idee geht es nach dem kurzen Grün gleich weiter.
- **Feedback** — z. B. „✓ Sitzt — nächste Wiederholung in 4 Tagen".
- Knöpfe: **Lösung zeigen** (Taste **L**, bei englischer Oberfläche **S**), **Neu** (dieselbe Übung von vorn).

Die Farben am Brett sind immer gleich: **Grün** = du hast richtig gespielt,
**Rot** = falsch, **Blau** = die App *zeigt* dir einen Zug (beim Lernen oder nach
„Lösung zeigen").

Richtig → beide Felder leuchten kurz **grün**, „✓ Richtig", dann kommt der Gegnerzug
automatisch und die nächste Stellung. Falsch → beide Felder kurz **rot**, „✗ Noch
nicht. Richtig wäre: …", du versuchst es erneut.

**Ein Fehler kommt am Ende der Runde noch einmal** („Noch einmal (vorhin falsch)"): Du
sollst den richtigen Zug kurz danach **selbst** finden, nicht erst morgen. Für deinen
Lernplan und die Trefferquote zählt nur der **erste** Versuch; findest du ihn bei der
Nachfrage, ist die Stellung morgen wieder dran, sonst bleibt sie heute fällig — ohne
zweite Strafe.

**Weiß und Schwarz wechseln sich ab.** So kommen auch bei einer kurzen Übung beide Seiten
dran.

**Keine neuen Stellungen bei großem Rückstau:** Solange **mehr als 60** Wiederholungen
fällig sind, bringt „Heute fällig" **keine neuen** Stellungen — erst festigen, dann
Neues. Die Seite „Heute fällig" sagt es dir („Neue Stellungen pausieren, bis höchstens 60 fällig
sind"). Sobald der Berg kleiner ist, kommen wieder bis zu 5 neue je Seite und Tag.

**Am Ende der Runde** erscheint ein **Abschluss-Kärtchen** („Geschafft! 🎉") mit
einer ehrlichen Bilanz — *wie viele fällige Züge in wie vielen Linien du geübt hast, wie viele davon auf Anhieb saßen, wie viele du mit
Hilfe gelöst hast, wie viele neu gelernt wurden, wie viele Fehler du beim zweiten Mal
richtig hattest* — und einer Vorschau: entweder *„Heute noch offen: N"* oder *„Morgen
wieder fällig: N"*. Ein Knopf schlägt den nächsten Schritt vor (**„Weiter üben"**
bzw. **„Schwächen üben"**), daneben **„Zurück zum Start"**.

### 4.3 Learn-Modus — neue Stellungen erst zeigen

![Learn-Modus](handbuch/03_uebe_learn.png)

Das Häkchen **„Neue Stellungen erst zeigen (lernen)"** (standardmäßig an) macht den
Einstieg sanft: Eine **neue** Stellung wird dir **mit der Lösung gezeigt** (der Zug
ist **blau** am Brett markiert, Text: „Der Zug hier ist … Spiel ihn jetzt auf dem Brett
nach."). Du musst **nicht raten** — aber du spielst den gezeigten Zug **selbst nach**;
so hat ihn auch die Hand einmal gemacht. Ein anderer Zug wird nur kurz rot markiert und
zählt **nicht** als Fehler.

**Am Ende der Runde** kommen alle eben gelernten Stellungen **noch einmal** — jetzt als
echte Abfrage ohne Zeigen („Noch einmal (eben gelernt)"). Erst diese Antwort zählt in
deiner Trefferquote; das bloße Nachspielen zählt nicht als Treffer. Danach ist die
Stellung für morgen eingeplant. Schon **gelernte** Stellungen werden wie immer abgefragt.

### 4.4 Schwächen üben — „Das sitzt noch nicht"

Die App merkt sich die Stellungen, in denen du **zuletzt daneben** gegriffen hast.
Gibt es solche, erscheint auf **„Heute fällig"** der
Knopf **„Schwächen üben"** — der übt **gezielt nur diese** Stellungen, die
häufigsten Fehler zuerst. Das ist bewusst etwas anderes als „Heute fällig": Eine
Stellung kann laut Lernplan **nicht** dran sein, dir aber **trotzdem** jedes Mal
durchrutschen — genau die holt dich hier ab. Eine Runde ist auf die hartnäckigsten
gedeckelt, damit sie kurz bleibt; der Rest kommt in der nächsten Runde.
Eine Stellung verschwindet aus der Liste, sobald du sie **zweimal hintereinander
richtig** gespielt hast — egal, wie oft sie vorher danebenging.

Dieselbe Liste findest du auch unter **Auswerten → Trefferquote & Fehler** (⌘3): dort
kannst du eine einzelne Stellung anklicken **oder** mit **„Schwächen üben"** die ganze
Liste am Stück nehmen.

### 4.5 Blitz-Auffrischung — gegen die Uhr

![Blitz-Auffrischung](handbuch/12_blitz.png)

Einstieg: der Knopf **„Blitz starten"** auf „Heute fällig" oder **Üben → Blitz**
in der Seitenleiste. Abgefragt werden nur Stellungen, die du **schon gelernt** hast
(im Lernplan, ohne Lehrmaterial); hast du noch keine, sagt die App es dir. Die erste
Stellung steht bereit — erst **„▶ Los"** (oder **Enter**) startet die **Uhr (60 Sekunden)**.
Oben steht, welche Farbe du spielst („Du spielst Schwarz · …"), daneben **✓ richtig**
und **✗ falsch**.

- **Richtiger Zug:** die beiden Felder leuchten kurz **grün**, „✓ Richtig", dann kommt
  sofort die nächste Stellung.
- **Falscher Zug:** beide Felder deines Zuges werden **rot**, „✗ Falsch". Danach
  verschwindet das Rot und der richtige Zug erscheint **blau** („Richtig ist …"). Der
  Fehler zählt, dann geht es weiter — kein Festhängen, kein Raten.
- In den letzten 10 Sekunden wird die Uhr **rot**. Danach stehen **Endstand**
  („14 richtig · 3 falsch") und **„Lösung zeigen"** für die letzte Stellung; **„Neu"**
  startet eine frische Runde.

Der Blitz ist eine **lockere Tempo-Übung**: Er **rührt deinen Lernplan und die
Fehler-Statistik nicht an** — schnelles Klicken verschiebt deine echten
Wiederholungs-Termine also nicht. Kommentare („💡 Idee") sind im Blitz ausgeblendet, sie
würden den Zug oft verraten. Wechselst du mitten in der Runde die Seite, ist die Runde
beendet; „Neu" startet eine neue.

**Frei durchspielen** (⌘T) lässt den Lernplan ebenfalls unberührt: Du spielst eine Eröffnung
ohne Uhr durch, kein Wiederholungs-Termin ändert sich. Fehler erscheinen aber weiter unter
„Trefferquote & Fehler". Gehst du kurz auf eine andere Seite, spielst du danach dieselbe
Linie weiter.

---

## 5. Wie der Lernplan entscheidet (Spaced Repetition)

Die App entscheidet **selbst**, was heute dran ist (Anki-Prinzip) — du musst nichts
auswählen. Nach jeder richtigen Antwort rückt die nächste Wiederholung weiter in die
Zukunft (1 Tag → mehrere Tage → …); bei Fehlern kommt die Stellung bald wieder.
**Gleiche Stellungen über verschiedene Zugwege (Transpositionen) zählen als eine** —
du übst sie nicht doppelt. „Neu" sind noch nie geübte Stellungen; sie werden **nach
und nach** eingeführt, nicht alle auf einmal.

---

## 6. Der Repertoire-Baum (⌘R)

![Repertoire-Baum](handbuch/05_repertoire_baum.png)

Hier siehst du dein Repertoire **nach Varianten gegliedert** — kein endloses
Scrollen mehr.

- **Zwei Auswahlfelder oben:** links die **Seite** (Weiß/Schwarz), rechts das **konkrete Repertoire** — „Alles" oder eine benannte Eröffnung (z. B. „Caro-Kann", „London-System"). So zeigst du gezielt **ein** Repertoire.
- **Benannte Varianten, Züge „wie im Buch":** Die **Varianten-Namen** stehen fett in der Liste, nach **ECO-Code** geordnet, mit Anzahl Linien und ⚠ Lücken. Die Namen kommen aus einer eingebauten **ECO-Eröffnungsdatenbank** (z. B. „Advance Variation", „Panov Attack", „Two Knights Attack"). Klick auf einen Namen **klappt die Variante auf oder zu**. Die Züge stehen dann als fortlaufender Text wie in einem Schachbuch (z. B. *1.e4 c6 2.d4 d5 3.Nc3 dxe4*) — **eingerückt wird nur an echten Verzweigungen**, seitliches Scrollen gibt es nie. **Fett** = deine eigenen Züge. Jeder Zug ist anklickbar und zeigt die Stellung auf dem Brett.
- **Wenn ECO keinen eindeutigen Namen findet** (typisch bei Aufbausystemen wie dem **London-System**, die in fremde Schubladen transponieren), nimmt die App stattdessen deinen **eigenen Kapitelnamen** aus der PGN (gesäubert) — nie ein falsches Etikett.
- **Lehrmaterial** (Einführungen, Musterpartien, Mittelspiel-Pläne) wird in **einer** Sammelgruppe **„Lehrmaterial"** ganz unten gebündelt, nicht unter die Varianten gemischt.
- **Lücken (⚠):** ein **„⚠ Lücke"** hinter einem Zug bedeutet — die Linie endet, **du bist am Zug, aber es ist keine Antwort hinterlegt** — auch in keinem anderen Kapitel dieser Farbe. Matt und Patt zählen nicht. Klick diesen Zug, dann springt der Knopf **„⚠ Im Editor ergänzen"** daneben genau dorthin.
- **Üben — der blaue Knopf passt sich an:** Er übt immer **genau das, was du markiert hast**. Bei einem **Varianten-Namen** heißt er **„Variante üben"**, bei einem **eigenen Zug** **„Stellung üben"** (ein Gegnerzug übt die ganze Variante). Schneller geht's mit **„Üben"** direkt neben jedem Varianten-Namen. Hat eine Variante mehr als 200 Stellungen, fragt die App vorher nach.
- **Alles auf einmal:** Unter der Liste steht **„Ganzes Repertoire üben"**. Hast du rechts oben eine Eröffnung gewählt, heißt der Knopf z. B. **„Alles üben: gegen Sizilianisch"**. Hier gilt das Tageslimit für neue Stellungen.
- **Deine Auswahl bleibt:** Nach dem Üben oder einem Seitenwechsel steht der Baum wieder dort, wo du warst.
- **Notation:** Figuren stehen immer in **englischer Schreibweise** (N = Springer, B = Läufer, R = Turm, Q = Dame, K = König) — auch bei deutscher Oberfläche.

> Der Repertoire-Baum ist zugleich deine **To-do-Liste**: Wo ein ⚠ steht, fehlt dir noch eine Antwort.

---

## 7. Der Repertoire-Editor (⌘E)

![Editor](handbuch/06_editor.png)

Hier **baust und korrigierst** du Bäume.

- Oben den Baum wählen oder **„Neuer Baum"** (fragt die Seite).
- **Zug aufs Brett spielen** = anhängen oder navigieren. So baust du Varianten: an einer Stellung einen zweiten eigenen Zug oder weitere Gegner-Antworten hinzufügen. Zieht ein Bauer auf die letzte Reihe, fragt die App nach der Figur.
- Die **eingerückte Zugliste** rechts ist klickbar; Kommentare stehen grau hinter dem Zug. **‹ ›** gehen einen Zug zurück oder vor. Verlässt du den Editor und kommst zurück, stehst du wieder an derselben Stelle.
- **Kommentar:** Zug wählen und in das Feld unter der Zugliste schreiben. Gespeichert wird, sobald du weiterspielst, einen anderen Zug wählst, die Seite wechselst oder die App beendest. Geschweifte Klammern werden zu runden, weil PGN-Dateien sie nicht erlauben.
- **„Zur Hauptlinie machen"** rückt die Variante eine Stufe nach vorn; bei verschachtelten Varianten drückst du mehrmals. Der Knopf ist grau, wenn der Zug schon in der Hauptlinie steht.
- **Weiß / Schwarz / Keine** legt fest, für welche Farbe das Kapitel geübt wird. Die App fragt nach, wenn es dann nicht mehr geübt wird oder wenn andere Kapitel derselben Datei mitwechseln.
- Weitere Knöpfe: **„Diesen Baum üben"**, **„Neuer Baum"**, **„Als PGN exportieren"**, **„Baum löschen"**.
- **Speichern:** Jede Änderung wird sofort gespeichert. Stammt das Kapitel aus einer PGN-Datei, schreibt die App **genau dieses Kapitel in die Datei zurück**; vor der ersten Änderung legt sie eine Kopie der alten Datei im Ordner **PGN-Sicherungen** (Datenordner) an. Ist die Datei gerade gesperrt, versucht die App es bei der nächsten Änderung und beim Beenden noch einmal. Geht das Zurückschreiben nicht sicher, bleibt die Änderung nur in der App (mit Hinweis). Die mitgelieferten Beispiele werden nie beschrieben.
- **„Zug löschen"** fragt vorher nach und sagt, wie viele Züge dahinter mitgehen. **„Rückgängig"** (⌘Z) nimmt die letzten Änderungen zurück (Zug eintragen, löschen, zur Hauptlinie, Kommentar, Seite). Bloßes Anklicken eines vorhandenen Zuges ändert nichts.

---

## 8. Repertoire-Prüfung (⌘6)

![Repertoire-Prüfung](handbuch/07_pruefung.png)

**Stockfish** geht **alle Varianten** deines Repertoires durch und meldet
**Patzer/Ungenauigkeiten** in *deinen* hinterlegten Zügen („besser wäre Z"). So
findest du schwache Stellen in deiner Vorbereitung. Klick einen Fund an, um die
Variante zu üben oder im Editor zu korrigieren. (Stockfish ist eingebaut.)

---

## 9. Partien auswerten (⌘5)

![Partien auswerten](handbuch/08_partien.png)

1. Trag einmal deinen **Spielernamen** ein (Lichess/chess.com), damit die App pro Partie deine Farbe kennt.
2. **PGN deiner Partien laden.** Die App vergleicht jede Partie mit deinem Repertoire (varianten-bewusst) und zeigt: **abgewichen**, **Eröffnung ungedeckt** oder **gefolgt**.
3. Klick eine Partie an → **Betrachter:** durchblättern; an der Abweichung steht „dein Repertoire: … — du spieltest: …". Der Knopf **„Mit Stockfish prüfen"** markiert zusätzlich deine **Patzer in dieser Partie**.

---

## 10. Fortschritt (⌘4)

![Fortschritt](handbuch/09_fortschritt.png)

Pro Eröffnung ein Status — **🟢 sitzt** (Trefferquote ≥ 85 %), **🟡 wackelt**,
**⚪ neu** — mit „X von Y Stellungen geübt". Oben ein Balken über alles. Klick eine
Eröffnung, um sie direkt zu üben. Die Filter zeigen nur sitzende / wackelnde / neue.

---

## 11. Trefferquote & Fehler (⌘3)

![Trefferquote & Fehler](handbuch/10_trefferquote.png)

Deine **Gesamt-Trefferquote** samt Tendenz, plus die Liste der **offenen
Fehlerstellungen** (zuletzt falsch beantwortet). Klick eine an → du übst gezielt
genau diese Stellung, bis sie sitzt.

---

## 12. Alle Eröffnungen — die Bibliothek (⌘2)

![Bibliothek](handbuch/11_bibliothek.png)

Hier durchsuchst du dein Repertoire, gruppiert nach Farbe und erstem Zug und darin nach
ECO-Code sortiert. Oben wählst du **Alle**, **Weiß**, **Schwarz** oder **Ohne Zuordnung**.
Das Suchfeld findet Namen, ECO-Codes und Zugfolgen der Hauptlinie (z. B. `B13`, `Panov` oder
`3.e5 Bf5`).

Rechts siehst du Brett und Zugfolge der gewählten Eröffnung:

- **Im Repertoire-Baum öffnen** (oder Doppelklick) bringt dich zu dieser Variante im
  **Repertoire-Baum**, dem einen Ort fürs gezielte Üben.
- **Gehört zu** legt fest, mit welcher Farbe du die Eröffnung übst. Mit **Keinem** wird sie
  nicht mehr geübt; das Programm fragt vorher nach. Dein Lernstand bleibt erhalten und ist
  wieder da, sobald du Weiß oder Schwarz wählst.
- **Notiz** ist dein eigener Merktext. Er wird von selbst gespeichert; in der Liste steht
  dann 📝 vor dem Namen.

Selbst im Editor gebaute Bäume erscheinen als eigene Sektion.

---

## 13. Repertoires verwalten & aufräumen (Datei-Menü)

- **Geladene Repertoires verwalten …** — listet deine PGN-Quellen; „Ausgewählte entfernen" lädt eine aus (die Datei auf der Platte bleibt).
- **Eigene Bäume verwalten/aufräumen …** — zeigt Bäume, die zu **keiner geladenen Datei** gehören (Reste alter Importe/Studien). Hier kannst du solche „Geister" löschen, falls deine „Neu"-Zahlen unerwartet groß sind.
- **Repertoire leeren …** — entfernt **alle** Quellen und Bäume aus der App (deine PGN-Dateien bleiben).

> **Tipp bei zu großen „Neu"-Zahlen:** *Repertoire leeren* → dann deinen sauberen Ordner/Dateien neu laden. Dann zeigt die App nur dein echtes Repertoire.

---

## 14. Ansicht & Einstellungen

Im Menü **Ansicht**: **Erscheinungsbild** (**Hell/Dunkel** — die Oberfläche schaltet
sofort um und merkt sich die Wahl; im Dunkelmodus stellt sie automatisch ein passendes
Brett ein), **Brettfarbe** (Grün/Holz/Blau/Grau), **Sprache** (Deutsch/English,
sofort umschaltbar) und **»Bewertungsbalken zeigen«**.

**Einstellungen:** Ganz unten in der Seitenleiste führt **„Einstellungen"** auf eine Seite mit
Sprache, Erscheinungsbild, Brettfarbe und Bewertungsbalken an einem Ort.

**Bewertungsbalken und Drehknopf an jedem Brett:** Alle Bretter (Editor, Üben,
Repertoire-Baum, Gegen Stockfish, Explorer, Partie-Betrachter, Theorieanalyse) haben links
einen Stockfish-Balken und darunter einen runden **⇅-Knopf** zum Drehen. Der helle Teil
steht für Weiß, der dunkle für Schwarz; die Zahl am Balken ist die Bewertung in Bauern
(Plus = Weiß steht besser). Bereits analysierte Stellungen (Theorieanalyse) erscheinen sofort, sonst
rechnet Stockfish kurz im Hintergrund — immer nur für das gerade sichtbare Brett. Beim Üben
bleibt der Balken grau, bis deine Antwort feststeht; im Blitz ist er aus. Ein von Hand
gedrehtes Brett bleibt so bis zur nächsten Linie bzw. Übungsstellung.

---

## 15. Tastenkürzel

| Kürzel | Funktion |
|---|---|
| ⌘O / ⇧⌘O | PGN-Datei / Ordner laden |
| ⌘1 | Startseite |
| ⌘2 | Alle Eröffnungen (Bibliothek) |
| ⌘3 | Trefferquote & Fehler |
| ⌘4 | Fortschritt |
| ⌘5 | Partien auswerten |
| ⌘6 | Repertoire-Prüfung |
| ⌘R | Repertoire-Baum |
| ⌘E | Repertoire-Editor |
| ⌘D | Heute fällig |
| ⌘T | Baum frei durchspielen |
| L (englisch: S) | (beim Üben) Lösung zeigen |
| Enter | (Blitz) »▶ Los« |
| ⌘Z | (im Editor) letzte Änderung rückgängig |

---

## 16. Theorieanalyse — dein Repertoire prüfen lassen

Die Theorieanalyse untersucht dein **ganzes Repertoire** (oder eine Datei, oder einzelne
Kapitel) systematisch: **Stockfish** bewertet jeden deiner Züge, jede Stellung, in der der
Gegner am Zug ist, und jedes Variantenende; die **Lichess-Meisterdatenbank** zeigt, was
Meister in denselben Stellungen gespielt haben. Daraus entstehen **Befunde** mit einer
**Priorität** und einer **Begründung** — du gehst sie durch und entscheidest selbst.

> **Wichtig:** Die Theorieanalyse **ändert nichts** an deinem Repertoire, an deinen PGN-Dateien oder an deinen Trainingsdaten. Selbst bestätigte Änderungen landen in einer **neuen** PGN-Datei. Sie trifft **keine** Entscheidungen für dich.

Du findest sie in der Seitenleiste unter **Erkunden → Theorieanalyse**.

![Die Theorieanalyse mit den drei Arbeitsschritten](handbuch/20_theorie_schritte.png)

### 16.1 Vorbereitung

- **PGN fehlerfrei:** Die Analyse startet nur, wenn alle beteiligten PGN-Dateien vollständig eingelesen wurden (Zeile **„✓ … Kapitel fehlerfrei gelesen"**). Steht dort ein ✗, zeigt **Datei → PGN-Fehlerprotokoll**, was zu korrigieren ist.
- **Lichess-Token** (freiwillig, für Schritt ②): Ohne ihn prüft Stockfish allein und schlägt andere Züge ab 0,75 Bauern Unterschied vor. Lichess verlangt einen kostenlosen Token (beginnt mit „lip_"). Eintragen auf der Theorieseite unter **Feineinstellungen → Weitere Einstellungen → Lichess-Token …**.
- **Auswahl:** *Umfang* (ganzes Repertoire einer Farbe · eine PGN-Datei · einzelne Kapitel), *Farbe*, *bis zu welchem Zug*. Mehr musst du nicht einstellen: Die Rechentiefe ist ab Werk richtig und lässt sich nicht zu niedrig stellen. Höhere Werte und andere Suchprofile stehen unter **Feineinstellungen → Weitere Einstellungen**.
- **Was fehlt, steht im Kasten rechts:** Kapitel ohne Farbe, der Zugang zu Meisterpartien und wie viele spätere Züge ungeprüft bleiben.
- **Kapitel ohne Farbe:** Wählst du sie einzeln oder als Datei, fragt die App vor dem Start, welche Farbe du spielst.
- **Der Haken gilt nur für das, was oben gewählt ist.** Wählst du etwas anderes oder änderst du dein Repertoire, verschwindet er, und die Seite sagt, wozu die Ergebnisse gehören. Nach einem Abbruch steht dort, wie viele Stellungen noch ungeprüft sind.

### 16.2 Die drei Arbeitsschritte

Die Seite führt dich von oben nach unten durch drei nummerierte Schritte. Der Kreis vor dem
Schritt zeigt den Stand: **Häkchen** = vollständig erledigt, farbig = als Nächstes dran, grau =
noch nicht dran. Ein Schritt gilt nur als erledigt, wenn er **vollständig** gelaufen ist.
Darüber steht in einer Zeile, was gerade läuft oder welcher Bericht geladen ist (ganzer Text:
Maus darauf halten).

① **Mit Stockfish rechnen** — wähle, *was* geprüft wird (ganzes Repertoire, eine Datei oder
einzelne Kapitel), die *Farbe* und *bis zu welchem Zug* (bis Zug N oder ganze Linien), dann
**„Analyse starten"**. Rechts steht vorher, wie viele Stellungen das sind und wie lange es
ungefähr dauert. Für ein großes Repertoire sind das beim ersten Mal **mehrere Stunden**.
Du kannst jederzeit **abbrechen**; ein neuer Start setzt fort, denn fertige Stellungen liegen
im **Zwischenspeicher**. Ist der Schritt erledigt, klappt er zu (**„Auswahl ändern"** öffnet
ihn wieder).

② **Mit der Meisterpraxis vergleichen** — klappt auf, sobald ① fertig ist. Unter **„Welche
Partien?"** wählst du den Zeitraum:

| Profil | Inhalt |
|---|---|
| Historische Meisterpraxis | alle Meisterpartien |
| Moderne Meisterpraxis | ab 2015 (einstellbar) |
| Aktuelle Meisterpraxis | die letzten fünf Kalenderjahre (einstellbar) |
| Praktische Spielbarkeit | Lichess-**Spieler**partien (eigene Quelle, mit Wertungs- und Bedenkzeitfilter) |

Lichess erlaubt nur **eine Anfrage pro Sekunde**; 600 Stellungen dauern etwa **10 Minuten**,
danach kommt alles aus dem Zwischenspeicher. Unter **„Feineinstellungen"** legst du fest, ob
der Zwischenspeicher genutzt wird und ob Stockfish alle Datenbankzüge nachrechnet. Darunter
zeigt **„So oft spielen Meister deinen Zug"** den Vergleich.

③ **Befunde durchgehen** — **„Befunde öffnen"** führt Befund für Befund durch (16.4). Darunter:
Bericht speichern, öffnen, exportieren, Fassungen vergleichen, **„Alle Befunde als Tabelle"**
(16.3) und der **Abschlussstatus**.

Der **„Abschlussstatus"** zeigt vier **getrennte** Stufen (✓ erfüllt · ✗ offen · – entfällt). Keine folgt automatisch aus einer anderen:

| Stufe | erfüllt, wenn … |
|---|---|
| Analyse vollständig durchgeführt | ① und ② ganz durchgelaufen, keine Stellung unvollständig (keine Klasse J) |
| Schachtheoretische Befunde vollständig bearbeitet | jeder Befund ab „Untersuchen" hat einen entschiedenen Status (Beibehalten, Änderung bestätigt, Bewusst zurückgestellt) und kein Vorschlag ist unentschieden |
| Repertoireänderungen vollständig validiert | jede bestätigte Änderung steckt in einer neuen Fassung **und** diese wurde neu analysiert und vollständig verglichen (16.6) — „entfällt", wenn nichts bestätigt ist |
| Repertoire abschließend revidiert | die drei Stufen davor erfüllt, nichts zurückgestellt, und im letzten Fassungsvergleich sind nur noch bewusst beibehaltene Befunde offen |

### 16.3 Die Ergebnislisten

Über **„Alle Befunde als Tabelle"** (Reiter **Befunde**) siehst du alles als Liste mit dem Brett
daneben. Voreingestellt sind nur Befunde **ab „Hoch"**; die Meisterpraxis-Liste siehst du mit
**„alle Prioritäten"**. Mit dem ersten Auswahlfeld wählst du die Liste:

- **Eigene Züge** — jeder deiner Repertoirezüge mit zwei getrennten Bewertungen: **Zugqualität** (wie viel er gegenüber dem besten Engine-Zug verliert) und **Stellungsqualität** (wie gut oder schlecht deine Farbe danach steht).
- **Gegnerische Stellungen** — was der Gegner spielen kann und was davon in deinem Repertoire fehlt.
- **Variantenenden** — wie deine Varianten enden.
- **Kapitelübersicht** — Kennzahlen je Kapitel.
- **Datenbank (Meisterpraxis)** — die Meisterdaten je Stellung.
- **Revision (alle Befunde)** — alles zusammengeführt (16.4).

Ein Klick auf eine Zeile stellt die Stellung **aufs Brett**; rechts darunter stehen alle Einzelheiten. Beispiel aus einem echten Lauf (Alapin, 4…Bg4 5.Nf3):

![Eigene Züge — der Alapin-Fund ganz oben](handbuch/21_theorie_eigene_zuege.png)

![Detailtext zum gewählten Zug](handbuch/21b_detail_eigener_zug.png)

So liest du ihn: Dein Zug **Nf3** (= Sf3) verliert **472 cp** (= 4,72 Bauern) gegenüber **Qxg4** (= Dxg4), weil der Läufer auf g4 ungedeckt ist. Die **Gegenprobe unter gleichen Suchbedingungen** bestätigt es (451 cp), die gründliche **Referenzanalyse** ebenso (454 cp).

> **Notation:** Das ganze Programm zeigt Züge in **englischer Notation**, auch wenn die Oberfläche deutsch ist: N = Springer (S), B = Läufer (L), R = Turm (T), Q = Dame (D), K = König — so wie Stockfish, PGN-Dateien und Lichess. Bewertungen stehen immer aus **Sicht von Weiß** (+ = Weiß steht besser).

**Meisterpraxis einer Stellung** (Liste „Datenbank", Stellung nach 1.e4 c5 2.c3):

![Meisterpraxis einer Stellung](handbuch/22_theorie_meisterpraxis.png)

![Detailtext Meisterpraxis](handbuch/22b_detail_meisterpraxis.png)

Je Fortsetzung: **Partien · Anteil · Erfolg für die ziehende Seite** (Sieg = 1, Remis = ½) und — falls vorhanden — die Stockfish-Bewertung. „Fehlende gegnerische Fortsetzungen" sind **Untersuchungskandidaten**, keine bestätigten Lücken. „(kleine Stichprobe)" heißt: zu wenige Partien für eine Aussage.

> **Ehrlich:** Eine hohe Erfolgsquote **beweist nicht**, dass ein Zug gut ist (Spielstärke, Auswahl und Zeitraum spielen hinein), und ein seltener Zug ist **nicht automatisch** schlechter. Die Zahlen sind Hinweise für deine Prüfung.

### 16.4 Befunde durchgehen

**„Befunde öffnen"** zeigt einen Befund nach dem anderen: links die offene Liste, in der Mitte
das Brett (Blau: Vorschlag, Orange: dein Zug), rechts beide Züge mit Bewertung. Du entscheidest
je Befund: **Vorschlag übernehmen**, **deinen Zug behalten** oder **später entscheiden**.
Übernehmen ändert deine PGN-Dateien nicht; daraus entsteht erst mit **„Neue Fassung ansehen"**
eine neue Datei (16.6).

![Befunde durchgehen](handbuch/23a_theorie_durchgehen.png)

In der Tabelle zeigt die Liste **„Revision (alle Befunde)"** **einen Befund je Stellung**,
sortiert nach Priorität (oben das Wichtigste).

![Revisionsliste mit gewähltem Befund](handbuch/23_theorie_revision.png)

**Prioritäten** (Spalte „Priorität"):

| Priorität | Bedeutung |
|---|---|
| Taktischer Mattbefund | Matt verpasst oder ins Matt gelaufen |
| Dringende Revision | dein Zug verliert sehr viel (ab 1 Bauer; ab 3 Bauern als „gravierender Bewertungsverlust", Klasse A) |
| Hohe Priorität | deutlicher Verlust oder wichtiger fehlender Gegnerzug |
| Untersuchen | merklicher Verlust, häufiger fehlender Gegnerzug, widersprüchliche Ergebnisse |
| Unzureichende Datenbasis | eine Analyse fehlt oder wurde abgebrochen — gilt **nie** als bestanden |
| Beobachten | z. B. Meisterpraxis und Engine sehen es unterschiedlich |
| Keine Beanstandung | nichts gefunden (nur bei vollständiger Analyse) |

**Klassen** (Spalte „Klassen", Buchstaben) — eine Stellung kann mehrere haben:

| Klasse | Bedeutung |
|---|---|
| A | Gravierender Bewertungsverlust (ab 3 Bauern) oder Mattbefund. **„Taktisch belegt"** steht nur dabei, wenn die Hauptvarianten einen Materialunterschied von mindestens 2 Bauerneinheiten zeigen (Materialverlust oder verpasster Materialgewinn) — sonst „keine taktische Ursache nachgewiesen" |
| B | Dein Zug verliert gegenüber dem besten Zug |
| C | Die Stellung ist für deine Farbe schlecht |
| D | Eine relevante gegnerische Fortsetzung fehlt |
| E | Kritisches Variantenende |
| F | Engine-Ergebnisse widersprechen sich |
| G | Meisterpraxis und Engine sehen es unterschiedlich |
| H | Die Popularität eines Zuges hat sich verändert |
| I | Wenige oder keine Meisterpartien (nur Hinweis) |
| J | Analyse unvollständig oder fehlgeschlagen |
| K | Stellung kommt mehrfach vor (Zugumstellung) |

Rechts unter **„— Revision:"** steht, **warum** der Befund diese Priorität hat — jede Zeile eine Regel mit Klasse und Grund. Darunter Status, Verlauf, Kommentare, Kandidatenvergleiche und Vorschläge:

![Begründung, Verlauf und Kandidatenvergleich](handbuch/23b_detail_revision.png)

**Filter** über der Tabelle: Liste · Kriterium (nur für „Eigene Züge" und „Gegnerische Stellungen") · **Priorität** (z. B. „ab dringend") · **Klasse** (z. B. nur „A") · **Status** (z. B. nur „Offen") · **Textfilter** (z. B. ein Kapitelname).

> **Tipp:** Arbeite **Kapitel für Kapitel**: Textfilter = Kapitelname, Status = „Offen".

**Lücken richtig lesen:** Ein fehlender Gegnerzug gilt als **„durch Zugumstellung abgedeckt"** nur, wenn die Folgestellung an anderer Stelle **mit deiner eigenen Antwort** vorkommt (auch wenn sie dort über eine andere Zugfolge erreicht wird). Ein **fehlender Gegnerzug (Klasse D)** zeigt fünf Angaben **getrennt**: ① **relativ** — um wie viel der fehlende Zug besser für den Gegner ist als die stärkste Antwort, die du vorbereitet hast (z. B. „+110 cp für Schwarz gegenüber Nxe5" — das heißt **nicht**, dass Schwarz danach besser steht); ② **absolut** — die Stellung nach dem fehlenden Zug aus Sicht deiner Repertoirefarbe (z. B. „+0.96 aus Sicht von Weiß"); ③ **Meisterpraxis** — Partien und Anteil (z. B. „142 von 148 Partien, 95.9 %"); ④ **theoretische Gefährdung** — „dringend" nur, wenn die Stellung danach auch **absolut** schlecht für dich ist; ein reiner Relativverlust zählt höchstens „hoch"; ⑤ **praktische Dringlichkeit** — sehr häufig (ab 50 %) = dringend, häufig (ab 20 %) = hoch, gelegentlich (ab 5 %) = untersuchen; bei weniger als 20 Partien in der Stellung höchstens „untersuchen". Die Priorität ist die höhere von ④ und ⑤: Ein sehr häufiger Zug ohne Vorbereitung ist auch bei guter eigener Stellung eine **dringende Vorbereitungslücke**. Fehlt eine Grundlage (keine Engine-Bewertung, keine bewertete vorbereitete Antwort, keine Meisterdaten), steht das ausdrücklich als **Hinweis** dabei. Ein Variantenende ohne Kennzeichnung ist **keine automatische Lücke** — du kannst es als *bewusst abgeschlossen* oder *weiter untersuchen* kennzeichnen.

### 16.5 Das Menü „Gewählte Stellung …"

Alles, was die markierte Zeile betrifft, steckt in **einem** Menü — über den Knopf **„Gewählte Stellung …"** oder per **Rechtsklick** auf die Zeile:

![Menü „Gewählte Stellung …"](handbuch/24_theorie_menue.png)

| Eintrag | Wozu |
|---|---|
| Status setzen … | Bearbeitungsstand mit Begründung (wird mit Datum und Uhrzeit gespeichert) |
| Kommentar … | eigene theoretische Notiz |
| Kandidaten vergleichen … | mehrere Züge **in einer gemeinsamen Suche** prüfen (Tiefe 30) |
| Referenzanalyse | gründliche Nachrechnung nur dieser Stellung |
| Datenbankzüge mit Stockfish nachrechnen | Meisterzüge dieser Stellung bewerten |
| Änderung vorschlagen … | Vorschlag für eine neue Repertoirefassung |
| Variantenende kennzeichnen … | „bewusst abgeschlossen" oder „weiter untersuchen" |
| Referenzpartien … | Meisterpartien zur Stellung; vollständige Partie als PGN laden |
| Zeiträume vergleichen … | Popularität eines Zuges über die Jahrzehnte |
| Datenbank erneut (100 Züge) | längere Liste von Fortsetzungen abfragen |

**Status** (7 Stufen): Offen · In Untersuchung · Nachanalyse erforderlich · Beibehalten · Änderung vorgeschlagen · Änderung bestätigt · Bewusst zurückgestellt.

**Kandidaten vergleichen:** Repertoirezug und bester Engine-Zug sind vorgewählt; weitere Kandidaten (Engine, Meisterpraxis) anhaken oder eigene Züge eintippen (z. B. „Nf3"; die deutsche Schreibweise „Sf3" wird ebenfalls verstanden). Alle Züge werden in **einer** Suche unter gleichen Bedingungen bewertet (Tiefe 30, 1 Thread, 512 MB, Hash geleert) — das dauert pro Stellung etwa **2–3 Minuten**.

![Kandidaten vergleichen](handbuch/25_theorie_kandidaten.png)

**Zeiträume vergleichen:** Jahresgrenzen eingeben (Vorschlag „2000, 2010, 2020"). Rechts erscheint je Zug die Partienzahl und der Anteil pro Zeitraum, z. B. nach 1.e4 c5 2.c3: 2…Sf6 mit 34 % (bis 1999), 45 %, 50 % und 58 % (ab 2020). Frühere Abfragen bleiben erhalten.

### 16.6 Vom Befund zur neuen Repertoirefassung

So sah der echte Ablauf mit dem Alapin-Fund aus:

1. **Befund** anklicken (Dringende Revision, Klassen A und B) → **Status setzen … → In Untersuchung**.
2. **Kandidaten vergleichen …** → Ergebnis: Qxg4 +4,63 · Ne2 +0,28 · Nf3 ±0,00.
3. **Änderung vorschlagen …** → Art „Repertoirezug ersetzen", neuer Zug **Qxg4**, Begründung eintragen.
4. **Vorschläge & neue Fassung …** → Vorschlag anklicken → **Bestätigen** → **Neue Repertoirefassung erzeugen …** → Ordner wählen.
5. Die neue Datei laden, ① und ② erneut laufen lassen, dann **Bericht → Fassungen vergleichen …** (alter und neuer Bericht): Was ist behoben, was ist offen, ist alles **vollständig untersucht**?

![Änderung vorschlagen](handbuch/26_theorie_vorschlag.png)

![Vorschläge & neue Fassung](handbuch/27_theorie_vorschlaege.png)

**Kapitel eindeutig:** Kommt die Stellung mehrfach vor oder passen mehrere Kapitel (z. B. zwei gleichnamige Kapitel, in der App „X" und „X (2)"), fragt die App **ausdrücklich**, wofür der Vorschlag gilt — sie nimmt nie einfach das erste. Hat sich die Quelldatei seit dem Vorschlag verändert: Ist das Kapitel **inhaltlich unverändert** (nur verschoben), findet die App es selbst wieder. Wurde das **Zielkapitel selbst verändert**, genügt der Name nicht — die App fragt beim Erzeugen der neuen Fassung **ausdrücklich nach** („Ja, auf verändertes Kapitel anwenden" / „Nein, blockiert lassen"; vorgewählt ist Nein). Deine Bestätigung gilt nur für genau diesen Kapitelinhalt; ändert sich das Kapitel danach wieder, fragt sie erneut. Ist das Kapitel nicht mehr eindeutig zu finden, bleibt der Vorschlag blockiert (bitte neu anlegen).

Vor dem Erzeugen prüft die App, ob alle Züge legal sind, ob ungewollt Varianten verloren gehen und ob Zugumstellungen in anderen Kapiteln betroffen sind. **Zusammenführen** einer redundanten Variante geht nur, wenn **jeder Zugübergang** (Stellung + Zug, auch der Zug in die Variante hinein) anderswo vorkommt und **keine Kommentare oder Bewertungszeichen** nur dort stehen — sonst lehnt die App ab, damit deine Repertoireabdeckung nie schrumpft. Ergebnis: eine **neue** Datei „…_revidiert_‹Datum›.pgn" plus eine Datei mit dem **Unterschied** zur alten Fassung. Dein Original bleibt **unverändert**.

Mögliche Vorschlagsarten: Repertoirezug ersetzen (alter Zug wahlweise als Nebenvariante behalten) · gegnerische Fortsetzung ergänzen · Variantenende erweitern · redundante Variante zusammenführen · Zugreihenfolge ändern · theoretischen Kommentar ergänzen.

### 16.7 Bericht & Einstellungen

**Bericht** (die Links unter Schritt ③):

- **Exportieren …** — legt einen **neuen Ordner** an: `bericht.json` (vollständig, maschinenlesbar, mit Schemadatei), CSV-Tabellen für Tabellenprogramme, eine **annotierte PGN-Kopie** (Bewertungen als Kommentare, Original unverändert) und einen lesbaren **`revisionsbericht.md`**. Nichts wird überschrieben.
- **Bericht speichern / öffnen …** — eine Analyse aufheben und später weiterbearbeiten (auch unvollständige; ältere Berichte lassen sich weiter öffnen).
- **Fassungen vergleichen …** — siehe 16.6.

**Einstellungen** (Schritt ① → Feineinstellungen → **Weitere Einstellungen**): Prüfschwellen (ab wie viel Verlust „untersuchen", „hoch", „dringend"; Standard: Zugverlust 30 / 60 / 100 cp, Stellungsnachteil 50 / 100 / 150 cp; Klasse A „gravierender Bewertungsverlust" ab 300 cp) · Engine-Profile · Datenbank-Einstellungen (Zeiträume, Häufigkeitsschwelle 5 %, Mindestpartien 20, Alter des Zwischenspeichers) · Lichess-Token.

### 16.8 Ehrlich: Grenzen der Theorieanalyse

- **Stockfish** bewertet objektiv, aber nicht unfehlbar; auch bei Tiefe 22 oder 30 können Bewertungen in komplizierten Stellungen schwanken. Widersprüche zeigt die App an (Klasse F).
- **Meisterpraxis** ist Statistik, kein Beweis. Turnier und Link zur Originalpartie liefert Lichess nicht; das Turnier steht nur in der vollständigen PGN der Referenzpartie.
- Die **Prioritäten** beruhen auf einfachen, dokumentierten Schwellen. Sie ordnen die Durchsicht — die schachliche Entscheidung triffst **du**.
- Gründliche Analysen brauchen **Zeit**: ① für ein großes Repertoire ein bis zwei Stunden (danach Sekunden), ② etwa 10 Minuten, ein Kandidatenvergleich 2–3 Minuten.

---

## 17. Ehrlich: was die App (noch) nicht kann

- Sie erfindet **keine Eröffnungs-Theorie**. Tiefe und Varianten kommen aus **deinen** PGNs oder aus dem, was du im Editor ergänzt. Für mehr Tiefe: variantenreiche PGNs laden oder Äste selbst bauen.
- **Erklärungen/„Ideen"** zu Zügen sind nur so reichhaltig wie **deine eigenen Notizen** in der PGN. Dafür kann **Stockfish** dir objektiv sagen, ob ein Zug gut war, und die **Theorieanalyse** zeigt dir, wo sich ein genauer Blick lohnt — entscheiden musst du selbst.
- Für die **Meisterpraxis** braucht die App eine Internetverbindung und einen Lichess-Token; alles andere läuft lokal auf deinem Mac.
- Die App läuft **lokal auf deinem Mac**, ohne Konto und ohne Cloud.

---

*Bei Fragen: Hilfe-Menü → „Erste Schritte" / „Projektseite öffnen (GitHub)".*
