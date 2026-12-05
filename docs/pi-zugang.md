# Zugang zum Raspberry Pi

Stand: 05.12.2026

Raspberry Pi 5 mit Debian 13 (Trixie), Hostname `clio`, Benutzer `clio`. Passwörter und private Schlüssel gehören nicht ins Repo.

## Über Tailscale (aus jedem Netzwerk)

Der Pi ist im Tailnet von Tjark, Adresse `100.118.14.120`.

1. [Tailscale](https://tailscale.com/download) installieren und mit dem **eigenen** Konto anmelden.
2. Tjark um einen Einladungslink bitten (Admin-Konsole, beim Pi „…“ → *Share*, ein Link pro Person) und ihn annehmen.
3. Verbinden:

```text
ssh clio@100.118.14.120
```

Im eigenen Tailnet von Tjark geht auch `ssh clio@clio`.

Der Pi braucht dafür selbst Internet.

## Eigenen SSH-Schlüssel hinterlegen

Damit ist kein Passwort mehr nötig, und der Zugang lässt sich pro Person wieder entziehen.

Auf dem eigenen Rechner einen Schlüssel erzeugen, falls noch keiner da ist:

```text
ssh-keygen -t ed25519
```

Öffentlichen Schlüssel auf den Pi übertragen (Passwort von `clio` wird abgefragt).

Windows (PowerShell):

```powershell
Get-Content $env:USERPROFILE\.ssh\id_ed25519.pub | ssh clio@100.118.14.120 "umask 077; mkdir -p ~/.ssh; tr -d '\r' >> ~/.ssh/authorized_keys"
```

macOS und Linux:

```bash
ssh-copy-id clio@100.118.14.120
```

Zugang entziehen: die zugehörige Zeile in `~/.ssh/authorized_keys` auf dem Pi löschen.

## Ohne Tailscale: LAN-Kabel

1. Pi und Windows-Laptop mit einem LAN-Kabel verbinden.
2. `ncpa.cpl` öffnen, beim WLAN unter *Eigenschaften* → *Freigabe* die Internetverbindung für den LAN-Anschluss freigeben.
3. Pi neu starten, etwa 2 Minuten warten, dann `ssh clio@clio.local`.
4. Die Freigabe hinterher wieder abschalten.

## Neues WLAN einrichten

Auf dem Pi, solange noch eine andere Verbindung als Rückfallweg besteht:

```text
sudo nmcli --ask device wifi connect "NAME-DES-NETZES"
```

Netze mit Anmeldeseite funktionieren ohne Bildschirm nicht.

## Gemeinsam arbeiten

- Alle nutzen denselben Benutzer, also auch dieselben Dateien.
- Die Kamera kann nur ein Programm gleichzeitig verwenden: vorher absprechen.
- Vor Neustart oder Herunterfahren den anderen Bescheid sagen.
- Code über Git austauschen.

## Nach dem Wochenende

- Den Schlüssel `clio-pi` (ohne Passphrase) aus `~/.ssh/authorized_keys` löschen.
- Nicht mehr benötigte Schlüssel und Tailscale-Freigaben entfernen.
