# Clio Eye Tracking (Python-Prototyp)

Eigenständiger Webcam-Prototyp zur **Blickrichtungs-Schätzung**. Das Ergebnis
ist keine Produktivitätsmessung. Die eingeblendeten Blickstrahlen von ungefähr
10 cm sind eine **Näherung**, keine metrisch kalibrierte 3D-Messung.

Kameraframes werden lokal mit OpenCV und der MediaPipe Face Landmarker Tasks API
verarbeitet; L2CS-Net schätzt die Blickwinkel aus dem erkannten Gesichtsausschnitt.
Die App speichert oder überträgt keine Kamerabilder. Die fünf
Kalibrierungsziele liegen in den Ecken und in der Mitte der App-Vorschau. Für
jeden Punkt werden standardmäßig acht neue L2CS-Vorhersagen gesammelt und per
Median zu einer linearen Zuordnung auf die Vorschau zusammengefasst.
„Blick auf dem Display“ bezieht sich auf diesen kalibrierten Bereich.

## Voraussetzungen

- Python **3.13** empfohlen. Die MediaPipe Tasks API unterstützt Python 3.9 bis
  3.14; die hier gepinnten CPU-PyTorch-Räder für L2CS benötigen Python 3.10 bis
  3.14. Python 3.15 wird derzeit nicht unterstützt.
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
eye_tracking_python/.venv/bin/python -m pip install -r eye_tracking_python/requirements-l2cs.txt
```

Windows PowerShell:

```powershell
py -3.13 -m venv eye_tracking_python\.venv
eye_tracking_python\.venv\Scripts\python -m pip install --upgrade pip
eye_tracking_python\.venv\Scripts\python -m pip install -r eye_tracking_python\requirements.txt
eye_tracking_python\.venv\Scripts\python -m pip install -r eye_tracking_python\requirements-l2cs.txt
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
Datei vor dem Start. Für einen anderen Speicherort ändere
`models.face_landmarker` in `eye_tracking_python/config.toml`.

## L2CS-Modell

Die Konfiguration verwendet standardmäßig `eye_tracking/models/l2cs.onnx`.
Die dazugehörige [config.json](../eye_tracking/models/config.json) muss daneben
liegen; die App übernimmt daraus Eingabegröße und Vorverarbeitung. Alternativ
kann in `models.l2cs_model` der Pfad zur
[Safetensors-Datei](../eye_tracking/models/l2cs_gaze360_resnet50.safetensors)
eingetragen werden, zum Beispiel:

```toml
l2cs_model = "../eye_tracking/models/l2cs_gaze360_resnet50.safetensors"
```

Die Dateiendung wählt automatisch ONNX Runtime oder den Safetensors-/PyTorch-
Lader. Für die Safetensors-Datei muss `models.l2cs_arch = "ResNet50"` gesetzt
sein.

L2CS-Net läuft lokal auf der CPU. Die Anwendung verwendet MediaPipe für Gesicht
und Iris, schneidet daraus das Gesicht aus und überspringt damit den
zusätzlichen RetinaFace-Detektor aus der L2CS-Standardpipeline. Die lokale
`config.toml` steuert die Last:

- `camera.processing_fps`: maximale Rate für Kamera- und MediaPipe-Verarbeitung.
- `inference.l2cs_fps`: selteneres L2CS-Intervall; Startwert `5`.
- `inference.inference_threads`: CPU-Threads für PyTorch beziehungsweise
  ONNX Runtime; Startwert `2`, auf dem Pi gegen die MediaPipe-Last abwägen.
- `inference.l2cs_input_size`: Eingabegröße für Safetensors; `224` ist der
  übliche L2CS-Eingang. Beim ONNX-Modell kommt die feste Größe aus der
  Begleitdatei und kann hier nicht geändert werden.
- Kameraauflösung, `frames_per_target`, Pfeillänge und Totzone lassen sich
  ebenfalls in der TOML-Datei ändern.

Die Winkel werden erst durch die Fünf-Punkt-Kalibrierung dem Vorschaufenster
zugeordnet; die Displayzuordnung hängt daher nicht von der Einheit der
Modellausgabe ab. Gaze360-trainierte Gewichte unterliegen eigenen
Nutzungsbedingungen, die kommerzielle Nutzung ausschließen können. Prüfe die
Lizenz des konkreten Modells vor einer Weitergabe oder produktiven Nutzung.

Die Pfeile zeigen die kalibrierte 2D-Richtung relativ zur Displaymitte. Ihre
Länge von ungefähr 10 cm bleibt eine visuelle Näherung, keine geometrische
3D-Messung.

## Start und Bedienung

Vom Repository-Stammverzeichnis:

```bash
eye_tracking_python/.venv/bin/python -m eye_tracking_python.app
```

Drücke **C**, um die Kalibrierung zu starten. Richte den Blick auf jeden roten
Punkt, während die App im Vollbild nach einer kurzen Ruhezeit standardmäßig
acht neue L2CS-Vorhersagen sammelt. Nach den fünf Zielen zeigt die Vorschau
„Blick auf dem Display“
oder „nicht auf dem Display“. **Q** oder **Esc** beendet die App.

Optionen:

```bash
eye_tracking_python/.venv/bin/python -m eye_tracking_python.app --help
```

Mit `--config PFAD` kann eine andere TOML-Datei angegeben werden; siehe
`eye_tracking_python/config.toml` für alle Optionen.

## Tests

```bash
eye_tracking_python/.venv/bin/python -m unittest discover \
  -s eye_tracking_python/tests -v
```

Die Tests benötigen weder Webcam noch Modell.

## Einschränkungen

Dies ist ein einfacher Prototyp: Die L2CS-Blickwinkel werden nur anhand von
fünf Zielen auf den Vorschau-Bereich abgebildet. Kopfbewegung, Beleuchtung,
Webcamposition, Brillen, individuelle Anatomie und Unterschiede zwischen
Vorschau und physischem Display können die Schätzung stark beeinflussen. Die
angezeigte ungefähre 10-cm-Länge ist nicht aus Kamera- oder Tiefenkalibrierung
abgeleitet. Es gibt keine Produktivitäts-, Verhaltens- oder Arbeitszeitauswertung.
