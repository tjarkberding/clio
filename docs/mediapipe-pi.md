# MediaPipe Face Detection auf dem Raspberry Pi

Dieses Programm ist ein erster Durchstich: `src/face_detector.cpp` liest
Kamerabilder mit OpenCV, übergibt sie lokal an MediaPipes Tasks-C-API und gibt
pro Bild die Zahl der Gesichter und deren Begrenzungsrahmen aus. Es speichert
und überträgt keine Bilder. Es ersetzt noch nicht das Erkennungsmodul aus der
Spec.

## Ergebnis der Prüfung des Python-Pakets

Die ARM64-Wheel-Datei `mediapipe==1.3.0` für `manylinux_2_28_aarch64` enthält
`mediapipe/tasks/c/libmediapipe.so`. Die Bibliothek ist AArch64 und exportiert
unter anderem `MpFaceDetectorCreate` und `MpFaceDetectorDetectForVideo`.
Die C-Header sind nicht im Wheel enthalten. Daher kann die native Bibliothek
aus dem Python-Paket verwendet werden; die Header kommen aus demselben
MediaPipe-Release. MediaPipe selbst muss dafür nicht auf dem Pi gebaut werden.

Die Prüfung auf dem Pi gehört zu den Schritten unter [Bauen](#bauen).

Die Prüfung im Entwicklungs-Checkout erfolgte durch Herunterladen und
Untersuchen des ARM64-Wheels; die Kamera und die Laufzeit auf dem Pi sind damit
noch nicht verifiziert.

## Bauen

Die Schritte gelten für Raspberry Pi OS 64-bit (AArch64) und werden der Reihe
nach in derselben Shell ausgeführt. Klone zuerst dieses Repository auf den Pi
und führe alle Befehle in seinem Wurzelverzeichnis aus.

Systempakete und MediaPipe-Header installieren:

```sh
sudo apt update
sudo apt install build-essential curl git pkg-config python3-venv libopencv-dev \
  gstreamer1.0-tools gstreamer1.0-plugins-base gstreamer1.0-libcamera
git clone --depth 1 --branch v1.3.0 \
  https://github.com/google-ai-edge/mediapipe.git "$HOME/mediapipe"
```

Die Bibliothek aus dem Python-Paket installieren und prüfen:

```sh
python3 -m venv --system-site-packages .venv
. .venv/bin/activate
python -m pip install mediapipe==1.3.0
MEDIAPIPE_C_LIB="$(python -c 'import mediapipe; from pathlib import Path; print(Path(mediapipe.__file__).parent / "tasks/c")')"
ls "$MEDIAPIPE_C_LIB/libmediapipe.so"
nm -D "$MEDIAPIPE_C_LIB/libmediapipe.so" | grep MpFaceDetectorCreate
```

Das Programm lädt `libmediapipe.so` auch beim Start aus diesem Ordner. Wird
`.venv` gelöscht oder verschoben, muss neu gebaut werden.

Lade das BlazeFace-Kurzstreckenmodell herunter und kompiliere das Programm
gegen die Bibliothek aus dem installierten Wheel:

```sh
mkdir -p models build
curl -fL \
  https://storage.googleapis.com/mediapipe-models/face_detector/blaze_face_short_range/float16/1/blaze_face_short_range.tflite \
  -o models/blaze_face_short_range.tflite
g++ -std=c++17 -O2 -I"$HOME/mediapipe" src/face_detector.cpp \
  $(pkg-config --cflags --libs opencv4) \
  -L"$MEDIAPIPE_C_LIB" -Wl,-rpath,"$MEDIAPIPE_C_LIB" -lmediapipe \
  -o build/face_detector
```

`pkg-config --exists opencv4` muss erfolgreich sein. Der Build benötigt
OpenCV mit V4L2; für die CSI-Kamera zusätzlich OpenCV mit GStreamer und das
`libcamerasrc`-Plugin (`gst-inspect-1.0 libcamerasrc` prüft es). Die Kamera
und der Bildschirmzugriff müssen im selben Benutzerkontext verfügbar sein.
`opencv_version --verbose` zeigt die aktivierten Video-I/O-Backends; nach dem
Build prüft `ldd build/face_detector`, ob Bibliotheken fehlen und ob
`libmediapipe.so` aus dem oben ermittelten Wheel-Verzeichnis geladen wird.

## Starten und Kontrollpunkt

USB-/V4L2-Kamera (Standard: Kamera 0):

```sh
./build/face_detector models/blaze_face_short_range.tflite
```

CSI-Kamera IMX219 über `libcamerasrc`:

```sh
./build/face_detector models/blaze_face_short_range.tflite \
  'libcamerasrc ! video/x-raw,width=640,height=480,framerate=30/1 ! videoconvert ! video/x-raw,format=BGR ! appsink drop=true max-buffers=1'
```

Bei erkannter Person steigt `Faces detected` über null und die Box-Koordinaten
werden angezeigt. Beenden mit Ctrl-C. Hängt die Kamera, bricht ein zweites
Ctrl-C das Programm hart ab.

Am Kontrollpunkt Samstag, 05.12., 10 Uhr wird auf dem Pi entschieden:

- **Weiter mit diesem Pfad**, wenn ARM64-Bibliothek, Build, Kamerazugriff und
  Erkennung eines Gesichts live funktionieren.
- **MediaPipe selbst bauen**, wenn das Wheel auf dem Pi fehlt oder die
  exportierte Tasks-C-API dort nicht ladbar ist.
- **Kameraanbindung separat weiter untersuchen**, wenn der C++-Detektor mit
  einer USB-/V4L2-Kamera funktioniert, aber die IMX219 nicht als Live-Quelle
  geöffnet werden kann.
