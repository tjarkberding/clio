# Clio Eye Tracking (Prototyp)

Eigenstaendiger C++-Prototyp mit Google MediaPipe Face Landmarker und einer
OpenCV-GUI. Das Fenster zeigt den Kamerafeed, ungefaehre 10-cm-Blickstrahlen und
den Status **auf dem Display / nicht auf dem Display**. Das ist eine
Blickrichtungs-Schaetzung, keine Aussage darueber, ob jemand produktiv arbeitet.

## Voraussetzungen

- Linux mit Webcam und funktionierender grafischer Sitzung
- Bazelisk (MediaPipe v1.3.0 pinnt Bazel 7.7.0)
- Python 3.9 bis 3.14 fuer MediaPipes Bazel-Abhaengigkeiten
- OpenCV-Entwicklungsdateien (`libopencv-dev` auf Debian/Ubuntu)
- MediaPipe v1.3.0-Checkout mit dessen Bazel-Abhaengigkeiten
- Das Face-Landmarker-Modell (wird nicht ins Repository eingecheckt)

OpenCV kann auf Debian/Ubuntu so installiert werden:

```sh
sudo apt-get update
sudo apt-get install libopencv-dev
```

MediaPipe wird als Bazel-Workspace verwendet, damit dessen C++-Abhaengigkeiten
und OpenCV-Targets gemaess dem offiziellen Build eingebunden werden. Im
Clio-Projektverzeichnis den Checkout daneben anlegen und den Prototyp verlinken:
Die App selbst ist C++; Bazel verwendet Python hier nur fuer MediaPipes
Abhaengigkeits- und Toolchain-Konfiguration. Der folgende Aufruf pinnt diese
Konfiguration auf Python 3.10, damit eine neuere System-Python-Version nicht
automatisch ausgewaehlt wird.

```sh
git clone --branch v1.3.0 --depth 1 \
  https://github.com/google-ai-edge/mediapipe.git ../mediapipe-v1.3.0
ln -sfnT "$(realpath eye_tracking)" ../mediapipe-v1.3.0/eye_tracking
cd ../mediapipe-v1.3.0
patch -p1 < eye_tracking/mediapipe_rules_java_override.patch
mkdir -p eye_tracking/models
curl -L \
  https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/latest/face_landmarker.task \
  -o eye_tracking/models/face_landmarker.task
bazel run --repo_env=HERMETIC_PYTHON_VERSION=3.10 \
  -c opt --define MEDIAPIPE_DISABLE_GPU=1 \
  //eye_tracking:eye_tracking -- \
  --model="$(realpath eye_tracking/models/face_landmarker.task)"
```

Der Patch ergaenzt den fehlenden `rules_java//tools/jdk`-Alias in MediaPipes
Bazel-7-Bzlmod-Konfiguration. Er ist fuer den Bazel-7.7.0-Build erforderlich.
Bei erfolgreichem Start bleibt der Prozess aktiv und das Kamerafenster oeffnet
sich; weitere Konsolenausgaben gibt es waehrend des normalen Betriebs nicht.

`eye_tracking` im Symlink-Befehl ist der Pfad zum Ordner aus diesem Repository.
Die Kamera-ID ist optional:

```sh
bazel run --repo_env=HERMETIC_PYTHON_VERSION=3.10 \
  -c opt --define MEDIAPIPE_DISABLE_GPU=1 \
  //eye_tracking:eye_tracking -- \
  --model="$(realpath eye_tracking/models/face_landmarker.task)" --camera=1
```

## Bedienung

- **Augen kalibrieren** anklicken oder `C` druecken.
- Nacheinander auf jeden gruenen Marker (vier Ecken und Mitte) im Kamerafenster
  schauen und `Leertaste` druecken. Die Erfassung mittelt 20 Frames je Punkt.
- `R` setzt die Kalibrierung zurueck; `Q` oder `Esc` beendet das Programm.

Die Kalibrierung ordnet die gemessene Irisposition den fuenf Bildschirmzielen
zu. Die 10-cm-Strahlen werden mit einer angenommenen Augenentfernung und einem
horizontalen Kamerasichtfeld projiziert; ohne kalibrierte Kameraintrinsik und
individuelle Augen-/Displaygeometrie sind sie nur eine Visualisierung, keine
praezise Tiefenmessung. Die Klassifikation **auf dem Display** ist ebenfalls
ein einfacher Prototyp und muss in typischen Beleuchtungs- und Sitzbedingungen
getestet werden. Kameraaufnahmen werden lokal verarbeitet und weder gespeichert
noch an einen Server uebertragen.
