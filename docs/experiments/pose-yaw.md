# Vorversuch: Kopfdrehwinkel aus den Pose-Ohrpunkten (#17)

Frage: Liefern die 3D-Punkte beider Ohren aus `pose_landmarker` einen brauchbaren
Kopfdrehwinkel? Der Code in `experiments/pose_yaw/` ist Wegwerfcode am Laptop und
ändert nichts an der Sprachwahl C++.

## Messen

Einmalig, im Wurzelverzeichnis des Repos (Windows, PowerShell):

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r experiments/pose_yaw/requirements.txt
New-Item -ItemType Directory -Force models
Invoke-WebRequest https://storage.googleapis.com/mediapipe-models/pose_landmarker/pose_landmarker_full/float16/latest/pose_landmarker_full.task -OutFile models/pose_landmarker_full.task
```

Messung starten (etwa 2 Minuten, den Anweisungen im Fenster folgen, `q` bricht ab):

```powershell
.venv\Scripts\python experiments/pose_yaw/record.py
```

Das Ergebnis landet als CSV unter `experiments/pose_yaw/recordings/` (nur Zahlen,
keine Bilder, nicht eingecheckt) und wird direkt ausgewertet. Erneut auswerten:
`.venv\Scripts\python experiments/pose_yaw/analyze.py <datei.csv>`.

Tests: `.venv\Scripts\python -m unittest discover experiments/pose_yaw`

## Rechenweg

Winkel der Ohrachse (rechtes zu linkem Ohr) in der X/Z-Ebene, abzüglich des
Mittels der neutralen Bilder. Drehung zur eigenen linken Seite ist positiv. Die
Höhe (Y) geht nicht ein. Ausgewertet werden getrennt die World-Landmarks (Meter)
und die Bild-Landmarks.

## Ablesen

| Kriterium | Wert in der Tabelle |
| --- | --- |
| Deutlicher Ausschlag links und rechts | `Mittel` von `left` und `right`: entgegengesetzte Vorzeichen, weit außerhalb der Streuung |
| Ruhig beim Senken | `Mittel`, `Min`, `Max` von `down` deutlich kleiner als bei `left`/`right` |
| Rauschen bei ruhigem Kopf | `Streuung` von `still` |

`ohne` zählt Bilder, in denen keine Pose erkannt wurde.

## Ergebnis

Noch nicht gemessen.

## Entscheidung

Offen: Ohrpunkte nutzen oder auf die Kopflage aus dem Gesichtsmodell wechseln.
