# Spec: Clio, erste Version (Demo)

Abgabe: 06.12.2026, 12 Uhr. Status: Entwurf, Stand nach dem Durchstich (05.12.2026). Die Testnaht ist so umgesetzt, aber noch nicht ausdrücklich vom Team bestätigt. Begriffe siehe Glossar, Begründungen siehe ADRs.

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
- Raspberry Pi 5 (8 GB), Luxonis OAK-D-LITE-AF (USB, 69° horizontal, ADR 0005), zwei Joy-it-Displays 1,8" (SPI, 128×160, ein Companion-Auge je Display), Bluetooth-Lautsprecher, rote LED, ein Button.
- Die Displays belegen GPIO 8, 10, 11, 18 und 20 bis 25 (Verkabelung in `docs/pi-einrichtung.md`); LED und Button brauchen andere Pins.
- Der Companion steht auf dem Schreibtisch mit Sicht auf Gesicht und Oberkörper.
- Alles in Python (ADR 0004). Die Erkennung nutzt das MediaPipe-Paket (`mediapipe==1.3.0`), die Kamera wird über `depthai` angebunden. Sie dient nur als Farbkamera, die Erkennung läuft auf dem Pi.
- Die Abhängigkeiten einschließlich `depthai` stehen in einer `requirements.txt` und liegen in einer virtuellen Umgebung mit `--system-site-packages` (GPIO und SPI für die Displays kommen als Systempakete).
- Der Pi braucht eine udev-Regel für die Kamera.
- Bilder bleiben auf dem Pi (ADR 0002). Internet ist sonst erlaubt.

**Module**
- **Erkennung:** öffnet die Kamera einmal, gibt jedes Bild an alle Erkennungsteile und macht daraus Momentbeobachtungen. Sie kennt keine Schwellen und keine Lerneinheit. Teile: Pose (anwesend), Gesicht und Augen (rohe Kopfdrehung, Lidschluss, Blickrichtung; die Arbeitsrichtung legt die Lernlogik fest und rechnet relativ dazu), Objekte (Handy).
- **Lernlogik:** nimmt Beobachtungen mit Zeitstempel und Befehle (Start, Ende) entgegen und liefert Phase, laufende Ablenkung mit Anlass, Eskalationsstufe, Lernzeit, die Zeit aller Lernblöcke und die Zeitleiste der Ablenkungen. Die Zeit wird von außen übergeben (`LearningUnit` in `clio/learning_unit.py`).
- **Ausgabe:** setzt die Eskalationsstufe in Companion-Augen, Ansage und Licht um.
- **Bedienung:** Button und Dashboard erzeugen dieselben Befehle.
- **Dashboard:** vom Pi ausgelieferte Webseite mit Live-Status, Lernzeit und Zeitleiste, ohne Kamerabild.

**Vertrag zwischen Erkennung und Lernlogik**
- Pro Bild: Zeitstempel, Person anwesend, Kopfdrehung, Handy sichtbar, Augen geschlossen, Kopf aufrecht, optional Blick abgewandt, ohne erkanntes Gesicht die Kopfdrehung kurz vor dem Verlust.
- Der Datensatz ist eine gemeinsame Python-Dataclass; unbekannt ist `None`.
- Nicht beurteilbare Werte werden als unbekannt gemeldet und zählen nach dem Ausschlussprinzip (ADR 0001) nicht als Ablenkung. Ausnahmen sind kurze Lücken innerhalb einer Unterbrechung und ein weggedrehter Kopf, der aus dem Blick gerät (siehe Regeln).

