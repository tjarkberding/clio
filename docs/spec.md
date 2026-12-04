# Spec: Clio, erste Version (Demo)

Abgabe: 06.12.2026, 12 Uhr. Status: Entwurf, die Testnähte sind noch nicht vom Team bestätigt. Begriffe siehe Glossar, Begründungen siehe ADRs.

## Problem Statement

Wenn ich lerne, merke ich oft nicht, wann ich abschweife, und am Ende weiß ich nicht, wie viel der Zeit ich wirklich gelernt habe. Reine Timer messen nur, wie lange ich am Tisch sitzen wollte. Eine Kamera, die meine Bilder in die Cloud schickt, will ich in meinem Zimmer nicht haben.

## Solution

Ein **Companion** auf dem Schreibtisch begleitet meine **Lerneinheit**. Er erkennt lokal, wann ich während eines **Lernblocks** abgelenkt oder weg bin, holt mich über eine **Eskalationsleiter** zurück und zeigt mir in einem Dashboard meine **Lernzeit**. Kein Kamerabild verlässt das Gerät.

Pitch: „Ein Lernbegleiter, der merkt, wann du wirklich lernst, ohne dass ein Bild dein Zimmer verlässt.“

## User Stories

1. Als Lernende:r will ich eine Lerneinheit per Knopfdruck starten, damit ich ohne Laptop anfangen kann.
2. Als Lernende:r will ich eine Lerneinheit durch langes Drücken beenden, damit ich dafür nichts weiter brauche.
3. Als Lernende:r will ich eine Lerneinheit auch im Dashboard starten und beenden, damit ich den bequemeren Weg wählen kann.
4. Als Lernende:r will ich zu Beginn 3 Sekunden lang meine **Arbeitsrichtung** festlegen, damit der Standort des Companion keine Fehlalarme auslöst.
5. Als Lernende:r will ich Lernblöcke von 25 Minuten und Pausen von 5 Minuten, damit ich nach Pomodoro arbeite.
6. Als Lernende:r will ich, dass in der Pause nichts als Ablenkung oder Abwesenheit zählt, damit ich mich frei bewegen kann.
7. Als Lernende:r will ich, dass erkannt wird, wenn ich nicht am Platz bin, damit diese Zeit nicht als Lernzeit zählt.
8. Als Lernende:r will ich, dass ein von der Arbeitsrichtung weggedrehter Kopf erkannt wird, damit Abschweifen auffällt.
9. Als Lernende:r will ich, dass ein gesenkter Kopf allein nicht zählt, damit Lesen und Schreiben nicht bestraft werden.
10. Als Lernende:r will ich, dass ein sichtbares Handy als Ablenkung zählt, auch wenn es nur daliegt, damit es außer Sicht bleibt.
11. Als Lernende:r will ich, dass geschlossene Augen bei aufrechtem Kopf erkannt werden, damit Wegdösen auffällt.
12. Als Lernende:r will ich, dass langes Wegschauen bei geradem Kopf möglichst erkannt wird, damit Abschweifen nur mit den Augen auffällt.
13. Als Lernende:r will ich, dass Unterbrechungen unter der Toleranzschwelle (10 s) ignoriert werden, damit kurzes Nachdenken nicht stört.
14. Als Lernende:r will ich, dass eine längere Ablenkung ab ihrem Beginn abgezogen wird, damit meine Lernzeit ehrlich ist.
15. Als Lernende:r will ich nach 10 s Ablenkung böse **Companion-Augen** sehen, damit ich leise erinnert werde.
16. Als Lernende:r will ich nach 20 s eine Ansage hören, damit ich die Erinnerung nicht übersehe.
17. Als Lernende:r will ich nach 40 s rotes Licht sehen, damit die Reaktion deutlich wird.
18. Als Lernende:r will ich, dass bei Abwesenheit dieselbe Leiter gilt, damit Weggehen genauso behandelt wird.
19. Als Lernende:r will ich, dass sofort alles zurückgesetzt wird, sobald ich wieder bei der Sache bin, damit der Companion nicht weiter nervt.
20. Als Lernende:r will ich, dass das Display im Normalzustand ruhige Companion-Augen zeigt, damit ich sehe, dass der Companion aktiv ist.
21. Als Lernende:r will ich im Dashboard den Live-Status sehen, damit ich weiß, was der Companion gerade erkennt.
22. Als Lernende:r will ich die Lernzeit im Verhältnis zur Zeit der Lernblöcke sehen, damit ich weiß, wie viel ich wirklich gelernt habe.
23. Als Lernende:r will ich eine Zeitleiste der Ablenkungen mit ihrem Anlass sehen, damit ich meine Muster erkenne.
24. Als Lernende:r will ich, dass kein Kamerabild gespeichert oder übertragen wird, damit mein Zimmer privat bleibt.
25. Als Vorführende:r will ich einen Demo-Modus mit verkürzten Zeiten, damit die ganze Leiter in wenigen Minuten zu sehen ist.
26. Als Vorführende:r will ich Schwellen und Zeiten einstellen können, damit ich sie vor der Demo an den Raum anpassen kann.
27. Als Vorführende:r will ich, dass die Ansagen ohne Internet funktionieren, damit schlechtes WLAN die Demo nicht stört.
28. Als Entwickler:in will ich die Lernlogik mit simulierten Eingaben betreiben, damit ich ohne Pi und Kamera arbeiten kann.

