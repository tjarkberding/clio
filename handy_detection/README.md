# Handy-Erkennung

Eigenständige Webcam-Anwendung zur lokalen Handy-Erkennung. Sie nutzt die
MediaPipe Tasks API und den vortrainierten EfficientDet-Lite0-Objektdetektor
(COCO-Klasse „cell phone“). Erkannte Geräte werden samt Konfidenz im Kamerabild
markiert. Frames werden weder gespeichert noch übertragen.

## Voraussetzungen

- Python 3.10 oder neuer
- Webcam und grafische Desktop-Umgebung (OpenCV HighGUI)
- `curl` für den einmaligen Modell-Download

## Installation

Im Branch-Stammverzeichnis:

```bash
python3 -m venv handy_detection/.venv
handy_detection/.venv/bin/python -m pip install --upgrade pip
handy_detection/.venv/bin/python -m pip install -r handy_detection/requirements.txt
mkdir -p handy_detection/models
curl -L --fail --output handy_detection/models/efficientdet_lite0.tflite \
  https://storage.googleapis.com/mediapipe-models/object_detector/efficientdet_lite0/float32/1/efficientdet_lite0.tflite
```

## Start

```bash
handy_detection/.venv/bin/python -m handy_detection.app
```

Mit `--model`, `--camera-index`, `--width`, `--height`, `--processing-fps` und
`--score-threshold` lassen sich Modell, Kamera, Auflösung und Erkennung
anpassen. **Q** oder **Esc** beendet die Anwendung. Ein niedrigerer
Konfidenz-Schwellenwert kann mehr Objekte erfassen, aber auch mehr falsche
Erkennungen liefern. Kleine, verdeckte oder unscharfe Handys können übersehen
werden.

## Tests

```bash
python3 -m unittest discover -s handy_detection/tests -v
```

Die Tests benötigen weder Webcam noch Modell.
