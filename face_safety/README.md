# Gesicht-Sperrbereich

Lokale Webcam-Demo mit MediaPipe Face Landmarker. Sie zeichnet die
Gesichtslandmarks ein, markiert nur die Augen rot als Schutzbereich und zeigt
die Wangen grün als vorgesehene Helm-Abdeckung. Pro Seite fließen sechs
Keypoints entlang der äußeren Wange bis weiter nach unten ein; zusätzlich
zeichnet die Demo zwei nach innen versetzte Reihen. Sie bilden die grüne
Abdeckungsfläche. Es wird höchstens ein Gesicht verarbeitet und genau eine
Wange grün markiert: Die relative z-Tiefe der Wangen-Keypoints bestimmt die
Kameraseite, die abgewandte Wange bleibt grau. Bei gleicher Tiefe wird
Bildlinks gewählt. Für die aktive grüne Markierung gibt die Demo pro Frame
deren Mittelpunkt als maschinenlesbare Zeile, zum Beispiel
`GREEN_CENTER x=12 y=34 width=640 height=480`, im Terminal aus. Das sind
0-basierte Pixelkoordinaten relativ zum Kamerabild. Grün bezeichnet keine
Trefferzone. Die Face-Safety-Demo steuert selbst keine Geräte; die separate
RoArm-Nachführung kann diese Koordinaten verwenden, bietet aber keine
Kollisionsvermeidung.

Die Visualisierung ist keine Sicherheitsfreigabe: Gesichter können übersehen
werden, und die Wangenmarkierungen sind eine ungefähre visuelle Orientierung,
keine validierte Helm-Passform. Ein fehlender Augenmarker bedeutet
insbesondere nicht, dass ein Schuss sicher wäre. Die Demo darf nicht als
Steuerung oder Sicherheitskomponente für eine Papierkanone verwendet werden.

## Voraussetzungen und Installation

- Python 3.13 (getestet; Python 3.15 ist mit den aktuellen NumPy-Abhängigkeiten
  dieser Anwendung nicht installierbar)
- Webcam und grafische Desktop-Umgebung (OpenCV HighGUI)
- `curl` für den einmaligen Modell-Download

Im Branch-Stammverzeichnis:

```bash
python3.13 -m venv face_safety/.venv
face_safety/.venv/bin/python -m pip install --upgrade pip
face_safety/.venv/bin/python -m pip install -r face_safety/requirements.txt
mkdir -p face_safety/models
curl -L --fail --output face_safety/models/face_landmarker.task \
  https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task
```

Das PyPI-Paket `opencv-contrib-python` stellt das Python-Modul `cv2` bereit;
im Anwendungscode wird daher `import cv2` verwendet.

## Start

```bash
face_safety/.venv/bin/python -m face_safety.app
```

Mit `--model` und `--camera-index` lassen sich Modellpfad und Webcam-Index
angeben. **Q** oder **Esc** beendet die Anwendung. Kamera-Frames werden nicht
gespeichert oder übertragen.
