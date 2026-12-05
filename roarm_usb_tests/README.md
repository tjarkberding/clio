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

## Unit-Tests (ohne Roboter)

```bash
roarm_usb_tests/.venv/bin/python -m unittest discover \
  -s roarm_usb_tests -v
```

Die Tests verwenden eine serielle Attrappe und senden nichts an Hardware.
