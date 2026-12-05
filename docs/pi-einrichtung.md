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
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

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

Etwa jede Sekunde erscheint eine Zeile wie `Gesicht: ja    (15/15 Bildern, 15.0 Bilder/s)`. `Strg+C` beendet, mit `--seconds 30` endet das Programm von selbst. Es speichert und überträgt keine Bilder.

## 5. Pose-Punkte

Einmalig das Pose-Modell laden (etwa 5,8 MB):

```bash
curl -L --fail -o models/pose_landmarker_lite.task https://storage.googleapis.com/mediapipe-models/pose_landmarker/pose_landmarker_lite/float16/latest/pose_landmarker_lite.task
```

Starten:

```bash
.venv/bin/python -m clio.pose
```

Etwa jede Sekunde erscheinen Bildrate, Rechenzeit der Erkennung sowie Nase, Ohren und Schultern. Beim Beenden folgt die mittlere Bildrate. Die Kamera liefert höchstens 15 Bilder pro Sekunde.

Gemessen am 05.12.2026 auf dem Pi (45 s, eine Person, nur Pose, Kamera an USB 2): im Mittel 14,9 Bilder/s, Erkennung meist 27 bis 30 ms je Bild.

## Wenn es nicht geht

- **Die Kamera lässt sich nicht öffnen:** Es kann nur ein Programm gleichzeitig sie verwenden. Prüfen mit `ps aux | grep python` und mit den anderen absprechen. Läuft auf unserem Pi der Dienst `oak-live` (Live-Ansicht, nicht Teil des Repos), belegt er die Kamera: `systemctl --user stop oak-live`, hinterher `systemctl --user start oak-live`.
- **`USB: HIGH` statt `USB: SUPER`:** Die Kamera läuft nur mit USB 2. Kabel und Port prüfen.
