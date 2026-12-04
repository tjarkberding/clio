# Kopfdrehung aus Pose-Ohrpunkten: Laptop-Vorversuch

`experiments/pose_yaw.py` wertet eine CSV mit 3D-Ohrpunkten aus. Exportiere pro Bild
die linke und rechte Ohrposition aus **demselben** `pose_landmarker`-Koordinatensatz
(entweder Bild- oder World-Landmarks), und ergänze die Spalten
`condition,left_x,left_z,right_x,right_z`. `condition` ist `neutral`, `left`,
`right` oder `down`; `timestamp_ms` ist optional. Nicht beurteilbare Bilder vor
dem Export weglassen.

```sh
python3 experiments/pose_yaw.py recording.csv
```

Der Winkel ist die signierte Änderung des Ohr-Achsenwinkels in der X/Z-Ebene
gegenüber dem Mittel der neutralen Samples. Y wird absichtlich nicht verwendet,
damit eine reine Bewegung nach unten den Messwert nicht direkt verändert. Das
Skript gibt Winkel je Sample und pro Bedingung Anzahl, Mittelwert, Spannweite und
Stichproben-Standardabweichung aus. Die Standardabweichung der `neutral`-Samples
ist die Schätzung des ruhigen Kopfes. `left` und `right` sollten deutlich
entgegengesetzte Mittelwerte ergeben; `down` sollte nahe null bleiben.

## Aufnahmeprotokoll und Entscheidung

Bei gleicher Kameraposition und Beleuchtung jeweils frontal stillhalten, den Kopf
mehrmals nach links/rechts drehen, wieder frontal stillhalten und anschließend
mehrmals senken/heben. Pro Abschnitt einige Sekunden Samples erfassen; Bewegungen
und Haltephasen getrennt labeln. Für eine belastbare Rauschschätzung mehrere
ruhige Abschnitte verwenden und die Winkel-Ausgabe beurteilen.

In dieser Arbeitsumgebung liegen weder Webcam-Aufnahmen noch echte
`pose_landmarker`-Punkte vor. Die Tests bestätigen daher nur das Verhalten der
Geometrie mit synthetischen Koordinaten; sie sind keine Messung der realen
Landmark-Genauigkeit oder des Kamerarauschens. **Vorläufige Entscheidung: für
den Durchstich die Kopflage aus dem Gesichtsmodell verwenden und Ohrpunkte nicht
als produktive Kopfdrehung integrieren.** Die Ohr-Achse ist unabhängig von Y in
der idealen Geometrie, aber Qualität und Ruhe der geschätzten Z-Koordinaten
wurden hier nicht empirisch nachgewiesen. Nur falls eine echte Aufnahme die
genannten Links/Rechts-, Senk- und Ruheprüfungen besteht, sollte die Entscheidung
zugunsten der Ohrpunkte geändert werden.
