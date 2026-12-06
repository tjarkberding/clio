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

Etwa jede halbe Sekunde erscheint eine Zeile wie `Gesicht: ja    (8/8 Bildern, 15.0 Bilder/s)  Kopfdrehung   +3.7 Grad (roh   +3.5 Grad), Lidschluss 0.08, gesenkt   +2.0 Grad`. `Strg+C` beendet, mit `--seconds 30` endet das Programm von selbst. Es speichert und überträgt keine Bilder.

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

## 6. Handy-Modell

Einmalig den Objektdetektor EfficientDet-Lite0 laden:

```bash
curl -L --fail -o models/efficientdet_lite0.tflite https://storage.googleapis.com/mediapipe-models/object_detector/efficientdet_lite0/float32/1/efficientdet_lite0.tflite
```

Am Platz prüfen, ob ein Handy auf dem Tisch im Bild liegt und erkannt wird:

```bash
.venv/bin/python -m clio.phone
```

Etwa jede Sekunde erscheinen Bilder mit Fund, Bildrate, Rechenzeit sowie zum sichersten Fund Sicherheit, Mitte im Bild (0 bis 1 ab links oben) und Größe. Handy dorthin legen, wo es im Alltag liegt, flach und auch mit der Rückseite nach oben. Bleibt es bei `kein Handy`, die Kamera nach unten neigen oder `SCORE_THRESHOLD` in `clio/phone.py` senken.

## 7. Durchstich: Kopf wegdrehen macht die Companion-Augen böse

