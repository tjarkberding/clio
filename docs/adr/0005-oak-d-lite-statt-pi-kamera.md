# OAK-D Lite statt Pi-Kamera

Als Kamera nutzen wir die Luxonis OAK-D-LITE-AF statt der Joy-it-Weitwinkelkamera (IMX219). Sie hängt per USB am Pi und wird mit dem Paket `depthai` angesprochen. Wir verwenden sie nur als Farbkamera: Die Erkennung läuft weiter mit MediaPipe auf dem Pi (ADR 0002, ADR 0004).

## Consequences

- Picamera2 und damit `--system-site-packages` entfallen. `depthai` kommt per `pip`, für Python 3.13 auf ARM64 gibt es ein fertiges Paket.
- Linux braucht eine udev-Regel für die Kamera.
- Die Kamera braucht USB 3 und mehr Strom als ein Kameramodul. Ob die Versorgung über den Pi reicht oder ein Y-Adapter beziehungsweise aktiver Hub nötig ist, ist ungeprüft.
- Der horizontale Bildwinkel sinkt auf 69° (vertikal 54°). Das Gesicht wird größer abgebildet, ein Handy auf dem Tisch kann aber außerhalb des Bildes liegen.
- Die Kamera läuft auch am Laptop, die Erkennung lässt sich also ohne Pi entwickeln.
- Neuronale Netze auf der Kamera und die Tiefenmessung nutzen wir vorerst nicht. Reicht die Bildrate nicht, ist die Handy-Erkennung auf der Kamera eine Möglichkeit; ADR 0002 müsste dann angepasst werden.

## Nachtrag

`--system-site-packages` wird seit den Displays (#6) doch gebraucht, für die Systempakete `python3-rpi-lgpio` und `python3-spidev`; siehe `docs/pi-einrichtung.md`. Für die Kamera bleibt es entbehrlich.
