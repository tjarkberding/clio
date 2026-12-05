# Versuch: Herz-Geste

Frage: Wird ein mit zwei Händen gezeigtes Herz zuverlässig erkannt, wie oft löst es versehentlich aus, und was kostet die Suche an Rechenzeit?

Modell laden (etwa 7,8 MB, von Google/MediaPipe), im Wurzelverzeichnis des Repos:

    curl.exe -L --fail -o models/hand_landmarker.task https://storage.googleapis.com/mediapipe-models/hand_landmarker/hand_landmarker/float16/latest/hand_landmarker.task

Starten:

    .venv\Scripts\python experiments\gestures\heart_test.py

Regel, Schwellen, Haltezeit und der Abstand zwischen zwei Reaktionen kommen aus `clio/heart_gesture.py`; `HERZ erkannt` erscheint also höchstens einmal je Minute. Am Pi mit der OAK-D prüft `python -m clio.hands`. Die Maße der laufenden Hände werden jede Sekunde ausgegeben.

Zu prüfen:

1. 10-mal ein Herz zeigen: Wie oft erscheint `HERZ erkannt`?
2. Einige Minuten tippen, schreiben, das Gesicht abstützen, ohne Herz: Löst etwas aus?
3. Rechenzeit je Bild (am Laptop gemessen, am Pi später).
