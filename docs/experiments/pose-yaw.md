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

Messung starten (knapp 2 Minuten; den Anweisungen im Fenster folgen, ein Ton
kündigt jede neue an, `q` bricht ab und behält das bisher Gemessene):

```powershell
.venv\Scripts\python experiments/pose_yaw/record.py
```

Das Ergebnis landet als CSV unter `experiments/pose_yaw/recordings/` (nur Zahlen,
keine Bilder, nicht eingecheckt) und wird direkt ausgewertet. Erneut auswerten:
`.venv\Scripts\python experiments/pose_yaw/analyze.py <datei.csv>`.

Tests: `.venv\Scripts\python -m unittest discover experiments/pose_yaw`

## Rechenweg

Winkel der Ohrachse (rechtes zu linkem Ohr) in der X/Z-Ebene, abzüglich des
Mittels im Abschnitt `neutral` (steht hier für die Arbeitsrichtung). Drehung zur eigenen linken Seite ist positiv. Die
Höhe (Y) geht nicht ein. Ausgewertet werden getrennt die World-Landmarks (Meter)
und die Bild-Landmarks.

## Ablesen

Jede Wiederholung hat eine eigene Zeile (`left1`, `left2`, ...); `back1` bis
`back5` zeigen, ob der Winkel nach einer Bewegung wieder auf null geht. Die
Grenzen sind vor der Messung festgelegte Vorschläge:

| Kriterium | Ohrpunkte reichen, wenn |
| --- | --- |
| Deutlicher Ausschlag links und rechts | `Mittel` von `left*` mindestens +20 Grad, von `right*` höchstens -20 Grad |
| Ruhig beim Senken | `Mittel` von `down*` zwischen -10 und +10 Grad, `Min`/`Max` nicht über 20 Grad |
| Rauschen bei ruhigem Kopf | `Streuung` von `still` höchstens 3 Grad |

Die Rauschschätzung stammt aus einem einzigen frontalen Abschnitt von 10 s, nach
MediaPipes Glättung im Video-Modus und einschließlich langsamer Kopfbewegungen.
`ohne` zählt Bilder ohne erkannte Pose. `Ohr-Sicht` ist die mittlere
`visibility` des schlechter sichtbaren Ohrs; bei niedrigen Werten sind dessen
Koordinaten nur geschätzt.

## Ergebnis

Noch nicht gemessen.

## Entscheidung

Offen: Ohrpunkte nutzen oder auf die Kopflage aus dem Gesichtsmodell wechseln.
