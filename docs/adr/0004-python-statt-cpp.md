# Python statt C++

Wir schreiben den Companion in Python. Das Team hat ADR 0003 (C++) damit revidiert. MediaPipe gibt es als fertiges Paket für den Raspberry Pi 5, und für die Kamera gibt es eine fertige Python-Anbindung; bei der Abgabe am 06.12.2026 senkt das das Terminrisiko.

## Considered Options

- **C++:** MediaPipe und Kamera hätten erst nutzbar gemacht werden müssen. Verworfen.

## Consequences

- MediaPipe kommt per `pip` (`mediapipe==1.3.0`, wie im Pose-Vorversuch), ein eigener Build entfällt.
- Die Kamera wird mit `depthai` angebunden (ADR 0005). Die ursprünglich vorgesehene Anbindung mit Picamera2 entfällt.
- Ungeprüft ist, ob `mediapipe` und `depthai` auf dem Pi in derselben Umgebung zusammen laufen (Python-Version, NumPy-Version).
- Die Bildrate mit Pose, Gesicht und Objekterkennung gleichzeitig ist ungemessen.
- Die C++-Entwürfe für Gesichtserkennung und Lernlogik werden nicht übernommen.
