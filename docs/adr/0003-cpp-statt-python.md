# C++ statt Python

Wir schreiben den Companion in C++, obwohl MediaPipe für den Raspberry Pi 5 offiziell als fertiges Python-Paket unterstützt wird und die Abgabe am 06.12.2026 ansteht. Die Entscheidung hat das Team getroffen.

## Considered Options

- **Python:** fertiges Paket und fertige Kameraanbindung, geringeres Terminrisiko. Nicht gewählt.

## Consequences

- MediaPipe muss für C++ erst nutzbar gemacht werden. Die ARM64-Version von `mediapipe==1.3.0` enthält `mediapipe/tasks/c/libmediapipe.so` mit der Tasks-C-API, aber ohne Header. Der erste Prototyp verwendet diese Bibliothek und die Header aus dem passenden MediaPipe-Release; ein eigener Bazel-Build bleibt der Ausweichweg. Details und Pi-Prüfschritte stehen in [MediaPipe Face Detection auf dem Raspberry Pi](../mediapipe-pi.md).
- Die Anbindung der Pi-Kamera ist mehr Handarbeit.
