# Clio Eye Tracking (Python-Prototyp)

Eigenständiger Webcam-Prototyp zur **Blickrichtungs-Schätzung**. Das Ergebnis
ist keine Produktivitätsmessung. Die eingeblendeten Blickstrahlen von ungefähr
10 cm sind eine **Näherung**, keine metrisch kalibrierte 3D-Messung.

Kameraframes werden lokal mit OpenCV und der MediaPipe Face Landmarker Tasks API
verarbeitet. Die App speichert oder überträgt keine Kamerabilder. Die fünf
Kalibrierungsziele liegen in den Ecken und in der Mitte der App-Vorschau. Für
jeden Punkt werden standardmäßig 20 erkannte Frames gesammelt und per Median
zu einer linearen Blickzuordnung zusammengefasst. „Blick auf dem Display“
bezieht sich auf den kalibrierten Bereich der App-Vorschau.

## Voraussetzungen

- Python **3.13** empfohlen; MediaPipe Tasks unterstützt laut offizieller
  Dokumentation Python 3.9 bis 3.14. Python 3.15 wird derzeit nicht unterstützt.
- Webcam und eine grafische Desktop-Umgebung für OpenCV HighGUI.
- `curl` für den einmaligen Modell-Download.

Die Python-Abhängigkeiten liegen ausschließlich in diesem Unterordner und
berühren weder Bazel noch die C++-Version.

## Einrichtung

Im Repository-Stammverzeichnis:

```bash
python3.13 -m venv eye_tracking_python/.venv
eye_tracking_python/.venv/bin/python -m pip install --upgrade pip
eye_tracking_python/.venv/bin/python -m pip install -r eye_tracking_python/requirements.txt
```

Windows PowerShell:

```powershell
py -3.13 -m venv eye_tracking_python\.venv
eye_tracking_python\.venv\Scripts\python -m pip install --upgrade pip
eye_tracking_python\.venv\Scripts\python -m pip install -r eye_tracking_python\requirements.txt
```

## Modell herunterladen

Das Face-Landmarker-Modell muss lokal verfügbar sein. Standardpfad vom
Repository-Stamm aus ist `eye_tracking/models/face_landmarker.task`:

```bash
mkdir -p eye_tracking/models
curl -L --fail --output eye_tracking/models/face_landmarker.task \
  https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task
```

Die Anwendung löst den Modellpfad zu einem absoluten Pfad auf und validiert die
Datei vor dem Start. Für einen anderen Speicherort kann `--model PFAD`
angegeben werden.

## Start und Bedienung

Vom Repository-Stammverzeichnis:

```bash
eye_tracking_python/.venv/bin/python -m eye_tracking_python.app
```

Drücke **C**, um die Kalibrierung zu starten. Richte den Blick auf jeden roten
Punkt, während die App im Vollbild nach einer kurzen Ruhezeit mindestens zwei
Frames sammelt. Nach den fünf Zielen zeigt die Vorschau „Blick auf dem Display“
oder „nicht auf dem Display“. **Q** oder **Esc** beendet die App.

Optionen:

```bash
eye_tracking_python/.venv/bin/python -m eye_tracking_python.app --help
```

`--camera-index` wählt die Webcam (Standard `0`), `--frames-per-target`
bestimmt die Anzahl erkannter Frames je Ziel (Standard `20`, mindestens `2`).

## Tests

```bash
eye_tracking_python/.venv/bin/python -m unittest discover \
  -s eye_tracking_python/tests -v
```

Die Tests benötigen weder Webcam noch Modell.

## Einschraenkungen

Dies ist ein einfacher Prototyp: Die Zuordnung wird nur mit fünf Zielen und
Irispositionen geschätzt. Kopfbewegung, Beleuchtung, Webcamposition, Brillen,
individuelle Anatomie und Unterschiede zwischen Vorschau und physischem Display
können die Schätzung stark beeinflussen. Die angezeigte ungefähre 10-cm-Länge
ist nicht aus Kamera- oder Tiefenkalibrierung abgeleitet. Es gibt keine
Produktivitäts-, Verhaltens- oder Arbeitszeitauswertung.
