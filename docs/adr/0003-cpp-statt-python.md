---
status: superseded by ADR-0004
---

# C++ statt Python

Wir schreiben den Companion in C++, obwohl MediaPipe für den Raspberry Pi 5 offiziell als fertiges Python-Paket unterstützt wird und die Abgabe am 06.12.2026 ansteht. Die Entscheidung hat das Team getroffen.

## Considered Options

- **Python:** fertiges Paket und fertige Kameraanbindung, geringeres Terminrisiko. Nicht gewählt.

## Consequences

- MediaPipe muss für C++ erst nutzbar gemacht werden: entweder über die C-Schnittstelle mit einer fertigen Bibliothek (ob das Python-Paket sie enthält, ist ungeprüft) oder durch einen eigenen Bazel-Build.
- Die Anbindung der Pi-Kamera ist mehr Handarbeit.
