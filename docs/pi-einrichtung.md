# Kamera und MediaPipe auf dem Pi einrichten

Voraussetzungen: Raspberry Pi 5 mit Debian 13 (Trixie) und Python 3.13, die OAK-D Lite per USB-3-Kabel an einem blauen Port. Zugang zum Pi siehe [pi-zugang.md](pi-zugang.md).

Alle Befehle laufen auf dem Pi im Wurzelverzeichnis des Repos.

## 1. udev-Regel (einmal pro Pi)

Ohne diese Regel darf nur `root` die Kamera öffnen.

```bash
echo 'SUBSYSTEM=="usb", ATTRS{idVendor}=="03e7", MODE="0666"' | sudo tee /etc/udev/rules.d/80-movidius.rules
sudo udevadm control --reload-rules && sudo udevadm trigger
```

## 2. Virtuelle Umgebung

```bash
python3 -m venv --system-site-packages .venv
.venv/bin/pip install -r requirements.txt
```

`--system-site-packages` brauchen die Displays und das rote Licht: Sie nutzen die Systempakete `python3-rpi-lgpio`, `python3-spidev` und `python3-gpiozero` (auf unserem Pi installiert). Per pip lässt sich `lgpio` dort nicht bauen, weil `swig` fehlt. Eine schon vorhandene Umgebung stellt man in `.venv/pyvenv.cfg` mit `include-system-site-packages = true` um und installiert danach die Anforderungen erneut.

Auf dem Pi geprüft am 05.12.2026: Python 3.13.5, `mediapipe` 1.3.0, `depthai` 3.13.0 und NumPy 2.5.5 laufen zusammen in einer Umgebung.

## 3. Gesichtsmodell

`models/` steht nicht im Git.

```bash
mkdir -p models
curl -L --fail -o models/face_landmarker.task https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task
```

## 4. Starten

```bash
.venv/bin/python -m clio.face
```

Etwa jede halbe Sekunde erscheint eine Zeile wie `Gesicht: ja    (8/8 Bildern, 15.0 Bilder/s)  Kopfdrehung   +3.7 Grad (roh   +3.5 Grad)`. `Strg+C` beendet, mit `--seconds 30` endet das Programm von selbst. Es speichert und überträgt keine Bilder.

## 5. Pose-Punkte

Einmalig das Pose-Modell laden (etwa 5,8 MB):

```bash
curl -L --fail -o models/pose_landmarker_lite.task https://storage.googleapis.com/mediapipe-models/pose_landmarker/pose_landmarker_lite/float16/latest/pose_landmarker_lite.task
```

Starten:

```bash
.venv/bin/python -m clio.pose
```

Etwa jede Sekunde erscheinen Bildrate, Rechenzeit der Erkennung sowie Nase, Ohren und Schultern. Beim Beenden folgt die mittlere Bildrate. Die Zeile `anwesend` gilt für das letzte Bild: ja, wenn Nase oder eine Schulter sichtbar ist. Die Kamera liefert höchstens 15 Bilder pro Sekunde.

Gemessen am 05.12.2026 auf dem Pi (45 s, eine Person, nur Pose, Kamera an USB 2): im Mittel 14,9 Bilder/s, Erkennung meist 27 bis 30 ms je Bild.

## 6. Durchstich: Kopf wegdrehen macht die Companion-Augen böse

