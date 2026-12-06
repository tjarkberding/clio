# Clio starten

So startest du den Companion samt Dashboard auf dem Pi. Alle Befehle laufen in PowerShell am Laptop. Einrichtung und Zugang stehen in [pi-einrichtung.md](pi-einrichtung.md) und [pi-zugang.md](pi-zugang.md).

`-i $env:USERPROFILE\.ssh\clio_pi -o IdentitiesOnly=yes` wählt Tjarks Schlüssel für den Pi. Wer einen eigenen Standardschlüssel hinterlegt hat, lässt den Teil weg.

## Vorher

- Pi am Strom, mit Internet; Kamera an einem blauen USB-Port, Displays angeschlossen.
- Tailscale läuft auf dem Laptop. Ohne Tailscale: [LAN-Kabel](pi-zugang.md#ohne-tailscale-lan-kabel), dann `clio@clio.local` statt der Adresse.
- Im Team absprechen: Die Kamera kann nur ein Programm gleichzeitig verwenden.
- Bluetooth-Lautsprecher einschalten, am Strom lassen und [verbinden](pi-einrichtung.md#ansage-über-bluetooth).
- Für [Fragen mit „Hey Clio“](pi-einrichtung.md#fragen-mit-hey-clio) einmal Vosk, das Modell und den ElevenLabs-Agenten einrichten. Clio hört dann auch ohne laufenden Timer auf das Weckwort. Dem Team sagen, dass ein Mikrofon läuft.

## 1. Starten

Für die Vorführung mit kurzen Zeiten:

```powershell
ssh -i $env:USERPROFILE\.ssh\clio_pi -o IdentitiesOnly=yes clio@100.118.14.120 "~/clio/scripts/clio.sh start --demo"
```

Zum Lernen mit normalen Zeiten dasselbe ohne `--demo`.

Erwartet: `Clio läuft aus /home/clio/clio, Dashboard auf Port 8080.` Mit [eingerichtetem Weckwort](pi-einrichtung.md#fragen-mit-hey-clio) folgt `Clio hört auf „Hey Clio“.`, sonst `Ohne Weckwort.` Die Programme laufen weiter, auch wenn du dich abmeldest. **Nach einem Neustart des Pi musst du erneut starten.**

## 2. Dashboard öffnen

```powershell
ssh -i $env:USERPROFILE\.ssh\clio_pi -o IdentitiesOnly=yes -N -L 8080:127.0.0.1:8080 clio@100.118.14.120
```

Das Fenster gibt nichts aus und muss offen bleiben. Dann http://127.0.0.1:8080 öffnen. Oben rechts steht `Clio connected`, sobald der Pi sich meldet, sonst `Clio disconnected`.

## 3. Lerneinheit

Im Dashboard **Start focus** drücken und dabei 3 Sekunden in die Arbeitsrichtung schauen. Ohne laufenden Timer wachen die Companion-Augen nur auf, sie werden nie rot.

| | normal | `--demo` |
| --- | --- | --- |
| böse Companion-Augen | 10 s | 5 s |
| Ansage (nur mit Lautsprecher) | 20 s | 10 s |
| rotes Licht | 40 s | 20 s |
| Vorwarnung vor Pausenende | 60 s | 10 s |

Meckert Clio, stellt ein etwa 1 s gehaltener **Daumen hoch** das ab, bis die Unterbrechung endet oder du weg bist. Die Lernzeit ändert sich dadurch nicht. Dafür braucht der Pi das [Hand-Modell](pi-einrichtung.md#gesten).

Länge von Lernblock und Pause stellst du im Dashboard unter *Focus* ein, auch bei `--demo`.

Sage „Hey Clio“ und stell deine Frage. Nach dem Miauen und der Antwort hört Clio acht Sekunden lang auf eine Nachfrage. Nach einer Pause von acht Sekunden braucht es wieder „Hey Clio“. Die Augen zeigen Zuhören, Nachdenken und Sprechen. Ohne API-Key erscheint nur `Clio heard “Hey Clio”.` im [Log](#wenn-es-nicht-geht).

## 4. Beenden

Im Dashboard **End session**, dann:

```powershell
ssh -i $env:USERPROFILE\.ssh\clio_pi -o IdentitiesOnly=yes clio@100.118.14.120 "~/clio/scripts/clio.sh stop"
```

Das Fenster aus Schritt 2 mit `Strg+C` schließen. Vor dem Ausstecken den Pi herunterfahren (dem Team Bescheid sagen):

```powershell
ssh -t -i $env:USERPROFILE\.ssh\clio_pi -o IdentitiesOnly=yes clio@100.118.14.120 "sudo shutdown now"
```

## Neuen Stand auf den Pi holen

Nach einem Merge in `main`, danach neu starten (Schritt 1):

```powershell
ssh -i $env:USERPROFILE\.ssh\clio_pi -o IdentitiesOnly=yes clio@100.118.14.120 "cd ~/clio && git pull --ff-only"
```

## Wenn es nicht geht

Zustand und Konsolenausgaben (Ende mit `Strg+C`):

```powershell
ssh -i $env:USERPROFILE\.ssh\clio_pi -o IdentitiesOnly=yes clio@100.118.14.120 "~/clio/scripts/clio.sh status"
```

```powershell
ssh -i $env:USERPROFILE\.ssh\clio_pi -o IdentitiesOnly=yes clio@100.118.14.120 "~/clio/scripts/clio.sh logs"
```

| Problem | Ursache und Abhilfe |
| --- | --- |
| Seite lädt nicht | Fenster aus Schritt 2 ist zu, oder die Adresse hat den falschen Port (richtig: 8080). |
| `connect failed: Connection refused` im Fenster aus Schritt 2 | Auf dem Pi läuft kein Dashboard: Schritt 1. |
| `Address already in use` bei Schritt 2 | Die Weiterleitung läuft schon in einem anderen Fenster. |
| `Pi disconnected` | Der Companion läuft nicht: `logs` ansehen. Oft belegt ein anderes Programm die Kamera, siehe [pi-einrichtung.md](pi-einrichtung.md#wenn-es-nicht-geht). |
| Keine Ansage | Lautsprecher nicht [verbunden](pi-einrichtung.md#ansage-über-bluetooth), oder im Dashboard ist *Silent mode* an. |
| „Hey Clio“ wird nicht erkannt | Lautsprecher nicht verbunden, *Silent mode* an oder Clio deaktiviert: Dann ist das Mikrofon zu. |
| Kein rotes Licht | `logs` ansehen: Hält ein anderes Programm den Pin, siehe [pi-einrichtung.md](pi-einrichtung.md#rotes-licht). |
