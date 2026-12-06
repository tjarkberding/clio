# Waveshare RoArm USB-Tests

USB-Diagnose für einen Waveshare RoArm M2 oder M3. Das Read-only-Skript fragt
einmal die aktuelle Position ab. Die separate M2-Tastatursteuerung richtet
Basis und Schulter beim Start auf 0° aus und steuert sie anschließend mit den
Pfeiltasten.

**Hinweis:** Das Öffnen des USB-Ports startet die Steuerplatine des
angeschlossenen RoArm-M2 neu. Die Firmware fährt beim Start selbstständig in
ihre Initialposition; das ist eine Bewegung, die das Testskript nicht sendet.
Vor jedem Test den Arm freiräumen und sicher aufstellen.

## Installation

```bash
python3 -m venv roarm_usb_tests/.venv
roarm_usb_tests/.venv/bin/python -m pip install -r roarm_usb_tests/requirements.txt
```

## Verbindung testen

RoArm per USB verbinden und aus dem Projektstamm starten:

```bash
roarm_usb_tests/.venv/bin/python roarm_usb_tests/roarm_usb_test.py
```

Wenn genau ein serieller Port vorhanden ist, wird er automatisch gewählt.
Andernfalls den Port explizit angeben:

```bash
roarm_usb_tests/.venv/bin/python roarm_usb_tests/roarm_usb_test.py --port /dev/ttyUSB0
```

Die serielle Baudrate ist standardmäßig `115200`; `--baudrate` kann sie ändern.
Nach dem Öffnen wartet das Skript standardmäßig 5 Sekunden auf den Start des
Controllers; mit `--startup-delay` lässt sich diese Wartezeit anpassen.
Bei Linux kann der Zugriff auf `/dev/ttyUSB0` Gruppenrechte für `dialout`
erfordern.

## M2-Tastatursteuerung

```bash
roarm_usb_tests/.venv/bin/python -m roarm_usb_tests.roarm_keyboard \
  --port /dev/ttyUSB0
```

Nach einer Sicherheitsbestätigung wartet die UI auf den Controller, aktiviert
das Drehmoment für die benötigten Gelenke und fährt Basis sowie Schulter
nacheinander auf 0°. Danach gilt:

- **← / →**: Basis jeweils 15° links/rechts
- **↑ / ↓**: Schulter jeweils 15° hoch/runter
- **t**: Zeichnet einmal einen Kreis mit 40 mm Radius
- **r**: Bewegt Basis und Schulter gemeinsam auf einer Kreisbahn um 15°
- **q** oder **Esc**: UI beenden

Die Bewegungsgeschwindigkeit beträgt 20°/s. Der Drehmomentstatus von Basis und
Schulter muss bestätigt sein; andernfalls startet die UI nicht. Das Drehmoment
bleibt beim Beenden eingeschaltet.

## Action-Cam-Nachführung

Die Nachführung verwendet die separate MediaPipe-Anwendung und deren
Laptop-Kamera. Die Action-Cam bleibt am RoArm befestigt. Aus dem grünen
Wangenmittelpunkt wird anhand des horizontalen Sichtwinkels die Richtung für
Basis und Schulter berechnet. Beim Start fährt die Schulter auf −75°; bewegt
sich die Wange im Bild nach oben oder unten, bewegt sich die Schulter jeweils
in die entgegengesetzte Richtung. Die Eingabe muss kalibriert sein:

- `--camera-hfov-deg`: horizontaler Sichtwinkel der Laptop-Kamera; den Wert
  anhand ihrer Spezifikation ermitteln.
- `--camera-center-base-deg`: Basiswinkel, bei dem die Action-Cam auf die
  Bildmitte der Laptop-Kamera zeigt. Diesen Winkel in Grad durch Ausrichten
  der Action-Cam auf einen mittigen Referenzpunkt bestimmen. Positive
  Basiswinkel entsprechen der Linksdrehung.
- `--camera-center-shoulder-deg`: optionaler Schulterwinkel für die Bildmitte;
  ohne Angabe wird die Schulter-Startposition von −75° verwendet.

Beispiel (Werte durch die gemessenen Kalibrierwerte ersetzen):

```bash
roarm_usb_tests/.venv/bin/python -m roarm_usb_tests.roarm_face_tracker \
  --port /dev/ttyUSB0 \
  --camera-hfov-deg 70 \
  --camera-center-base-deg 25
```

Die Face-Safety-Anwendung läuft dabei mit `face_safety/.venv/bin/python` und
öffnet die Laptop-Kamera. Für einen anderen Interpreter kann
`--camera-python` angegeben werden. **Q/Esc** im Kamerafenster oder **Ctrl+C**
beendet die Nachführung. Bei fokussiertem Kamerafenster verschieben **← / →**
den Basis-Offset und **↑ / ↓** den Schulter-Offset jeweils um 15°; die Offsets
bleiben für die laufende Nachführung erhalten. **t** bewegt den Ellenbogen pro
Tastendruck um +60°; **r** setzt den Ellenbogen auf die beim Start gemessene
Position zurück. Für den Ellenbogen gibt es keine softwareseitige
Umdrehungsbegrenzung; für t/r wird die gewählte Geschwindigkeit erhöht und
bei 100°/s begrenzt.
Wangen-Koordinaten werden höchstens zweimal pro Sekunde
ausgegeben und verarbeitet, damit der Controller nicht mit alten Positionen
überlastet wird. Die Wangen-Nachführung verstärkt den berechneten Winkel um den
Faktor 10. `--max-deviation-deg` begrenzt beide nachgeführten Gelenke weiterhin
auf höchstens ±70° um die Startpose (Standard). Ohne erkanntes Gesicht bleibt
der Arm an seiner letzten Position; Pfeiltasten können ihn weiterhin relativ
dazu bewegen. Vor dem Start ist eine Sicherheitsbestätigung erforderlich; der
Arm muss frei stehen und die Action-Cam sicher befestigt sein. Die Nachführung
läuft standardmäßig mit 20°/s und höchstens 100°/s. Die Begrenzung ist keine
validierte Kollisionsvermeidung.

## Unit-Tests (ohne Roboter)

```bash
roarm_usb_tests/.venv/bin/python -m unittest discover \
  -s roarm_usb_tests -v
```

Die Tests verwenden eine serielle Attrappe und senden nichts an Hardware.