## Implementation Decisions

**Plattform**
- Raspberry Pi 5 (8 GB), Joy-it-Weitwinkelkamera (120°, IMX219), Joy-it-Display 1,8" (SPI, 128×160), Lautsprecher, rote LED, ein Button.
- Der Companion steht auf dem Schreibtisch mit Sicht auf Gesicht und Oberkörper.
- Alles in C++ (ADR 0003). Die Erkennung nutzt MediaPipe.
- Bilder bleiben auf dem Pi (ADR 0002). Internet ist sonst erlaubt.

**Module**
- **Erkennung:** macht aus Kamerabildern Momentbeobachtungen. Sie kennt keine Schwellen und keine Lerneinheit. Teile: Pose (anwesend, rohe Kopfdrehung; die Arbeitsrichtung legt die Lernlogik fest und rechnet relativ dazu), Gesicht und Augen (Lidschluss, Blickrichtung), Objekte (Handy).
- **Lernlogik:** nimmt Beobachtungen mit Zeitstempel und Befehle (Start, Ende) entgegen und liefert Phase, laufende Ablenkung mit Anlass, Eskalationsstufe und Lernzeit. Die Zeit wird von außen übergeben.
- **Ausgabe:** setzt die Eskalationsstufe in Companion-Augen, Ansage und Licht um.
- **Bedienung:** Button und Dashboard erzeugen dieselben Befehle.
- **Dashboard:** vom Pi ausgelieferte Webseite mit Live-Status, Lernzeit und Zeitleiste, ohne Kamerabild.

**Vertrag zwischen Erkennung und Lernlogik**
- Pro Bild: Zeitstempel, Person anwesend, Kopfdrehung, Handy sichtbar, Augen geschlossen, Kopf aufrecht, optional Blick abgewandt.
- Nicht beurteilbare Werte werden als unbekannt gemeldet und zählen nach dem Ausschlussprinzip (ADR 0001) nicht als Ablenkung.

**Regeln**
- Lernzeit ist die Zeit aller Lernblöcke abzüglich Ablenkung und Abwesenheit.
- Toleranzschwelle 10 s, Leiter bei 10, 20 und 40 s; alle Werte einstellbar.
- Ansagen sind vorab mit ElevenLabs erzeugte Audiodateien.
- Es werden keine Daten über mehrere Tage benötigt.

**Reihenfolge der Erkennung**
Abwesenheit, Kopfdrehung und Handy zuerst, dann Lidschluss, zuletzt Blickrichtung.

## Testing Decisions