Braucht die drei Modelle aus Schritt 3, 5 und 6, die [Displays](#displays-mit-den-companion-augen) und für Eskalationsstufe 3 das [rote Licht](#rotes-licht). Die [Ansage](#ansage-über-bluetooth) spielt nur zusammen mit dem Dashboard, siehe [starten.md](starten.md).

```bash
.venv/bin/python -m clio
```

Die Lerneinheit beginnt mit dem ersten Bild (einen Button gibt es noch nicht, #10). In den ersten 3 s in die Arbeitsrichtung schauen. Wer den Kopf länger als 10 s um mehr als 20 Grad davon wegdreht, sieht `Companion-Augen: böse`; Zurückdrehen gibt `Companion-Augen: ruhig`. Die Companion-Augen erscheinen auf den beiden Displays (ruhig blau, böse rot) und zusätzlich als Text. Etwa jede Sekunde erscheinen außerdem Arbeitsrichtung, Kopfdrehung, `anwesend`, Dauer der Unterbrechung, Anlass, Lernzeit, Bildrate, Lidschluss und Neigung. Auch [geschlossene Augen bei aufrechtem Kopf](#lidschluss) machen die Companion-Augen nach 10 s böse. `Strg+C` beendet die Lerneinheit und nennt die Ablenkungen und die Lernzeit.

Nach 25 min Lernblock folgen 5 min Pause, in der nichts zählt; die Zeile beginnt mit `Lernblock` oder `Pause`. Für die Vorführung verkürzt der Demo-Modus die Zeiten (Lernblock 2 min, Pause 30 s, Leiter bei 5, 10 und 20 s):

```bash
.venv/bin/python -m clio --demo
```

Zeiten und Schwellen lassen sich einzeln einstellen, auch zusammen mit `--demo`, zum Beispiel `--head-turn-threshold 30 --max-lowered 20`. Alle Optionen zeigt `.venv/bin/python -m clio --help`. Der Demo-Modus wurde am 05.12.2026 am Pi geprüft, noch ohne die Handy-Erkennung: Wegdrehen und Abwesenheit zählten, in der Pause zählte nichts, danach begann der nächste Lernblock. Die einzelnen Optionen sind am Pi nicht geprüft.

Ein sichtbares Handy zählt ebenso: Liegt es länger als 10 s im Bild, werden die Companion-Augen böse. Gesucht wird nur auf jedem 5. Bild (`--phone-every` ändert das), damit die Bildrate für Pose und Gesicht reicht. `Handy: ja` heißt, dass die letzte Suche eines fand. Nach dem Wegnehmen werden die Companion-Augen erst nach etwa 2 s ruhig; diese Zeit wird nicht abgezogen. Geprüft am 05.12.2026 am Pi, noch ohne die Lidschluss-Erkennung, Ergebnis ohne mitgeschriebene Konsolenausgabe: Ein Handy auf dem Tisch lag im Bild und wurde erkannt, es zählte als Ablenkung, und die Bildrate reichte. Eine Handysuche allein dauerte etwa 90 ms (Zufallsbild, ohne Pose und Gesicht). Danach am selben Tag zusammen mit der Lidschluss-Erkennung geprüft, ebenfalls ohne mitgeschriebene Konsolenausgabe: Handy und geschlossene Augen zählten, Lesen mit gesenktem Kopf löste nichts aus, die Bildrate reichte.

Geprüft am 05.12.2026 auf dem Pi mit einer Person, Kamera direkt links neben dem Laptop (Arbeitsrichtung je nach Lauf -17 bis -37 Grad, 15 Bilder/s, Kamera an USB 2):

- Wegdrehen nach links macht die Companion-Augen nach 10 s böse, Zurückdrehen macht sie ruhig.
- Gesenkter Kopf und kurze Blicke zur Seite lösen nichts aus.
- **Wegdrehen nach rechts wird bei diesem Aufbau meist nicht erkannt.** In einer Messung mit langsamem Drehen ging das Gesicht etwa 55 bis 60 Grad rechts von der Kamera verloren. Bei Arbeitsrichtung -26 Grad blieb nur ein Fenster von etwa 20 bis 30 Grad; weiter gedreht gilt die Kopfdrehung als unbekannt. Nach links wurde das Gesicht bis mindestens +50 Grad erkannt.

Abhilfe wäre eine Kamera möglichst in Arbeitsrichtung (Arbeitsrichtung nahe 0), das ist nicht nachgeprüft. Für die Demo mit diesem Aufbau nach links wegschauen.

Späterer Lauf mit Displays (Arbeitsrichtung -14 Grad): Mäßiges Wegdrehen nach rechts (etwa -50 Grad) machte die Companion-Augen böse. Ganz über die Schulter nach rechts ging das Gesicht verloren, die Companion-Augen blieben ruhig.

Mit ADR 0006 (zwei der letzten fünf Bilder), Arbeitsrichtung -20 Grad, eine Person: Mäßig rechts, ganz rechts und ganz links machten die Companion-Augen auf den Displays jeweils nach 10 s böse, Zurückdrehen machte sie ruhig. Das ersetzt die Einschränkung beim Wegdrehen nach rechts aus den früheren Läufen. Tiefes Lesen, auch direkt nach einem kurzen Seitenblick, löste live nichts aus. Das Gesicht ging dabei aber nicht längere Zeit verloren; der Fehlalarm, den ADR 0006 in Kauf nimmt, ist also nicht ausgeschlossen. Beim tiefen Beugen stand einmal für etwa 4 s `anwesend: nein`; ab 10 s zählte das als Abwesenheit.

Abwesenheit (#8), am 05.12.2026 am Pi geprüft, Ergebnis ohne mitgeschriebene Konsolenausgabe: Weggehen zählte nach 10 s als Abwesenheit und wurde ab Beginn abgezogen, die Rückkehr machte die Companion-Augen wieder ruhig, tiefes Beugen löste keine Abwesenheit aus.

## Gesten

Einmalig das Hand-Modell laden (etwa 7,8 MB). Ohne das Modell läuft Clio wie bisher, nur ohne Gesten.

```bash
curl -L --fail -o models/hand_landmarker.task https://storage.googleapis.com/mediapipe-models/hand_landmarker/hand_landmarker/float16/latest/hand_landmarker.task
```

Am Platz prüfen:

```bash
.venv/bin/python -m clio.hands
```

Etwa jede Sekunde erscheinen Bilder mit Herz und mit Daumen hoch, Bildrate, Rechenzeit, Zahl der Hände und bei zwei Händen die Maße des Herzens. Die Schwellen stehen in `clio/heart_gesture.py` und `clio/thumbs_up.py`.

Im Betrieb (`python -m clio`) werden die Companion-Augen zu Herzen, wenn das Herz etwa 1 s gehalten wird. Ein etwa 1 s gehaltener Daumen hoch stellt das Meckern ab (böse Augen, Ansage, rotes Licht). Gesucht wird auf jedem 3. Bild (`--hand-every` ändert das), und nur, wenn die Pose beide Handgelenke sieht; solange Clio meckert, reicht eines.

Noch nicht am Pi geprüft:

- Erkennung aus dem Lernabstand mit der OAK-D
- Bildrate zusammen mit Pose, Gesicht und Handysuche
- ob die Pose die Handgelenke beim Herz zuverlässig sieht
- Fehlauslösungen über längeres Arbeiten
- Daumen hoch: Fehlauslösungen, solange Clio meckert

Der Daumen hoch selbst hat am Pi funktioniert (06.12.2026).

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

## Lidschluss

Das Gesichtsmodell liefert je Auge einen Lidschlusswert (0 offen bis 1 zu) und die Neigung des Kopfes. Es zählt der Wert des offeneren Auges, beides als Median der letzten 0,5 s (`clio/eyes.py`):

- **Augen geschlossen:** Lidschluss mindestens 0,5.
- **Kopf aufrecht:** höchstens 15 Grad gesenkt, gemessen gegen die Kamera, nicht gegen die Arbeitsrichtung. Steht die Kamera deutlich höher oder tiefer als das Gesicht, verschiebt sich diese Grenze.

Am Pi geprüft am 05.12.2026 (ein Lauf, 65 s, eine Person, 15 Bilder/s):

- Augen offen: Lidschluss 0,00 bis 0,28. Augen zu: 0,65 bis 0,79, bei `gesenkt` -11 bis -7 Grad.
- Deutlich gesenkter Kopf: `gesenkt` +24 bis +34 Grad, Lidschluss 0,15 bis 0,28, keine Ablenkung.
- Beim normalen Sitzen lag `gesenkt` zeitweise bei +7 bis +12 Grad, also nah an der Grenze.
- In diesem Lauf waren die Augen nur etwa 7 s als geschlossen erkannt. In einem weiteren Test wurden die Companion-Augen durch geschlossene Augen rot (am Aufbau gesehen, ohne Messwerte).
- **Nicht geprüft:** Brille.

Zum Nachprüfen mit `python -m clio` am echten Sitzabstand:

1. Normal arbeiten und blinzeln: Lidschluss meist deutlich unter 0,5, keine Ablenkung.
2. Aufrecht sitzen, Augen 15 s schließen: nach 10 s `Anlass: Augen geschlossen`.
3. Mit gesenktem Kopf lesen und schreiben: `gesenkt` deutlich über 15 Grad (positiv heißt nach unten), keine Ablenkung.
4. Dasselbe mit Brille, falls getragen.

Die Rechenzeit mit Blendshapes ist ebenfalls ungemessen.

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

Eine RGB-LED mit gemeinsamer Masse: Rot an GPIO 17, Grün an GPIO 27, Blau an GPIO 5. Clio nutzt nur Rot (`clio/red_light.py`); es leuchtet ab 40 s einer Unterbrechung (Eskalationsstufe 3, mit `--demo` ab 20 s) und geht bei der Rückkehr aus. Am Pi geprüft am 05.12.2026, ohne mitgeschriebene Messwerte.

Hält ein anderes Programm den Pin, meldet Clio `Kein rotes Licht` und läuft ohne weiter. Auf unserem Pi tut das ein laufendes `~/oak/led_on.py` (Testskript, nicht Teil des Repos); vor dem Beenden im Team absprechen:

```bash
pkill -f led_on.py
```

## Ansage über Bluetooth

Ab 20 s einer Unterbrechung (Eskalationsstufe 2, mit `--demo` ab 10 s) spielt das Dashboard eine der beiden vorab mit ElevenLabs erzeugten Ansagen aus `public/audio/`, ohne Internet. Abgespielt wird mit `aplay` in einem eigenen Prozess, die Erkennung wartet nicht darauf. Auf unserem Pi laufen PipeWire und WirePlumber; Ton über den Bose SoundLink Mini II wurde am 05.12.2026 geprüft, ohne mitgeschriebene Messwerte.

Einmal pro Pi: Pakete installieren (`pipewire-alsa` leitet `aplay` an PipeWire weiter) und WirePlumber Bluetooth auch ohne lokale Anmeldung erlauben.

```bash
sudo apt install pipewire pipewire-pulse wireplumber libspa-0.2-bluetooth pipewire-alsa
mkdir -p ~/.config/wireplumber/wireplumber.conf.d
printf 'wireplumber.profiles = {\n  main = {\n    monitor.bluez.seat-monitoring = disabled\n  }\n}\n' > ~/.config/wireplumber/wireplumber.conf.d/50-bluetooth-headless.conf
systemctl --user restart pipewire pipewire-pulse wireplumber
```

Lautsprecher koppeln (einmal je Lautsprecher, bei uns ein Bose SoundLink Mini II): Vom Handy trennen, in den Kopplungsmodus versetzen, dann `bluetoothctl` starten und dort nacheinander eingeben. `XX:XX:XX:XX:XX:XX` ist die Adresse, die beim Suchen neben dem Namen erscheint.

```text
scan on
pair XX:XX:XX:XX:XX:XX
trust XX:XX:XX:XX:XX:XX
connect XX:XX:XX:XX:XX:XX
scan off
quit
```

Nach einem Neustart oder Ausschalten genügt meist `bluetoothctl connect XX:XX:XX:XX:XX:XX`. Probe ohne Kamera, im Verzeichnis des Repos:

```bash
aplay -D default public/audio/refocus.wav
```

`wpctl status` zeigt unter *Sinks*, wohin der Ton geht; ohne verbundenen Lautsprecher steht dort nur `Dummy Output`. Die Box am besten am Strom lassen, damit sie sich nicht abschaltet.

## Fragen mit „Hey Clio“

Clio hört über das Mikrofon der Bose dauerhaft zu und erkennt „Hey Clio“ auf dem Pi. Braucht die [Ansage über Bluetooth](#ansage-über-bluetooth), im Verzeichnis des Repos:

```bash
.venv/bin/pip install -r requirements-voice.txt
mkdir -p models && cd models
curl -LO https://alphacephei.com/vosk/models/vosk-model-small-en-us-0.15.zip
python3 -m zipfile -e vosk-model-small-en-us-0.15.zip .
rm vosk-model-small-en-us-0.15.zip
```

Modell und Pakete liegen auf unserem Pi schon (05.12.2026). Damit hört `scripts/clio.sh start` zu und meldet `Clio hört auf „Hey Clio“.`; `CLIO_WAKE_WORD=0` davor schaltet es ab. Ohne API-Key passiert nach dem Weckwort nichts, außer dass `scripts/clio.sh logs` `Clio heard “Hey Clio”.` zeigt.

Für Antworten die ID eines ElevenAgents-Agenten und einen API-Key mit ElevenAgents-Zugriff hinterlegen. Der Agent braucht signierte URLs, kein erstes gesprochenes Wort, PCM mit 24 kHz für Ein- und Ausgabe sowie die Ereignisse `audio`, `user_transcript`, `agent_response` und `agent_response_complete`. Der Key gehört nicht ins Repo.

Damit der Agent die gespeicherte Persona übernimmt, im Systemprompt `{{clio_persona}}` als Stilvorgabe für Wortwahl und Sprechweise verwenden. Für die Variable `clio_persona` den Standardwert `Default desk cat` hinterlegen. Clio sendet die aktuelle Persona zu Beginn jeder Sprachanfrage.

```bash
mkdir -p ~/.config/clio
printf '%s\n' 'agent_DEINE_ID' > ~/.config/clio/elevenlabs-agent-id
(umask 077; read -rsp 'ElevenLabs API key: ' key; printf '%s\n' "$key" > ~/.config/clio/elevenlabs-key)
```

Danach Clio neu starten. Alle im Team nutzen denselben Benutzer, also auch denselben Key.

Solange das Mikrofon offen ist, läuft die Bose im Telefonmodus (mSBC, mono). Ohne Echofilter schließt Clio das Mikrofon vor der Antwort und wartet 2,5 s. Am 05.12.2026 war die Box 2 s nach dem Schließen wieder im normalen Wiedergabemodus, und nach dem Öffnen kam nach 0,85 s Signal.

Hörtest am selben Tag mit `experiments/wake_word_test.py`: 8 von 10 „Hey Clio“ erkannt, keine Fehlauslösung in 60 s Reden. Ein früherer Lauf mit deutlich leiserem Ton erkannte 0 von 10, die Ursache ist offen. Im laufenden Clio wurde „Hey Clio“ am 05.12.2026 am Pi erkannt, ohne mitgeschriebene Messwerte.

### Sprachantworten unterbrechen

Mit dem PipeWire-Echofilter bleibt das Mikrofon während der Antwort im Freisprechprofil offen. „Stop talking“, „Be quiet“ oder „Hör auf zu reden“ beenden die Antwort lokal. Für deutsche Befehle das [kleine deutsche Vosk-Modell](https://alphacephei.com/vosk/models) unter `models/vosk-model-small-de-0.15` entpacken.

Die echten PipeWire-Knotennamen mit `pw-dump` prüfen, während das Bluetooth-Mikrofon offen ist. In einer eigenen Benutzer-Unit den folgenden Prozess laufen lassen und die beiden Platzhalter durch die Knotennamen ersetzen.

```bash
pw-cli -m load-module libpipewire-module-echo-cancel '{
  audio.rate = 48000 audio.channels = 1 audio.position = [ MONO ]
  capture.props = { target.object = "MIC_NODE" node.passive = true }
  source.props = { node.name = clio_echo_source priority.session = 0 }
  sink.props = { node.name = clio_echo_sink priority.session = 0 }
  playback.props = { target.object = "SPEAKER_NODE" node.passive = true }
}'
```

`scripts/clio.sh start` erkennt beide virtuellen Geräte. Mit `CLIO_VOICE_DUPLEX=0` bleibt die bisherige Bluetooth-Umschaltung aktiv.

## RoArm-Fahne

Die Fahne ist ein sichtbarer Hinweis zum Weiterarbeiten. Die Halterung dreht sich um die Y-Achse. Ein zweiter Motor hebt und senkt die Fahne am Ende der Halterung. Vor dem Start die Halterung von Hand ausrichten. Clio steuert die Hubbewegung über zwei feste Positionen. Die Gesichtserkennung liefert die Position für die Augenanimation auf den Displays.

Vor dem Start den USB-Port und die beiden absoluten Winkel des Hubmotors am Aufbau ermitteln. Die Winkel liegen zwischen 0° und 180°, der Hub beträgt höchstens 60°. Beim Öffnen des USB-Ports kann die Firmware den Aufbau in seine Startposition bewegen. [Waveshare-Gelenkbefehle](https://www.waveshare.com/wiki/RoArm-M2-S_Robotic_Arm_Control)

In der Pi-Python-Umgebung `python -m pip install -r requirements-roarm.txt` ausführen. Beim Start den ermittelten Port und die zwei Winkel in Grad übergeben.

```bash
scripts/clio.sh start --roarm-flag-port "$ROARM_USB_PORT" \
  --roarm-flag-rest-deg "$ROARM_FLAG_REST_DEG" --roarm-flag-up-deg "$ROARM_FLAG_UP_DEG"
```

In einem laufenden Fokusblock fährt die Fahne beim Wechsel in eine rote Phase einmal hoch. Sie sinkt wieder, wenn Clio sich beruhigt, ein Daumen hoch die Phase beendet oder der Fokusblock endet. Bei deaktiviertem Clio oder bei unterbrochener Dashboard-Verbindung hält der RoArm die letzte Zielposition. Beim Stoppen schließt der Companion den Port in der aktuellen Position. Nach einem USB-Schreibfehler bleibt die Fahnensteuerung bis zum nächsten Start aus.

## Wenn es nicht geht

- **„Hey Clio“ erscheint nicht im Log:** Ist die Bose [verbunden](#ansage-über-bluetooth), Clio im Dashboard aktiv und *Silent mode* aus? Nur dann ist das Mikrofon offen.

- **Die Kamera lässt sich nicht öffnen:** Es kann nur ein Programm gleichzeitig sie verwenden. Prüfen mit `ps aux | grep python` und mit den anderen absprechen. Läuft auf unserem Pi der Dienst `oak-live` (Live-Ansicht, nicht Teil des Repos), belegt er die Kamera: `systemctl --user stop oak-live`, hinterher `systemctl --user start oak-live`.
- **`USB: HIGH` statt `USB: SUPER`:** Die Kamera läuft nur mit USB 2. Kabel und Port prüfen.