Braucht beide Modelle aus Schritt 3 und 5, die [Displays](#displays-mit-den-companion-augen), das [rote Licht](#rotes-licht) und für die Ansage den [Bluetooth-Lautsprecher](#ansage-über-bluetooth).

```bash
.venv/bin/python -m clio
```

In den ersten 3 s in die Arbeitsrichtung schauen. Wer den Kopf länger als 10 s um mehr als 20 Grad davon wegdreht, sieht `Companion-Augen: böse`; Zurückdrehen gibt `Companion-Augen: ruhig`. Die Companion-Augen erscheinen auf den beiden Displays (ruhig blau, böse rot) und zusätzlich als Text. Etwa jede Sekunde erscheinen außerdem Arbeitsrichtung, Kopfdrehung, `anwesend`, Dauer der Unterbrechung, Anlass, Lernzeit und Bildrate. `Strg+C` beendet und nennt die Lernzeit.

Geprüft am 05.12.2026 auf dem Pi mit einer Person, Kamera direkt links neben dem Laptop (Arbeitsrichtung je nach Lauf -17 bis -37 Grad, 15 Bilder/s, Kamera an USB 2):

- Wegdrehen nach links macht die Companion-Augen nach 10 s böse, Zurückdrehen macht sie ruhig.
- Gesenkter Kopf und kurze Blicke zur Seite lösen nichts aus.
- **Wegdrehen nach rechts wird bei diesem Aufbau meist nicht erkannt.** In einer Messung mit langsamem Drehen ging das Gesicht etwa 55 bis 60 Grad rechts von der Kamera verloren. Bei Arbeitsrichtung -26 Grad blieb nur ein Fenster von etwa 20 bis 30 Grad; weiter gedreht gilt die Kopfdrehung als unbekannt. Nach links wurde das Gesicht bis mindestens +50 Grad erkannt.

Abhilfe wäre eine Kamera möglichst in Arbeitsrichtung (Arbeitsrichtung nahe 0), das ist nicht nachgeprüft. Für die Demo mit diesem Aufbau nach links wegschauen.

Späterer Lauf mit Displays (Arbeitsrichtung -14 Grad): Mäßiges Wegdrehen nach rechts (etwa -50 Grad) machte die Companion-Augen böse. Ganz über die Schulter nach rechts ging das Gesicht verloren, die Companion-Augen blieben ruhig.

Mit ADR 0006 (zwei der letzten fünf Bilder), Arbeitsrichtung -20 Grad, eine Person: Mäßig rechts, ganz rechts und ganz links machten die Companion-Augen auf den Displays jeweils nach 10 s böse, Zurückdrehen machte sie ruhig. Das ersetzt die Einschränkung beim Wegdrehen nach rechts aus den früheren Läufen. Tiefes Lesen, auch direkt nach einem kurzen Seitenblick, löste live nichts aus. Das Gesicht ging dabei aber nicht längere Zeit verloren; der Fehlalarm, den ADR 0006 in Kauf nimmt, ist also nicht ausgeschlossen. Beim tiefen Beugen stand einmal für etwa 4 s `anwesend: nein`; ab 10 s zählte das als Abwesenheit.

Abwesenheit (#8), am 05.12.2026 am Pi geprüft, Ergebnis ohne mitgeschriebene Konsolenausgabe: Weggehen zählte nach 10 s als Abwesenheit und wurde ab Beginn abgezogen, die Rückkehr machte die Companion-Augen wieder ruhig, tiefes Beugen löste keine Abwesenheit aus.

## Kopfdrehung

`clio.face` gibt die rohe Kopfdrehung mit aus: 0 zur Kamera, zur eigenen linken Seite positiv, geglättet mit dem Median der letzten 0,5 s. Ohne erkanntes Gesicht ist sie unbekannt.

Sie kommt aus der Kopflage des Gesichtsmodells, nicht aus den Pose-Ohrpunkten (Vorversuch #17). Vergleich auf dem Pi am 05.12.2026 (eine Person, Abweichung von geradeaus):

| Bewegung | Pose-Ohrpunkte | Gesichtsmodell |
| --- | --- | --- |
| nach rechts | 0 Grad | -44 Grad |
| Kopf gesenkt | -5 Grad (früherer Lauf: bis etwa -27) | -4 Grad, Streuung etwa 3 Grad |
| sehr weit nach links | kurz +25 Grad | kein Gesicht, unbekannt |

Eine normale Drehung nach links funktioniert laut Handtest; Zahlen dazu gibt es nicht. Wer so weit dreht, dass das Gesicht nicht mehr erkannt wird, hat eine unbekannte Kopfdrehung. War er unmittelbar davor weggedreht und ist noch anwesend, zählt er weiter als abgelenkt (ADR 0006). Die Messungen weiter oben stammen von vor dieser Regel.

Beide Modelle zusammen: 15 Bilder/s, Pose 27 ms, Gesicht 17 ms je Bild.

Die Kamera steht auf unserem Aufbau auf dem Kopf; `clio/camera.py` dreht das Bild (`UPSIDE_DOWN`). Steht sie aufrecht, dort auf `False` setzen.

## Displays mit den Companion-Augen

Zwei Joy-it RB-TFT1.8 (ST7735R, 128×160), quer eingebaut, je ein Auge. Links und rechts von vorn gesehen. So sind sie auf unserem Pi gesteckt; das weicht bei DC und RES von der Joy-it-Anleitung ab.

| Display | Links | Rechts |
| --- | --- | --- |
| VCC | 3,3 V (nicht 5 V) | 3,3 V (nicht 5 V) |
| GND | GND | GND |
| SCL | GPIO 11 | GPIO 21 |
| SDA | GPIO 10 | GPIO 20 |
| CS | GPIO 8 | GPIO 18 |
| RS/DC | GPIO 24 | GPIO 23 |
| RES | GPIO 25 | GPIO 22 |

SPI muss eingeschaltet sein (`sudo raspi-config`, *Interface Options* → *SPI*). Das linke Display ist um 180 Grad gedreht eingebaut, `clio/display.py` gleicht das aus. Die Pakete kommen aus Schritt 2.

Das rechte Display liegt auf den Pins des zweiten Hardware-SPI. Ist es nicht eingeschaltet (`/dev/spidev1.0` fehlt), steuert das Programm es in Software an, dann dauert jedes Bild etwa 6 s und hält so lange alles an. Einschalten mit `sudo dtoverlay spi1-1cs` (bis zum Neustart) oder dauerhaft mit `dtoverlay=spi1-1cs` in `/boot/firmware/config.txt`.

Probe ohne Kamera, mit simulierter Ablenkung:

```bash
.venv/bin/python -m clio.simulation
```

Die Companion-Augen sind ruhig (blau), nach 15 s böse (rot) und nach 20 s wieder ruhig. Nach 25 s endet das Programm. Das Display wird beim Programmende dunkel. Erscheinen Rot und Blau vertauscht oder ist das Bild verschoben, in `clio/display.py` bei `st7735` `bgr=True` beziehungsweise `h_offset` und `v_offset` setzen.

## Rotes Licht

Eine RGB-LED mit gemeinsamer Masse: Rot an GPIO 17, Grün an GPIO 27, Blau an GPIO 5. Clio nutzt nur Rot (`clio/red_light.py`); es leuchtet ab 40 s einer Unterbrechung (Eskalationsstufe 3). Die Belegung stammt aus dem Testskript `~/oak/buzz_led.py` auf unserem Pi; mit `clio` ist sie noch nicht am Pi geprüft.

## Ansage über Bluetooth

Die Ansage kommt nach 20 s einer Unterbrechung (Eskalationsstufe 2) aus einem Bluetooth-Lautsprecher. Abgespielt wird mit `aplay` über [BlueALSA](https://github.com/arkq/bluez-alsa); ein Desktop oder eine Anmeldung ist dafür nicht nötig. Noch nicht am Pi geprüft.

Pakete (einmal pro Pi):

```bash
sudo apt install bluez-alsa-utils libasound2-plugin-bluez
```

Danach muss der BlueALSA-Dienst laufen (`systemctl list-units 'blue*'`). Läuft auf dem Pi PipeWire oder PulseAudio, kann es BlueALSA den Lautsprecher streitig machen; auf unserem Pi ist beides nicht installiert.

Lautsprecher koppeln (einmal je Lautsprecher): In den Kopplungsmodus versetzen, dann `bluetoothctl` starten und dort nacheinander eingeben. `XX:XX:XX:XX:XX:XX` ist die Adresse, die beim Suchen neben dem Namen erscheint.

```text
power on
agent on
scan on
pair XX:XX:XX:XX:XX:XX
trust XX:XX:XX:XX:XX:XX
connect XX:XX:XX:XX:XX:XX
scan off
quit
```

Nach einem Neustart oder Ausschalten genügt meist `bluetoothctl connect XX:XX:XX:XX:XX:XX`. Probe ohne Kamera, sobald die Ansagen [erzeugt](#ansagen-erzeugen) sind:

```bash
aplay -D bluealsa clio/announcements/ansage-1.wav
```

`bluealsa` meint den zuletzt verbundenen Lautsprecher. Eine andere Ausgabe wählt `python -m clio --audio-device NAME` (Namen listet `aplay -L`). Ist kein Lautsprecher verbunden, meldet `aplay` das in der Konsole, und alles andere läuft weiter.

### Ansagen erzeugen

Die Ansagen gehören als WAV-Dateien in `clio/announcements/` ins Git; im Betrieb braucht es dann kein Internet. **Noch sind sie nicht erzeugt**, bis dahin bleibt die Ansage stumm. Erzeugen (und neu erzeugen nach geänderten Texten in `clio/generate_announcements.py`) geht auf jedem Rechner mit Internet; der API-Schlüssel von ElevenLabs gehört nicht ins Repo.

```powershell
$env:ELEVENLABS_API_KEY = "..."
python -m clio.generate_announcements
```

## Wenn es nicht geht

- **Die Kamera lässt sich nicht öffnen:** Es kann nur ein Programm gleichzeitig sie verwenden. Prüfen mit `ps aux | grep python` und mit den anderen absprechen. Läuft auf unserem Pi der Dienst `oak-live` (Live-Ansicht, nicht Teil des Repos), belegt er die Kamera: `systemctl --user stop oak-live`, hinterher `systemctl --user start oak-live`.
- **`USB: HIGH` statt `USB: SUPER`:** Die Kamera läuft nur mit USB 2. Kabel und Port prüfen.
