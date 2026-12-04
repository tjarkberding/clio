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

Gemessen am 04.12.2026: eine Person, eingebaute Laptop-Kamera, Modell
`pose_landmarker_full`, etwa 15 bis 19 Bilder pro Sekunde. World-Landmarks,
vollständiger Lauf, Winkel in Grad:

| Abschnitt | Mittel | Streuung | Min | Max |
| --- | --- | --- | --- | --- |
| `still` | +0,5 | 0,8 | -1,4 | +2,7 |
| `left1` | +30,3 | 2,1 | +25,8 | +34,9 |
| `right1` | -30,8 | 2,0 | -35,6 | -26,3 |
| `left2` | +13,1 | 6,0 | +5,1 | +33,9 |
| `right2` | -25,3 | 18,7 | -63,5 | -1,1 |
| `down1` | +0,9 | 1,8 | -2,7 | +5,7 |
| `down2` | +2,0 | 1,6 | -2,8 | +7,1 |
| `back1` bis `back5` | -5,0 bis +1,2 | 0,7 bis 3,0 | -17,1 | +3,1 |

In allen Abschnitten wurde in jedem Bild eine Pose erkannt, die Ohr-Sicht lag bei
1,00.

- **Ausschlag links und rechts:** überwiegend erfüllt. `left1`, `right1` und
  `right2` liegen über 20 Grad, `left2` mit 13 Grad darunter. In `left2` fällt der
  Winkel von 33 auf etwa 10 Grad ab, in `right2` beginnt die Drehung spät, geht
  bis -63 und endet bei etwa -15 Grad. Ob sich der Kopf so bewegt hat oder die
  Schätzung gedriftet ist, lässt sich ohne Bilder nicht unterscheiden.
- **Ruhig beim Senken:** erfüllt, nie mehr als 7,1 Grad Abweichung.
- **Rauschen bei ruhigem Kopf:** 0,8 Grad Standardabweichung.

Die Bild-Landmarks schlagen stärker aus (+64 / -58 im ersten Durchgang), rauschen
aber schon beim Stillhalten mit 5,1 Grad und weichen beim Senken bis 29 Grad ab.

Ein früherer, nach sechs Abschnitten abgebrochener Lauf fiel deutlich schlechter
aus (World-Landmarks: `left1` +4, `right1` -8, `still` Streuung 3,3). Die Ursache
ist nicht geklärt.

## Entscheidung

**Ohrpunkte nutzen, und zwar die World-Landmarks.** Ein Wechsel auf die Kopflage
aus dem Gesichtsmodell ist vorerst nicht nötig.

Für den Einbau:

- Winkel relativ zur Arbeitsrichtung rechnen.
- Als Startwert für „weggedreht“ eignen sich etwa 20 Grad; am Aufbau nachstellen.

Auf dem Pi noch zu prüfen: Weitwinkelkamera (Kopf kleiner im Bild), Standort
seitlich vom Gesicht, andere Personen und die Bildrate. Zeigt sich dort das
Verhalten des abgebrochenen Laufs, ist die Kopflage aus dem Gesichtsmodell der
Ausweichweg.