- Gute Tests prüfen nur beobachtbares Verhalten: Welche Eingaben ergeben welche Lernzeit und Eskalationsstufe?
- **Vorgeschlagene Naht (noch zu bestätigen): die Lernlogik.** Tests speisen Beobachtungsfolgen mit simulierter Zeit ein. Abgedeckt: Toleranzschwelle, rückwirkender Abzug, Leiter und Zurücksetzen, Pausen, Abwesenheit, unbekannte Werte, Demo-Modus.
- Erkennung, Hardware und Dashboard werden von Hand auf dem Pi geprüft. Für die Kopfdrehung helfen wenige aufgezeichnete Beispielpunkte, falls Zeit bleibt.
- Zum Zeitpunkt des Entwurfs gab es noch keinen Code oder vorhandene Tests als Vorbild.

### C++-Grundgerüst

`clio/learning.hpp` enthält den gemeinsamen Beobachtungsdatensatz und die Lernlogik für einen Lernblock. Alle Zeitstempel sind simulierte oder extern gelieferte `std::chrono::milliseconds` auf derselben monotonen Zeitachse. `Learning` beginnt zum angegebenen Zeitpunkt; `observe` übernimmt jeweils den neuen Zustand ab dem Beobachtungszeitpunkt, `status` berechnet den Stand zum abgefragten Zeitpunkt und `finish` beendet den Lernblock. Zwischen Beobachtungen gilt die letzte Beobachtung. Zeitstempel dürfen nicht zurückgehen; eine Statusabfrage verändert den Zustand nicht.

Alle Erkennungswerte sind optional: `std::nullopt` bedeutet unbekannt. Die rohe horizontale Kopfdrehung und die optionale Arbeitsrichtung sind Winkel in Grad; ohne Arbeitsrichtung wird Kopfdrehung nicht als Ablenkung gewertet. Der einstellbare Grenzwert für die kleinste Winkeldifferenz ist standardmäßig 30 Grad und wird nur bei Überschreitung ausgelöst. Nicht endliche Messwerte gelten als unbekannt. Ein erkennbar vorhandener Ablenkungsgrund zählt auch dann, wenn andere Werte unbekannt sind. Solange mindestens ein Grund besteht, läuft dieselbe Unterbrechung weiter, auch wenn sich ihr Anlass ändert. Unterbrechungen ab einschließlich der Toleranzschwelle werden vollständig abgezogen; die Eskalationsstufen gelten jeweils ab einschließlich ihrer Schwelle. Pausen und die Ermittlung der Arbeitsrichtung sind nicht Teil dieses Grundgerüsts.

Ohne Kamera oder Pi bauen und testen: `cmake -S . -B build`, `cmake --build build` und `ctest --test-dir build --output-on-failure`.

## Out of Scope

- Erkennung über Kopfhörer
- Papierkugel-Kanone und Petting
- Alles, was am Laptop passiert (zum Beispiel YouTube zählt als Lernzeit)
- Live erzeugte Ansagen
- Kamerabild im Dashboard
- Verlauf über mehrere Tage

## Further Notes

**Zeitplan:** Durchstich Samstag, 05.12., 14 Uhr (Kopf wegdrehen löst böse Companion-Augen aus). Funktionsstopp Samstag 22 Uhr. Sonntag Schwellen einstellen, Demo proben, Video als Ersatz aufnehmen.

**Aufteilung:** Person 1 Eye-Tracking, Person 2 Pose-Tracking, Person 3 Dashboard, Person 4 CAD und Hardware.

**Risiken**
- MediaPipe in C++ auf dem Pi ist ungeprüft. Vorgeschlagener, nicht vereinbarter Kontrollpunkt: Samstag 10 Uhr ein Gesicht in einem C++-Programm erkennen.
- Kamerakabel für den 22-poligen Anschluss des Pi 5 prüfen.
- Pi-5-Unterstützung des Displays prüfen.
- Gesicht im Weitwinkelbild klein: Lidschluss und besonders Blickrichtung sind unsicher.
- Kopfdrehung aus Pose-Punkten kann stark rauschen; Ausweichweg ist die Kopflage aus dem Gesichtsmodell.

**Offen**
- Genaue Definition und Abbruchgrenze für die Blickrichtung
- Spätester Termin für den Druckauftrag des Gehäuses- Verkürzte Zeiten im Demo-Modus