**Regeln**
- Lernzeit ist die Zeit aller Lernblöcke abzüglich Ablenkung und Abwesenheit.
- Nach dem Start wechseln Lernblock (25 min) und Pause (5 min), bis das Ende kommt. Start während einer Lerneinheit und Ende ohne eine werden ignoriert. Ein neuer Start beginnt bei null.
- Mit dem Lernblock endet auch die laufende Unterbrechung; unter der Toleranzschwelle zählt sie nicht.
- Zeitleiste: je Ablenkung (auch Abwesenheit) Beginn, Ende und Anlass. Wechselte der Anlass, steht dort der, der am längsten gemeldet wurde. Bei einer laufenden ist das Ende noch offen.
- Demo-Modus (`--demo`): Lernblock 2 min, Pause 30 s, Toleranzschwelle 5 s, Leiter bei 5, 10 und 20 s (Startwerte, noch nicht geprobt). Einzelne Werte lassen sich beim Start überschreiben, solange Toleranzschwelle und Leiter zueinander passen (Toleranzschwelle höchstens Stufe 1).
- Toleranzschwelle 10 s, Leiter bei 10, 20 und 40 s; alle Werte einstellbar.
- Eine Unterbrechung ist die laufende Zeit mit erkanntem Anlass, auch unter der Toleranzschwelle. Wechselt der Anlass, läuft sie weiter. Sie endet sofort, wenn alle erkannten Anlässe klar verneint sind.
- Kurze Lücken (Startwert 2 s, einstellbar), damit eine flackernde Erkennung die Leiter nicht ständig zurücksetzt: Wird kein Anlass mehr erkannt, aber mindestens einer ist nur unbekannt, ruht die Unterbrechung und die Eskalationsstufe steigt nicht. Wird innerhalb der Lücke wieder ein Anlass erkannt, zählt die Lücke mit zur Unterbrechung. Sonst endet die Unterbrechung am Beginn der Lücke, und die Lücke zählt als Lernzeit.
- Weggedrehter Kopf außer Sicht (ADR 0006): Ist die Kopfdrehung unbekannt, während die Person anwesend ist, und war die zuletzt bekannte Kopfdrehung weggedreht oder zeigen mindestens zwei der letzten fünf Bilder mit Gesicht den Kopf weggedreht, zählt der Kopf weiter als weggedreht, bis wieder eine Kopfdrehung in Arbeitsrichtung vorliegt.
- Augen geschlossen und Kopf aufrecht: Median der letzten 0,5 s; geschlossen ab einem Lidschlusswert von 0,5 beim offeneren Auge, aufrecht bis 15 Grad gesenkt gegen die Kamera (Startwerte, am Pi erst in einem kurzen Lauf geprüft).
- Handy: Gesucht wird nur auf jedem n-ten Bild (Startwert 5, einstellbar); ein Fund gilt bis zur nächsten Suche. Weil die Objekterkennung ein liegendes Handy nicht jedes Mal findet, ist es bis 2 s nach dem letzten Fund (Startwert) unbekannt statt verneint, es gilt also die Regel für kurze Lücken. Nach dem Wegnehmen werden die Companion-Augen deshalb erst nach etwa 2 s ruhig; diese Zeit wird nicht abgezogen.
- Arbeitsrichtung: Median der Kopfdrehung aus den ersten 3 s nach dem Start (einstellbar), gültig für die ganze Lerneinheit; kam im Lernblock keine zustande, wird im nächsten neu gemessen. War die Kopfdrehung dabei in weniger als der Hälfte der Beobachtungen oder weniger als fünfmal bekannt, beginnt die Messung von vorn. Solange gemessen wird, zählt Kopfdrehung nicht, alles andere schon.
- Ansagen sind vorab mit ElevenLabs erzeugte Audiodateien.
- Das Mikrofon des Bluetooth-Lautsprechers hört auf das Weckwort „Hey Clio“; es ersetzt Push-to-Talk (ADR 0007). Antworten über ElevenLabs sind noch nicht angeschlossen.
- Es werden keine Daten über mehrere Tage benötigt.

**Reihenfolge der Erkennung**
Abwesenheit, Kopfdrehung und Handy zuerst, dann Lidschluss, zuletzt Blickrichtung.

## Testing Decisions

- Gute Tests prüfen nur beobachtbares Verhalten: Welche Eingaben ergeben welche Lernzeit und Eskalationsstufe?
- **Naht: die Lernlogik** (umgesetzt, vom Team noch nicht ausdrücklich bestätigt). Tests speisen Beobachtungsfolgen mit simulierter Zeit ein. Abgedeckt: Toleranzschwelle, rückwirkender Abzug, Leiter und Zurücksetzen, Pausen, Abwesenheit, unbekannte Werte, Demo-Modus. Die Tests nutzen `unittest` und laufen auch auf dem Laptop.
- Erkennung, Hardware und Dashboard werden von Hand auf dem Pi geprüft. Für die Kopfdrehung helfen wenige aufgezeichnete Beispielpunkte, falls Zeit bleibt.
- Als Vorbild dienen die Tests in `tests/`, besonders `tests/test_learning.py`.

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
- Pose und Gesicht zusammen schaffen 15 Bilder/s, so viel wie die Kamera liefert (Pi, 05.12.2026). Mit der Handysuche auf jedem 5. Bild reichte die Bildrate am Pi (05.12.2026, noch ohne Lidschluss, ohne mitgeschriebene Werte); eine Suche dauert etwa 90 ms. Auch zusammen mit dem Lidschluss reichte sie.
- Stromversorgung der Kamera über USB prüfen (Netzteil des Pi, notfalls Y-Adapter oder aktiver USB-3-Hub).
- USB-3-Kabel (USB-C) für die Kamera prüfen: Bisher lief sie nur mit USB 2.
- Die Ansage geht über einen Bluetooth-Lautsprecher (der Pi 5 hat keine Klinkenbuchse). Verbindung vor der Demo prüfen.
- Ohne `dtoverlay=spi1-1cs` in `/boot/firmware/config.txt` braucht das rechte Display etwa 6 s je Bild und hält dabei alles an.
- Wird keine Pose erkannt, gilt die Person als abwesend, nicht als unbekannt. Beim tiefen Beugen stand am Pi einmal etwa 4 s `anwesend: nein`.
- Handy auf dem Tisch oder zurückgelehnte Person können außerhalb des Bildes liegen. Das Handy auf dem Tisch lag am echten Platz im Bild (05.12.2026); nach jedem Umstellen der Kamera neu prüfen.
- Lidschluss und besonders Blickrichtung sind unsicher.
- Der Autofokus kann während der Erkennung nachregeln; notfalls fest einstellen.
- Die Kopfdrehung kommt aus der Kopflage des Gesichtsmodells, weil die Pose-Ohrpunkte auf dem Pi versagt haben. Bei sehr weit gedrehtem Kopf wird kein Gesicht erkannt; die Drehung ist dann unbekannt und zählt nur nach ADR 0006 weiter als weggedreht.

**Offen**
- Blickrichtung nur, falls nach dem Lidschluss Zeit bleibt; sonst bleibt „Blick abgewandt“ unbekannt
- Spätester Termin für den Druckauftrag des Gehäuses
- Verkürzte Zeiten im Demo-Modus proben
